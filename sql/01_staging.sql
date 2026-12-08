-- =====================================================================================
-- 01_staging.sql
-- Staging layer: one typed view per cleaned source file.
--
-- The data_pipeline project has already trimmed text, parsed dates and money, removed
-- duplicates and rejected rows that break the spec. This layer only:
--   * reads every column as text and casts it explicitly (no type guessing),
--   * conforms values the pipeline leaves as-is (e.g. 'garden' -> 'Garden'),
--   * renames columns to the warehouse naming convention.
-- Nothing is filtered here, so row counts reconcile 1:1 with the pipeline's clean.csv.
-- {{ROOT}} is replaced with the project folder by build.py.
-- =====================================================================================

create schema if not exists stg;

create or replace view stg.stores as
select
    store_code,
    store_name,
    nullif(city, '')                          as city,
    region,
    country,
    format                                    as store_format,
    cast(cast(opened_on as timestamp) as date) as opened_date,
    try_cast(floor_area_sqft as integer)      as floor_area_sqft
from read_csv('{{ROOT}}/staging/stores/clean.csv', header = true, all_varchar = true);

create or replace view stg.products as
select
    sku,
    product_name,
    -- the source system sometimes exports categories in lower case
    case lower(category)
        when 'kitchen'     then 'Kitchen'
        when 'home decor'  then 'Home Decor'
        when 'garden'      then 'Garden'
        when 'electronics' then 'Electronics'
        when 'bed & bath'  then 'Bed & Bath'
    end                                       as category,
    subcategory,
    brand,
    supplier,
    cast(unit_cost  as decimal(10, 2))        as unit_cost,        -- current cost only
    cast(list_price as decimal(10, 2))        as list_price,
    cast(cast(launched as timestamp) as date) as launched_date
from read_csv('{{ROOT}}/staging/products/clean.csv', header = true, all_varchar = true);

create or replace view stg.customers as
select
    customer_id,
    cast(cast(signup_date as timestamp) as date) as signup_date,
    home_city,
    region,
    age_band,
    loyalty_tier                                 as current_loyalty_tier,
    cast(email_opt_in as boolean)                as email_opt_in
from read_csv('{{ROOT}}/staging/customers/clean.csv', header = true, all_varchar = true);

create or replace view stg.customer_tier_history as
select
    customer_id,
    loyalty_tier,
    cast(cast(effective_from as timestamp) as date) as effective_from
from read_csv('{{ROOT}}/staging/customer_tier_history/clean.csv', header = true, all_varchar = true);

create or replace view stg.order_lines as
select
    order_line_id,
    order_id,
    cast(line_no as integer)                  as line_number,
    cast(ordered_at as timestamp)             as ordered_at,
    nullif(customer_id, '')                   as customer_id,      -- blank = guest checkout
    store_code,
    channel,
    sku,
    cast(qty as integer)                      as quantity,
    cast(unit_price as decimal(10, 2))        as unit_price,
    cast(unit_cost  as decimal(10, 2))        as unit_cost,        -- cost at time of sale
    cast(discount_pct as decimal(5, 4))       as discount_pct,
    payment_method,
    nullif(promo_code, '')                    as promo_code
from read_csv('{{ROOT}}/staging/order_lines/clean.csv', header = true, all_varchar = true);

create or replace view stg.returns as
select
    return_id,
    order_line_id,
    cast(cast(returned_on as timestamp) as date) as returned_date,
    cast(qty_returned as integer)                as quantity_returned,
    cast(refund_amount as decimal(10, 2))        as refund_amount,
    reason                                       as return_reason
from read_csv('{{ROOT}}/staging/returns/clean.csv', header = true, all_varchar = true);
