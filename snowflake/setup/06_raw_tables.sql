use role PLATFORM_LOADER;

create schema if not exists RAW.WALLET;
create schema if not exists RAW.APP;
create schema if not exists RAW.OPS;
create schema if not exists RAW.MARKET;
create schema if not exists RAW.KITCHEN_HISTORY;
create schema if not exists RAW.AUDIT;

create table if not exists RAW.WALLET.ACCOUNTS (
    account_id varchar,
    user_id varchar,
    opened_at timestamp_tz,
    acquisition_channel varchar,
    segment varchar,
    _LOADED_AT timestamp_tz,
    _BATCH_ID varchar,
    _SOURCE_FILE varchar
);

create table if not exists RAW.WALLET.TRANSACTIONS (
    txn_id varchar,
    account_id varchar,
    txn_type varchar,
    amount number(18,2),
    channel varchar,
    status varchar,
    created_at timestamp_tz,
    _LOADED_AT timestamp_tz,
    _BATCH_ID varchar,
    _SOURCE_FILE varchar
);

create table if not exists RAW.WALLET.DAILY_RATES (
    rate_date date,
    annual_rate float,
    _LOADED_AT timestamp_tz,
    _BATCH_ID varchar,
    _SOURCE_FILE varchar
);

create table if not exists RAW.APP.EVENTS (
    event_id varchar,
    user_id varchar,
    event_name varchar,
    event_ts timestamp_tz,
    _LOADED_AT timestamp_tz,
    _BATCH_ID varchar,
    _SOURCE_FILE varchar
);

create table if not exists RAW.OPS.MONTHLY_TARGETS (
    month date,
    kitchen_id varchar,
    platform varchar,
    target_orders number,
    target_net_revenue number(18,2),
    _LOADED_AT timestamp_tz,
    _BATCH_ID varchar,
    _SOURCE_FILE varchar
);

create table if not exists RAW.OPS.TRAILING_4W_RATING (
    week_start date,
    kitchen_id varchar,
    rated_deliveries number,
    avg_rating float,
    _LOADED_AT timestamp_tz,
    _BATCH_ID varchar,
    _SOURCE_FILE varchar
);

create table if not exists RAW.MARKET.HOLIDAYS (
    holiday_date date,
    holiday_name varchar,
    _LOADED_AT timestamp_tz,
    _BATCH_ID varchar,
    _SOURCE_FILE varchar
);

create table if not exists RAW.MARKET.WEATHER_DAILY (
    obs_date date,
    temp_max_c float,
    temp_min_c float,
    rain_mm float,
    _LOADED_AT timestamp_tz,
    _BATCH_ID varchar,
    _SOURCE_FILE varchar
);

create table if not exists RAW.MARKET.FX_DAILY (
    obs_date date,
    usd_vnd float,
    _LOADED_AT timestamp_tz,
    _BATCH_ID varchar,
    _SOURCE_FILE varchar
);

create table if not exists RAW.MARKET.OIL_DAILY (
    obs_date date,
    brent_usd number(18,2),
    _LOADED_AT timestamp_tz,
    _BATCH_ID varchar,
    _SOURCE_FILE varchar
);

create table if not exists RAW.MARKET.GOLD_DAILY (
    obs_date date,
    gold_usd_oz number(18,2),
    _LOADED_AT timestamp_tz,
    _BATCH_ID varchar,
    _SOURCE_FILE varchar
);

create table if not exists RAW.KITCHEN_HISTORY.KITCHENS (
    kitchen_id varchar,
    city_zone varchar,
    opened_on date,
    _ORIGIN varchar,
    _CUT_DATE date,
    _LOADED_AT timestamp_tz,
    _BATCH_ID varchar,
    _SOURCE_FILE varchar
);

create table if not exists RAW.KITCHEN_HISTORY.ORDERS (
    order_id varchar,
    kitchen_id varchar,
    brand varchar,
    platform varchar,
    ordered_at timestamp_tz,
    subtotal number(18,2),
    discount number(18,2),
    status varchar,
    customer_phone varchar,
    _ORIGIN varchar,
    _CUT_DATE date,
    _LOADED_AT timestamp_tz,
    _BATCH_ID varchar,
    _SOURCE_FILE varchar
);

create table if not exists RAW.KITCHEN_HISTORY.DELIVERIES (
    order_id varchar,
    courier_type varchar,
    picked_up_at timestamp_tz,
    delivered_at timestamp_tz,
    distance_km number(6,1),
    rating number,
    _ORIGIN varchar,
    _CUT_DATE date,
    _LOADED_AT timestamp_tz,
    _BATCH_ID varchar,
    _SOURCE_FILE varchar
);

create table if not exists RAW.AUDIT.LOAD_LOG (
    as_of date,
    source varchar,
    table_name varchar,
    rows_loaded number,
    batch_id varchar,
    loaded_at timestamp_tz
);
