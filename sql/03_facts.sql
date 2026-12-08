-- =====================================================================================
-- 03_facts.sql
-- Fact tables.
--
-- fact_sales    grain: one row per order line (one product on one order).
-- fact_returns  grain: one row per return of an order line.
--
-- Both share the same conformed dimensions, so sales and returns can be sliced
-- together (e.g. return rate by category, by store, by channel).
-- Measures are stored as additive amounts; ratios (margin %, return rate, AOV) are
-- calculated at query time / as DAX measures, never stored, so they aggregate correctly.
-- =====================================================================================

create or replace table fact_sales as
select
    -- degenerate dimensions (identifiers with no other attributes)
    ol.order_line_id                                              as sales_line_id,
    ol.order_id,
    ol.line_number,

    -- foreign keys
    cast(strftime(ol.ordered_at, '%Y%m%d') as integer)            as date_key,
    case
        when ol.customer_id is null then -2                       -- guest checkout
        else coalesce(c.customer_key, -1)                         -- version valid on the day
    end                                                           as customer_key,
    coalesce(p.product_key, -1)                                   as product_key,
    coalesce(s.store_key, -1)                                     as store_key,
    coalesce(ch.channel_key, -1)                                  as channel_key,
    coalesce(pm.payment_key, -1)                                  as payment_key,

    -- descriptive attributes kept on the fact
    hour(ol.ordered_at)                                           as order_hour,
    ol.promo_code,

    -- measures
    ol.quantity,
    ol.unit_price,
    ol.discount_pct,
    ol.unit_cost,                          -- cost when sold, not today's cost (see model_design.md)
    round(ol.quantity * ol.unit_price, 2)                                         as gross_amount,
    round(ol.quantity * ol.unit_price * ol.discount_pct, 2)                       as discount_amount,
    round(ol.quantity * ol.unit_price, 2)
        - round(ol.quantity * ol.unit_price * ol.discount_pct, 2)                 as net_amount,
    round(ol.quantity * ol.unit_cost, 2)                                          as cost_amount,
    round(ol.quantity * ol.unit_price, 2)
        - round(ol.quantity * ol.unit_price * ol.discount_pct, 2)
        - round(ol.quantity * ol.unit_cost, 2)                                     as gross_profit,
    ol.discount_pct > 0                                                           as is_discounted,
    case when ol.discount_pct = 0    then '0. No discount'
         when ol.discount_pct < 0.15 then '1. Under 15%'
         when ol.discount_pct < 0.25 then '2. 15% - 24%'
         else                             '3. 25% and over' end                  as discount_band
from stg.order_lines ol
left join dim_customer c
       on c.customer_id = ol.customer_id
      and cast(ol.ordered_at as date) between c.valid_from and c.valid_to
left join dim_product p  on p.sku = ol.sku
left join dim_store   s  on s.store_code = ol.store_code
left join dim_channel ch on ch.channel_name = ol.channel
left join dim_payment pm on pm.payment_method = ol.payment_method;

-- A return inherits customer, product, store and channel from the sale it reverses,
-- and has two dates: when it was returned and when it was originally sold
-- (dim_date plays two roles: return date and order date).
create or replace table fact_returns as
select
    r.return_id,
    r.order_line_id                                               as sales_line_id,
    fs.order_id,
    cast(strftime(r.returned_date, '%Y%m%d') as integer)          as return_date_key,
    coalesce(fs.date_key, -1)                                     as order_date_key,
    coalesce(fs.customer_key, -1)                                 as customer_key,
    coalesce(fs.product_key, -1)                                  as product_key,
    coalesce(fs.store_key, -1)                                    as store_key,
    coalesce(fs.channel_key, -1)                                  as channel_key,
    coalesce(rr.return_reason_key, -1)                            as return_reason_key,
    r.quantity_returned,
    r.refund_amount,
    date_diff('day', strptime(cast(fs.date_key as varchar), '%Y%m%d')::date, r.returned_date)
                                                                  as days_to_return
from stg.returns r
left join fact_sales        fs on fs.sales_line_id = r.order_line_id
left join dim_return_reason rr on rr.return_reason = r.return_reason;
