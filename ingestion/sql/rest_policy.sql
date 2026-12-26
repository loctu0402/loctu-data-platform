alter table kitchen.kitchens enable row level security;
alter table kitchen.orders enable row level security;
alter table kitchen.deliveries enable row level security;

grant usage on schema kitchen to anon;
grant select on kitchen.kitchens to anon;

create policy anon_reads_kitchens on kitchen.kitchens for select to anon using (true);
