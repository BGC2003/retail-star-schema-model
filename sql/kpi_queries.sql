-- =====================================================================================
-- kpi_queries.sql
-- Business KPI queries against the star schema. Every query follows the same pattern:
-- start from a fact, join only the dimensions needed, aggregate additive measures,
-- and compute ratios last.
--
-- Data runs to 30 Nov 2026, so "YTD" compares Jan-Nov 2026 with Jan-Nov 2025
-- (like for like). Run them all with:  python scripts/run_kpis.py
-- =====================================================================================

-- kpi: 1. Headline scorecard - YTD 2026 vs YTD 2025
with sales as (
    select d.year,
           sum(f.net_amount)              as revenue,
           sum(f.gross_profit)            as gross_profit,
           count(distinct f.order_id)     as orders,
           sum(f.quantity)                as units,
           sum(f.discount_amount)         as discounts,
           sum(f.gross_amount)            as gross_sales
    from fact_sales f
    join dim_date d on d.date_key = f.date_key
    where d.month_number <= 11
    group by d.year
),
rets as (
    select d.year, sum(r.refund_amount) as refunds
    from fact_returns r
    join dim_date d on d.date_key = r.order_date_key        -- returns attributed to month of sale
    where d.month_number <= 11
    group by d.year
)
select s.year,
       round(s.revenue, 0)                                   as revenue,
       round(s.gross_profit, 0)                              as gross_profit,
       round(100 * s.gross_profit / s.revenue, 1)            as gross_margin_pct,
       s.orders,
       round(s.revenue / s.orders, 2)                        as avg_order_value,
       round(100 * s.discounts / s.gross_sales, 1)           as discount_rate_pct,
       round(100 * r.refunds / s.revenue, 1)                 as return_rate_pct_of_revenue
from sales s join rets r using (year)
order by s.year;

-- kpi: 2. Monthly revenue and gross margin with year-on-year growth
with m as (
    select d.year, d.month_number, d.month_short,
           sum(f.net_amount)   as revenue,
           sum(f.gross_profit) as gross_profit
    from fact_sales f
    join dim_date d on d.date_key = f.date_key
    group by all
)
select cy.month_short                                              as month,
       round(py.revenue, 0)                                        as revenue_2025,
       round(cy.revenue, 0)                                        as revenue_2026,
       round(100 * (cy.revenue / py.revenue - 1), 1)               as revenue_yoy_pct,
       round(100 * py.gross_profit / py.revenue, 1)                as gm_pct_2025,
       round(100 * cy.gross_profit / cy.revenue, 1)                as gm_pct_2026
from m cy
join m py on py.month_number = cy.month_number and py.year = cy.year - 1
where cy.year = 2026
order by cy.month_number;

-- kpi: 3. Gross margin by category - where did the margin go?
with c as (
    select p.category, d.year,
           sum(f.net_amount)        as revenue,
           sum(f.gross_profit)      as gross_profit,
           sum(f.discount_amount)   as discounts,
           sum(f.gross_amount)      as gross_sales
    from fact_sales f
    join dim_date d    on d.date_key = f.date_key
    join dim_product p on p.product_key = f.product_key
    where d.month_number <= 11
    group by all
)
select cy.category,
       round(cy.revenue, 0)                                                as revenue_2026,
       round(100 * (cy.revenue / py.revenue - 1), 1)                       as revenue_yoy_pct,
       round(100 * py.discounts / py.gross_sales, 1)                       as discount_rate_2025,
       round(100 * cy.discounts / cy.gross_sales, 1)                       as discount_rate_2026,
       round(100 * py.gross_profit / py.revenue, 1)                        as gm_pct_2025,
       round(100 * cy.gross_profit / cy.revenue, 1)                        as gm_pct_2026,
       round(cy.gross_profit - py.gross_profit, 0)                         as gross_profit_change
from c cy
join c py on py.category = cy.category and py.year = 2025
where cy.year = 2026
order by gross_profit_change;

-- kpi: 4. Discount depth vs margin (2026 YTD)
select case when f.discount_pct = 0     then '0. No discount'
            when f.discount_pct < 0.15  then '1. Under 15%'
            when f.discount_pct < 0.25  then '2. 15% - 24%'
            else                              '3. 25% and over' end      as discount_band,
       count(*)                                                          as order_lines,
       round(sum(f.net_amount), 0)                                       as revenue,
       round(100 * sum(f.gross_profit) / sum(f.net_amount), 1)           as gross_margin_pct
from fact_sales f
join dim_date d on d.date_key = f.date_key
where d.year = 2026
group by 1
order by 1;

-- kpi: 5. Return rate by category (units returned / units sold, by month of sale)
with sold as (
    select p.category, d.year, sum(f.quantity) as units_sold
    from fact_sales f
    join dim_product p on p.product_key = f.product_key
    join dim_date d    on d.date_key = f.date_key
    where d.month_number <= 11
    group by all
),
ret as (
    select p.category, d.year, sum(r.quantity_returned) as units_returned, sum(r.refund_amount) as refunds
    from fact_returns r
    join dim_product p on p.product_key = r.product_key
    join dim_date d    on d.date_key = r.order_date_key
    where d.month_number <= 11
    group by all
)
select s.category,
       round(100 * r25.units_returned / s25.units_sold, 1)  as return_rate_2025,
       round(100 * r.units_returned / s.units_sold, 1)      as return_rate_2026,
       round(r.refunds, 0)                                  as refunds_2026
