import base64, hashlib, hmac, os, time
from datetime import date, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

import httpx
from dotenv import load_dotenv
from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

load_dotenv()
SB_URL = os.getenv("SUPABASE_URL", "").rstrip("/")
SB_KEY = os.getenv("SUPABASE_SERVICE_KEY", "")
APP_PIN = os.getenv("APP_PIN", "")
SESSION_SECRET = os.getenv("SESSION_SECRET", "")
IST = ZoneInfo("Asia/Kolkata")
app = FastAPI(title="Vada Pav Stall Sales API")
# Compress larger JSON responses; small responses remain uncompressed to avoid overhead.
app.add_middleware(GZipMiddleware, minimum_size=800)

@app.middleware("http")
async def response_headers(request: Request, call_next):
    response = await call_next(request)
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    elif request.url.path.endswith((".css", ".js")):
        response.headers["Cache-Control"] = "public, max-age=3600"
    else:
        response.headers["Cache-Control"] = "no-cache"
    return response

@app.exception_handler(Exception)
async def unexpected_error_handler(request: Request, exc: Exception):
    # Keep internal exception details in server logs, not in the browser response.
    import logging
    logging.getLogger("uvicorn.error").exception("Unhandled application error", exc_info=exc)
    return JSONResponse(status_code=500, content={"detail": "Unexpected server error. Please retry. If it continues, contact the administrator."})
client: httpx.AsyncClient | None = None

@app.on_event("startup")
async def startup():
    global client
    if SB_URL and SB_KEY:
        headers = {"apikey": SB_KEY}
        if SB_KEY.count(".") == 2:
            headers["Authorization"] = f"Bearer {SB_KEY}"
        client = httpx.AsyncClient(base_url=SB_URL + "/rest/v1", headers=headers, timeout=20)

@app.on_event("shutdown")
async def shutdown():
    if client:
        await client.aclose()

def issue_token():
    exp = int(time.time()) + 60 * 60 * 24 * 7
    payload = str(exp)
    sig = hmac.new(SESSION_SECRET.encode(), payload.encode(), hashlib.sha256).hexdigest()
    return base64.urlsafe_b64encode(f"{payload}.{sig}".encode()).decode().rstrip("=")

def verify_token(token: str):
    try:
        raw = base64.urlsafe_b64decode(token + "=" * (-len(token) % 4)).decode()
        exp, sig = raw.split(".", 1)
        expected = hmac.new(SESSION_SECRET.encode(), exp.encode(), hashlib.sha256).hexdigest()
        return int(exp) > int(time.time()) and hmac.compare_digest(sig, expected)
    except Exception:
        return False

def require_auth(authorization: str = Header(default="")):
    token = authorization.removeprefix("Bearer ").strip()
    if not SESSION_SECRET or not verify_token(token):
        raise HTTPException(401, "Session expired. Please sign in again.")

async def db(method, path, **kwargs):
    if not client:
        raise HTTPException(503, "Backend is not configured. Add Supabase settings to .env and restart.")
    try:
        r = await client.request(method, path, **kwargs)
    except httpx.HTTPError as e:
        raise HTTPException(502, f"Database connection failed: {type(e).__name__}")
    if r.status_code >= 400:
        try: detail = r.json().get("message", r.text)
        except Exception: detail = r.text
        raise HTTPException(502, f"Database error: {str(detail)[:220]}")
    return r

def today_ist():
    return datetime.now(IST).date()

class Login(BaseModel):
    pin: str = Field(min_length=1, max_length=64)

@app.post("/api/login")
async def login(body: Login):
    if not APP_PIN or not SESSION_SECRET:
        raise HTTPException(503, "Authentication is not configured. Set APP_PIN and SESSION_SECRET.")
    if not hmac.compare_digest(body.pin.encode(), APP_PIN.encode()):
        raise HTTPException(401, "Incorrect PIN.")
    return {"token": issue_token(), "expires_in": 604800}

@app.get("/api/state", dependencies=[Depends(require_auth)])
async def state():
    today = today_ist().isoformat()
    menu_r = await db("GET", "/menu_items", params={"is_active":"eq.true","order":"sort_order","select":"id,name,price"})
    orders_r = await db("GET", "/orders", params=[
        ("select","id,total,payment_method,created_at,order_items(item_name,quantity,line_total)"),
        ("sale_date",f"eq.{today}"),("order","created_at.desc"),("limit","100")
    ])
    orders = orders_r.json()
    return {"date":today,"items":menu_r.json(),"orders":orders,
            "revenue":sum(Decimal(str(o["total"])) for o in orders),
            "order_count":len(orders),
            "units":sum(int(i["quantity"]) for o in orders for i in o.get("order_items",[]))}

