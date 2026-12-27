use role PLATFORM_TRANSFORMER;

create schema if not exists ANALYTICS.GOVERNANCE;

create table if not exists ANALYTICS.GOVERNANCE.KITCHEN_ACCESS (
    role_name varchar,
    kitchen_id varchar
);

create or alter masking policy ANALYTICS.GOVERNANCE.MASK_PHONE as (val varchar) returns varchar ->
    case
        when current_role() in ('PLATFORM_PII_READER', 'PLATFORM_TRANSFORMER') then val
        else '*******' || right(val, 3)
    end;

create or alter row access policy ANALYTICS.GOVERNANCE.KITCHEN_ROWS as (kitchen_id varchar) returns boolean ->
    current_role() in ('PLATFORM_TRANSFORMER', 'PLATFORM_ANALYST', 'PLATFORM_PII_READER', 'PLATFORM_CI')
    or kitchen_id in (
        select access.kitchen_id
        from ANALYTICS.GOVERNANCE.KITCHEN_ACCESS as access
        where access.role_name = current_role()
    );
