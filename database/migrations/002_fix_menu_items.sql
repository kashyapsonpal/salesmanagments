-- Keep only the five intended Vada Pav menu products active.
-- This does NOT delete sales, orders, or historical order items.

update public.menu_items
set is_active = false;

insert into public.menu_items (name, price, sort_order, is_active) values
  ('Bombay Vadapav', 35, 1, true),
  ('Tandoori Vadapav', 40, 2, true),
  ('Schezwan Vadapav', 40, 3, true),
  ('Peri Peri Vadapav', 40, 4, true),
  ('Jija Sala Special Vadapav', 60, 5, true)
on conflict (name) do update
set price = excluded.price,
    sort_order = excluded.sort_order,
    is_active = true;

-- Verify: this should return exactly 5 rows.
select name, price, sort_order
from public.menu_items
where is_active = true
order by sort_order;