class DeleteDataRequest(BaseModel):
    pin: str = Field(min_length=1, max_length=64)

@app.delete("/api/data", dependencies=[Depends(require_auth)])
async def delete_all_sales_data(body: DeleteDataRequest):
    """Delete all recorded orders; menu items and settings remain untouched."""
    if not APP_PIN or not hmac.compare_digest(body.pin.encode(), APP_PIN.encode()):
        raise HTTPException(403, "Incorrect confirmation PIN. No data was deleted.")
    # order_items are removed automatically by the orders FK ON DELETE CASCADE.
    await db("DELETE", "/orders", params={"id": "not.is.null"}, headers={"Prefer": "return=minimal"})
    return {"ok": True, "message": "All sales records were deleted. Menu items were kept."}

class Item(BaseModel):
    item_id: str
    quantity: int = Field(gt=0, le=500)

class Sale(BaseModel):
    payment_method: str
    items: list[Item] = Field(min_length=1)

@app.post("/api/sales", dependencies=[Depends(require_auth)])
async def create_sale(body: Sale):
    if body.payment_method not in ("Cash","UPI","Other"):
        raise HTTPException(400,"Invalid payment method.")
    payload = {"p_payment_method":body.payment_method,
               "p_items":[x.model_dump() for x in body.items]}
    r = await db("POST","/rpc/create_order",json=payload)
    return {"order_id":r.json()}

def period_range(period):
    today=today_ist()
    if period=="today": return today,today
    if period=="week":
        start=today-timedelta(days=(today.weekday()+1)%7)
        return start,start+timedelta(days=6)
    if period=="month": return today.replace(day=1),today
    if period=="year": return date(today.year,1,1),today
    raise HTTPException(404,"Unknown report period.")

@app.get("/api/report/{period}", dependencies=[Depends(require_auth)])
async def report(period: str):
    start,end=period_range(period)
    r=await db("GET","/orders",params=[
        ("select","id,total,payment_method,created_at,order_items(item_name,quantity,line_total)"),
        ("sale_date",f"gte.{start.isoformat()}"),("sale_date",f"lte.{end.isoformat()}"),
        ("order","created_at.asc")
    ])
    orders=r.json()
    by_day={}
    products={}
    for o in orders:
        d=datetime.fromisoformat(o["created_at"].replace("Z","+00:00")).astimezone(IST).date().isoformat()
        bucket=by_day.setdefault(d,{"revenue":Decimal(0),"orders":0,"items":0})
        bucket["revenue"]+=Decimal(str(o["total"])); bucket["orders"]+=1
        for item in o.get("order_items",[]):
            p=products.setdefault(item["item_name"],{"quantity":0,"revenue":Decimal(0)})
            p["quantity"]+=int(item["quantity"]);p["revenue"]+=Decimal(str(item["line_total"]))
            bucket["items"]+=int(item["quantity"])
    total=sum((Decimal(str(o["total"])) for o in orders),Decimal(0))
    top=max(products.items(),key=lambda x:x[1]["quantity"]) if products else None
    if period=="week":
        labels=[(start+timedelta(days=i)).isoformat() for i in range(7)]
    elif period=="month":
        labels=[(start+timedelta(days=i)).isoformat() for i in range((end-start).days+1)]
    elif period=="year":
        labels=[f"{start.year}-{m:02d}" for m in range(1,13)]
    else: labels=[start.isoformat()]
    series=[]
    for label in labels:
        if period=="year":
            matching=[v for k,v in by_day.items() if k.startswith(label)]
        else: matching=[by_day.get(label,{"revenue":0,"orders":0,"items":0})]
        series.append({"label":label,"revenue":float(sum((x["revenue"] for x in matching),Decimal(0))),
                       "orders":sum(x["orders"] for x in matching),"items":sum(x["items"] for x in matching)})
    divisor=7 if period=="week" else (max(1,(today_ist()-start).days+1) if period=="month" else
             (today_ist().month if period=="year" else 1))
    return {"period":period,"total":float(total),"orders":len(orders),
            "average":float(total/Decimal(divisor)),"series":series,
            "top_product":{"name":top[0],"quantity":top[1]["quantity"]} if top else None,
            "average_order":float(total/len(orders)) if orders else 0,
            "recent":orders[-10:][::-1]}

@app.get("/api/health")
async def health():
    if not client: return {"ok":False,"message":"Set SUPABASE_URL and SUPABASE_SERVICE_KEY in .env"}
    try:
        r=await db("GET","/menu_items",params={"select":"id","limit":"1"})
        return {"ok":True,"database":"connected","menu_configured":bool(r.json())}
    except HTTPException as e: return {"ok":False,"message":e.detail}

