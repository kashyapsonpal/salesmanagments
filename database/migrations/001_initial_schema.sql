-- Run in Supabase SQL Editor.
create extension if not exists pgcrypto;

create table if not exists public.menu_items (
  id uuid primary key default gen_random_uuid(),
  name text not null unique,
  price numeric(10,2) not null check (price >= 0),
  sort_order int not null default 0,
  is_active boolean not null default true
);

create table if not exists public.orders (
  id uuid primary key default gen_random_uuid(),
  total numeric(10,2) not null check (total >= 0),
  payment_method text not null check (payment_method in ('Cash','UPI','Other')),
  created_at timestamptz not null default now(),
  sale_date date generated always as ((created_at at time zone 'Asia/Kolkata')::date) stored
);

create table if not exists public.order_items (
  id bigint generated always as identity primary key,
  order_id uuid not null references public.orders(id) on delete cascade,
  item_id uuid not null references public.menu_items(id),
  item_name text not null,
  unit_price numeric(10,2) not null,
  quantity int not null check (quantity > 0),
  line_total numeric(10,2) not null
);
create index if not exists orders_sale_date_idx on public.orders(sale_date);
create index if not exists order_items_order_idx on public.order_items(order_id);

create or replace function public.create_order(p_payment_method text, p_items jsonb)
returns uuid language plpgsql security definer set search_path=public as $$
declare
  v_order_id uuid;
  v_total numeric(10,2) := 0;
  v_item jsonb;
  v_menu public.menu_items%rowtype;
  v_qty int;
begin
  if p_payment_method not in ('Cash','UPI','Other') then raise exception 'Invalid payment method'; end if;
  if jsonb_typeof(p_items) <> 'array' or jsonb_array_length(p_items)=0 then raise exception 'Order is empty'; end if;

  for v_item in select * from jsonb_array_elements(p_items) loop
    v_qty := (v_item->>'quantity')::int;
    if v_qty <= 0 then raise exception 'Invalid quantity'; end if;
    select * into v_menu from public.menu_items where id=(v_item->>'item_id')::uuid and is_active;
    if not found then raise exception 'Menu item unavailable'; end if;
    v_total := v_total + v_menu.price * v_qty;
  end loop;

  insert into public.orders(total,payment_method) values(v_total,p_payment_method) returning id into v_order_id;
  for v_item in select * from jsonb_array_elements(p_items) loop
    v_qty := (v_item->>'quantity')::int;
    select * into v_menu from public.menu_items where id=(v_item->>'item_id')::uuid and is_active;
    insert into public.order_items(order_id,item_id,item_name,unit_price,quantity,line_total)
    values(v_order_id,v_menu.id,v_menu.name,v_menu.price,v_qty,v_menu.price*v_qty);
  end loop;
  return v_order_id;
end; $$;

revoke all on function public.create_order(text,jsonb) from public, anon, authenticated;
grant execute on function public.create_order(text,jsonb) to service_role;

alter table public.menu_items enable row level security;
alter table public.orders enable row level security;
alter table public.order_items enable row level security;
-- No client-side database access is exposed. FastAPI uses the server-only service key.

-- Deactivate legacy/duplicate menu labels, then activate only the five intended products.
update public.menu_items set is_active = false;

insert into public.menu_items(name,price,sort_order,is_active) values
 ('Bombay Vadapav',35,1,true),('Tandoori Vadapav',40,2,true),
 ('Schezwan Vadapav',40,3,true),('Peri Peri Vadapav',40,4,true),
 ('Jija Sala Special Vadapav',60,5,true)
on conflict(name) do update set price=excluded.price,sort_order=excluded.sort_order,is_active=true;

grant usage on schema public to service_role;
grant select on public.menu_items,public.orders,public.order_items to service_role;
grant select,insert,delete on public.orders,public.order_items to service_role;
