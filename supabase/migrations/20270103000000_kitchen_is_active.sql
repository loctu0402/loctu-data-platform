alter table kitchen.kitchens
    add column if not exists is_active boolean;

update kitchen.kitchens
set is_active = true
where is_active is null;

alter table kitchen.kitchens
    alter column is_active set default true;
