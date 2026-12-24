create schema if not exists kitchen;
create schema if not exists story;

create table if not exists kitchen.kitchens (
    kitchen_id text primary key,
    city_zone text,
    opened_on date
);

create table if not exists kitchen.orders (
    order_id text primary key,
    kitchen_id text,
    brand text,
    platform text,
    ordered_at timestamptz,
    subtotal numeric(18, 2),
    discount numeric(18, 2),
    status text,
    customer_phone text
);

create table if not exists kitchen.deliveries (
    order_id text primary key,
    courier_type text,
    picked_up_at timestamptz,
    delivered_at timestamptz,
    distance_km numeric(6, 1),
    rating smallint
);

create table if not exists story.state (
    id smallint primary key default 1 check (id = 1),
    as_of date not null,
    updated_at timestamptz not null default now()
);