from sold s
join ret r    on r.category = s.category and r.year = s.year
join sold s25 on s25.category = s.category and s25.year = 2025
join ret r25  on r25.category = s.category and r25.year = 2025
where s.year = 2026
order by return_rate_2026 desc;

-- kpi: 6. Products with the highest return rate in 2026 (min 100 units sold)
with sold as (
    select f.product_key, sum(f.quantity) as units_sold
    from fact_sales f join dim_date d on d.date_key = f.date_key
    where d.year = 2026 group by 1
),
ret as (
    select r.product_key,
           sum(r.quantity_returned) as units_returned,
           sum(r.refund_amount)     as refunds,
           sum(case when rr.reason_group = 'Product quality' then r.quantity_returned else 0 end) as quality_units
    from fact_returns r
    join dim_date d on d.date_key = r.order_date_key
    join dim_return_reason rr on rr.return_reason_key = r.return_reason_key
    where d.year = 2026 group by 1
)
select p.product_name, p.category, p.supplier,
       s.units_sold,
       r.units_returned,
       round(100 * r.units_returned / s.units_sold, 1)   as return_rate_pct,
       round(100 * r.quality_units / r.units_returned, 0) as pct_quality_related,
       round(r.refunds, 0)                               as refunds
from sold s
join ret r using (product_key)
join dim_product p using (product_key)
where s.units_sold >= 100
order by return_rate_pct desc
limit 8;

-- kpi: 7. Channel mix and growth (YTD)
with ch as (
    select c.channel_name, c.sort_order, d.year,
           sum(f.net_amount) as revenue, count(distinct f.order_id) as orders
    from fact_sales f
    join dim_channel c on c.channel_key = f.channel_key
    join dim_date d    on d.date_key = f.date_key
    where d.month_number <= 11
    group by all
)
select cy.channel_name                                                       as channel,
       round(cy.revenue, 0)                                                  as revenue_2026,
       round(100 * (cy.revenue / py.revenue - 1), 1)                         as revenue_yoy_pct,
       round(100 * cy.revenue / sum(cy.revenue) over (), 1)                  as share_2026_pct,
       round(100 * py.revenue / sum(py.revenue) over (), 1)                  as share_2025_pct,
       round(cy.revenue / cy.orders, 2)                                      as aov_2026
from ch cy
join ch py on py.channel_name = cy.channel_name and py.year = 2025
where cy.year = 2026
order by cy.sort_order;

-- kpi: 8. Store league table, 2026 YTD (physical stores: in-store + click & collect)
select s.store_name, s.region,
       round(sum(f.net_amount), 0)                                   as revenue,
       round(100 * sum(f.gross_profit) / sum(f.net_amount), 1)       as gross_margin_pct,
       round(sum(f.net_amount) / any_value(s.floor_area_sqft), 2)    as revenue_per_sqft,
       count(distinct f.order_id)                                    as orders
from fact_sales f
join dim_store s on s.store_key = f.store_key
join dim_date d  on d.date_key = f.date_key
where d.year = 2026 and not s.is_online
group by s.store_name, s.region
order by revenue desc;

-- kpi: 9. Revenue by loyalty tier at the time of sale (uses the SCD Type 2 history)
-- Guests have no account, so customer counts and orders per customer are left blank for them.
select c.loyalty_tier,
       count(distinct case when f.customer_key > 0 then c.customer_id end)  as customers,
       round(sum(f.net_amount), 0)                                          as revenue,
       round(100 * sum(f.net_amount) / sum(sum(f.net_amount)) over (), 1)   as revenue_share_pct,
       round(sum(f.net_amount) / count(distinct f.order_id), 2)             as avg_order_value,
       round(count(distinct f.order_id)
             / nullif(count(distinct case when f.customer_key > 0 then c.customer_id end), 0), 2)
                                                                            as orders_per_customer
from fact_sales f
join dim_customer c on c.customer_key = f.customer_key
join dim_date d     on d.date_key = f.date_key
where d.year = 2026
group by c.loyalty_tier
order by revenue desc;

-- kpi: 10. Repeat-customer rate - share of 2026 customers with 2+ orders in the year
with per_customer as (
    select c.customer_id, count(distinct f.order_id) as orders
    from fact_sales f
    join dim_customer c on c.customer_key = f.customer_key
    join dim_date d     on d.date_key = f.date_key
    where d.year = 2026 and f.customer_key > 0            -- excludes guests and unknowns
    group by c.customer_id
)
select count(*)                                                    as active_customers,
       sum(case when orders >= 2 then 1 else 0 end)                as repeat_customers,
       round(100 * avg(case when orders >= 2 then 1 else 0 end), 1) as repeat_rate_pct
from per_customer;
