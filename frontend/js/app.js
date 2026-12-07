
const API="";
let token=localStorage.getItem("vps_token")||"",products=[],cart={},payment="Cash",busy=false;
const money=n=>"₹"+Math.round(Number(n||0)).toLocaleString("en-IN");
const headers=()=>({"Content-Type":"application/json","Authorization":"Bearer "+token});
async function api(path,options={}){
 const r=await fetch(API+path,{...options,headers:{...headers(),...(options.headers||{})}});
 const data=await r.json().catch(()=>({}));
 if(r.status===401){logout();throw Error(data.detail||"Session expired. Sign in again.")}
 if(!r.ok)throw Error(data.detail||`Request failed (${r.status})`);
 return data;
}
function showError(msg){const el=document.getElementById("loginError");if(el)el.textContent=msg}
function logout(){token="";localStorage.removeItem("vps_token");document.getElementById("loginScreen").style.display="grid"}
document.getElementById("loginForm").onsubmit=async e=>{e.preventDefault();showError("");try{let r=await fetch("/api/login",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({pin:document.getElementById("pinInput").value})});let d=await r.json();if(!r.ok)throw Error(d.detail||"Sign in failed");token=d.token;localStorage.setItem("vps_token",token);document.getElementById("loginScreen").style.display="none";await init()}catch(err){showError(err.message)}};
document.getElementById("logoutBtn").onclick=logout;
document.getElementById("deleteDataBtn").onclick=async()=>{
 const confirmed=window.confirm("Delete ALL recorded sales and order items permanently? Menu products will remain. This cannot be undone.");
 if(!confirmed)return;
 const pin=window.prompt("Enter the admin confirmation PIN to delete all sales data:");
 if(pin===null)return;
 const status=document.getElementById("deleteStatus"),button=document.getElementById("deleteDataBtn");
 status.textContent="Verifying PIN and deleting records…";status.className="delete-status";button.disabled=true;
 try{
  const result=await api("/api/data",{method:"DELETE",body:JSON.stringify({pin})});
  cart={};renderOrder();await refreshAll();
  status.textContent=result.message||"Sales data deleted.";status.className="delete-status success";
 }catch(err){status.textContent=err.message;status.className="delete-status error"}
 finally{button.disabled=false}
};
function applyTheme(t){document.body.classList.toggle("dark",t==="dark");localStorage.setItem("vps_theme",t);document.getElementById("lightMode").classList.toggle("active",t==="light");document.getElementById("darkMode").classList.toggle("active",t==="dark")}
document.getElementById("lightMode").onclick=()=>applyTheme("light");document.getElementById("darkMode").onclick=()=>applyTheme("dark");applyTheme(localStorage.getItem("vps_theme")||"light");
function renderMenu(){
 const menu=document.getElementById("menu");
 document.getElementById("productCount").textContent=`${products.length} products`;
 if(!products.length){menu.innerHTML='<div class="empty-state">No active menu items were returned by the database. Check that schema.sql was run.</div>';return}
 menu.innerHTML=products.map((p,i)=>`<div class="item"><div><div class="item-name">${p.name}</div><div class="item-price">${money(p.price)}</div></div><div class="stepper"><button aria-label="Remove ${p.name}" onclick="changeQty(${i},-1)">−</button><span class="qty" id="qty${i}">0</span><button aria-label="Add ${p.name}" onclick="changeQty(${i},1)">+</button></div></div>`).join("")}
