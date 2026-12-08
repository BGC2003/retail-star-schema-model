-- =====================================================================================
-- 02_dimensions.sql
-- Dimension tables. Conventions:
--   * every dimension has an integer surrogate key  <name>_key  and keeps the source
--     system's business key (store_code, sku, customer_id ...) for traceability;
--   * special members: -1 = 'Unknown' (a fact referenced something we don't have),
--                      -2 = 'Guest'   (dim_customer only: checkout without an account);
--     facts therefore never carry NULL foreign keys;
--   * small fixed lists (channel, payment, return reason) use hard-coded keys so they
--     stay stable between rebuilds.
-- =====================================================================================

-- ---------------------------------------------------------------- dim_date -----------
-- One row per calendar day. Key is the smart integer yyyymmdd (readable, sorts correctly).
-- UK fiscal year runs April to March.
create or replace table dim_date as
with days as (
    select cast(d as date) as full_date
    from generate_series(date '2025-01-01', date '2026-12-31', interval 1 day) as t(d)
)
select
    cast(strftime(full_date, '%Y%m%d') as integer)          as date_key,
    full_date,
    year(full_date)                                         as year,
    quarter(full_date)                                      as quarter_number,
    'Q' || quarter(full_date)                               as quarter,
    month(full_date)                                        as month_number,
    strftime(full_date, '%B')                               as month_name,
    strftime(full_date, '%b')                               as month_short,
    strftime(full_date, '%Y-%m')                            as year_month,
    cast(strftime(full_date, '%Y%m') as integer)            as year_month_number,  -- sort key
    date_trunc('month', full_date)::date                    as month_start,        -- continuous monthly axis
    weekofyear(full_date)                                   as iso_week,
    isodow(full_date)                                       as day_of_week_number, -- 1 = Monday
    strftime(full_date, '%A')                               as day_name,
    isodow(full_date) >= 6                                  as is_weekend,
    case when month(full_date) >= 4 then year(full_date) else year(full_date) - 1 end
                                                            as fiscal_year_start,
    'FY' || (case when month(full_date) >= 4 then year(full_date) else year(full_date) - 1 end)
         || '/' || right(cast(case when month(full_date) >= 4 then year(full_date) + 1
                                   else year(full_date) end as varchar), 2)
                                                            as fiscal_year,
    ((month(full_date) + 8) % 12) // 3 + 1                  as fiscal_quarter_number,
    -- true up to the last day with sales. Lets "same period last year" compare like with like
    -- when the current year is incomplete (data ends 30 Nov 2026).
    full_date <= (select max(cast(ordered_at as date)) from stg.order_lines)
                                                            as has_sales_data
from days;

-- ---------------------------------------------------------------- dim_store ----------
create or replace table dim_store as
select
    row_number() over (order by store_code)::integer  as store_key,
    store_code,
    store_name,
    coalesce(city, 'Online')                          as city,
    region,
    country,
    store_format,
    store_code = 'WEB'                                as is_online,
    opened_date,
    floor_area_sqft
from stg.stores
union all
select -1, 'UNK', 'Unknown store', 'Unknown', 'Unknown', 'Unknown', 'Unknown', false, null, null;

-- ---------------------------------------------------------------- dim_channel --------
create or replace table dim_channel as
select * from (values
    (1, 'In-store',        'Physical',    1),
    (2, 'Online',          'Digital',     2),
    (3, 'Click & Collect', 'Omnichannel', 3),
    (-1, 'Unknown',        'Unknown',     99)
) as t(channel_key, channel_name, channel_type, sort_order);

-- ---------------------------------------------------------------- dim_payment --------
create or replace table dim_payment as
select * from (values
    (1, 'Card',        'Card'),
    (2, 'Contactless', 'Card'),
    (3, 'Cash',        'Cash'),
    (4, 'PayPal',      'Digital wallet'),
    (5, 'Gift Card',   'Stored value'),
    (-1, 'Unknown',    'Unknown')
) as t(payment_key, payment_method, payment_type);

-- ---------------------------------------------------------------- dim_return_reason --
create or replace table dim_return_reason as
select * from (values
    (1, 'Changed mind',         'Customer preference'),
    (2, 'Wrong size or colour', 'Customer preference'),
    (3, 'Not as described',     'Product information'),
    (4, 'Damaged or defective', 'Product quality'),
    (5, 'Arrived late',         'Fulfilment'),
    (-1, 'Unknown',             'Unknown')
) as t(return_reason_key, return_reason, reason_group);

-- ---------------------------------------------------------------- dim_product --------
-- Type 1: attributes are overwritten with the latest values (no product history kept).
create or replace table dim_product as
select
    row_number() over (order by sku)::integer          as product_key,
    sku,
    product_name,
    category,
    subcategory,
    brand,
    supplier,
    unit_cost,
    list_price,
    round((list_price - unit_cost) / list_price, 4)    as list_margin_pct,
    case
        when list_price <  25  then '1. Under £25'
        when list_price <  75  then '2. £25 - £74'
        when list_price < 150  then '3. £75 - £149'
        else                        '4. £150 and over'
    end                                                as price_band,
    launched_date
from stg.products
union all
select -1, 'UNKNOWN', 'Unknown product', 'Unknown', 'Unknown', 'Unknown', 'Unknown',
       null, null, null, 'Unknown', null;

-- ---------------------------------------------------------------- dim_customer -------
-- Slowly changing dimension, Type 2 on loyalty_tier: a new row is added each time a
-- customer changes tier, so sales are reported against the tier the customer held
-- *on the day of the sale*. Other attributes (region, age band ...) are Type 1.
--   valid_from / valid_to  : the date range this version applies to (inclusive)
--   is_current             : true for the latest version of each customer
create or replace table dim_customer as
with versions as (
    select
        h.customer_id,
        h.loyalty_tier,
        h.effective_from                                                   as valid_from,
        coalesce(lead(h.effective_from) over w - interval 1 day, date '9999-12-31')::date
                                                                           as valid_to,
        lead(h.effective_from) over w is null                              as is_current,
        row_number() over w                                                as version_number
    from stg.customer_tier_history h
    window w as (partition by h.customer_id order by h.effective_from)
)
select
    row_number() over (order by v.customer_id, v.valid_from)::integer  as customer_key,
    v.customer_id,
    v.loyalty_tier,
    c.region,
    c.home_city,
    c.age_band,
    c.signup_date,
    c.email_opt_in,
    v.version_number,
    v.valid_from,
    v.valid_to,
    v.is_current
from versions v
join stg.customers c using (customer_id)
union all
select -1, 'UNKNOWN', 'Unknown', 'Unknown', 'Unknown', 'Unknown', null, null, 1,
       date '1900-01-01', date '9999-12-31', true
union all
select -2, 'GUEST',   'Guest',   'Unknown', 'Unknown', 'Unknown', null, null, 1,
       date '1900-01-01', date '9999-12-31', true;