function changeQty(i,d){cart[i]=(cart[i]||0)+d;if(cart[i]<=0)delete cart[i];renderOrder()}
function total(){return Object.entries(cart).reduce((a,[i,q])=>a+Number(products[i].price)*q,0)}
function renderOrder(){products.forEach((p,i)=>{let el=document.getElementById("qty"+i);if(el)el.textContent=cart[i]||0});let entries=Object.entries(cart);document.getElementById("orderLines").innerHTML=entries.length?entries.map(([i,q])=>`<div class="order-line"><span>${products[i].name} × ${q}</span><span>${money(products[i].price*q)}</span></div>`).join(""):'<div class="order-empty">No items selected yet.</div>';document.getElementById("orderTotal").textContent=money(total());document.getElementById("record").disabled=!entries.length||busy}
document.querySelectorAll(".pay").forEach(b=>b.onclick=()=>{payment=b.dataset.pay;document.querySelectorAll(".pay").forEach(x=>x.classList.toggle("active",x===b))});
document.getElementById("record").onclick=async()=>{if(!total()||busy)return;busy=true;let btn=document.getElementById("record");btn.textContent="Saving…";btn.disabled=true;try{await api("/api/sales",{method:"POST",body:JSON.stringify({payment_method:payment,items:Object.entries(cart).map(([i,quantity])=>({item_id:products[Number(i)].id,quantity}))})});cart={};renderOrder();await refreshAll()}catch(e){alert(e.message)}finally{busy=false;btn.textContent="Record sale";renderOrder()}};
function chart(id,labels,values){let max=Math.max(1,...values);document.getElementById(id).innerHTML=labels.map((label,i)=>`<div class="bar-col"><div class="bar-value">${values[i]?money(values[i]):"—"}</div><div class="bar ${values[i]===max&&values[i]>0?"highlight":""}" style="height:${Math.max(2,values[i]/max*72)}%"></div><div class="bar-label">${label}</div></div>`).join("")}
function bestText(prefix,top){document.getElementById(prefix+"Best").textContent=top?.name||"—";document.getElementById(prefix+"BestQty").textContent=top?`${top.quantity} items sold`:"No sales yet"}
async function refreshToday(){
 const s=await api("/api/state");
 products=Array.isArray(s.items)?s.items:[];
 renderMenu();document.getElementById("todayRevenue").textContent=money(s.revenue);document.getElementById("todayOrders").textContent=s.order_count;document.getElementById("todayItems").textContent=s.units;document.getElementById("todayRecent").innerHTML=s.orders.length?s.orders.slice(0,6).map(o=>`<div class="sale-row"><span>${new Date(o.created_at).toLocaleTimeString("en-IN",{hour:"2-digit",minute:"2-digit"})} · ${o.payment_method}</span><b>${money(o.total)}</b></div>`).join(""):'No sales recorded yet.';renderOrder()}
async function refreshPeriod(period,prefix){let d=await api("/api/report/"+period);document.getElementById(prefix+"Revenue").textContent=money(d.total);document.getElementById(prefix+"Orders").textContent=d.orders;document.getElementById(prefix+"Average").textContent=money(d.average);bestText(prefix,d.top_product);document.getElementById(prefix+"Aov").textContent=money(d.average_order);let labels,values;if(period==="week"){labels=["Sun","Mon","Tue","Wed","Thu","Fri","Sat"];values=d.series.map(x=>x.revenue);chart("weekChart",labels,values)}else if(period==="month"){let weeks=[0,0,0,0,0];d.series.forEach((x,i)=>weeks[Math.min(4,Math.floor((Number(x.label.slice(-2))-1)/7))]+=x.revenue);chart("monthChart",weeks.map((_,i)=>"W"+(i+1)),weeks)}else{chart("yearChart",["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"],d.series.map(x=>x.revenue))}return d}
async function refreshAll(){
 const errorBox=document.getElementById("dashboardError");
 errorBox.hidden=true; errorBox.textContent="";
 try{await refreshToday()}
 catch(e){errorBox.hidden=false;errorBox.textContent="Could not load menu and today's sales: "+e.message;throw e}
 const results=await Promise.allSettled([
  refreshPeriod("week","week"),refreshPeriod("month","month"),refreshPeriod("year","year")
 ]);
 const failed=results.filter(x=>x.status==="rejected");
 if(failed.length){
  errorBox.hidden=false;
  errorBox.textContent="Some reports could not load: "+failed.map(x=>x.reason?.message||"Unknown error").join(" · ");
 }
 // Today's page gets a chart preview without requiring a separate charting library.
 const week=results[0];
 if(week.status==="fulfilled"){
  const d=week.value;
  chart("todayWeekChart",["Sun","Mon","Tue","Wed","Thu","Fri","Sat"],d.series.map(x=>x.revenue));
 }
}
function showView(id){document.querySelectorAll(".view").forEach(v=>v.classList.toggle("active",v.id===id));document.querySelectorAll(".nav button").forEach(b=>b.classList.toggle("active",b.dataset.view===id));let titles={today:"Today's sales",week:"This week",month:"This month",year:"This year",settings:"Settings"};document.getElementById("topTitle").textContent=titles[id];closeSidebar()}
document.querySelectorAll(".nav button").forEach(b=>b.onclick=()=>showView(b.dataset.view));
function toggleSidebar(){document.getElementById("sidebar").classList.toggle("open");document.getElementById("overlay").classList.toggle("show")}
function closeSidebar(){document.getElementById("sidebar").classList.remove("open");document.getElementById("overlay").classList.remove("show")}
document.getElementById("dateChip").textContent=new Date().toLocaleDateString("en-IN",{day:"numeric",month:"short",year:"numeric"});
async function init(){
 document.getElementById("loginScreen").style.display="none";
 try{await refreshAll()}
 catch(e){console.error(e);const box=document.getElementById("dashboardError");box.hidden=false;box.textContent="Dashboard could not load: "+e.message}
}
if(token)init();else document.getElementById("loginScreen").style.display="grid";
