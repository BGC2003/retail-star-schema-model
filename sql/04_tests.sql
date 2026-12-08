-- =====================================================================================
-- 04_tests.sql
-- Data tests. Each test is a query that returns the rows breaking a rule, so a passing
-- test returns nothing. build.py runs every block headed by a "test:" comment and fails
-- the build if any returns rows.
-- =====================================================================================

-- test: dim_date has one row per date_key
select date_key from dim_date group by date_key having count(*) > 1;

-- test: dim_store primary key is unique
select store_key from dim_store group by store_key having count(*) > 1;

-- test: dim_product primary key and sku are unique
select sku from dim_product group by sku having count(*) > 1
union all
select cast(product_key as varchar) from dim_product group by product_key having count(*) > 1;

-- test: dim_customer primary key is unique
select customer_key from dim_customer group by customer_key having count(*) > 1;

-- test: dim_customer (SCD2) has exactly one current row per customer
select customer_id from dim_customer group by customer_id having sum(case when is_current then 1 else 0 end) <> 1;

-- test: dim_customer (SCD2) versions do not overlap or leave gaps
select customer_id from (
    select customer_id, valid_from,
           lag(valid_to) over (partition by customer_id order by valid_from) as prev_to
    from dim_customer
) where prev_to is not null and valid_from <> prev_to + interval 1 day;

-- test: dim_customer (SCD2) valid_from is not after valid_to
select customer_key from dim_customer where valid_from > valid_to;

-- test: fact_sales grain - one row per order line
select sales_line_id from fact_sales group by sales_line_id having count(*) > 1;

-- test: fact_sales reconciles to the staging row count
select 1 from (select (select count(*) from fact_sales) as f, (select count(*) from stg.order_lines) as s) where f <> s;

-- test: fact_sales foreign keys all resolve to a dimension row
select sales_line_id from fact_sales f
where not exists (select 1 from dim_date     d where d.date_key     = f.date_key)
   or not exists (select 1 from dim_customer d where d.customer_key = f.customer_key)
   or not exists (select 1 from dim_product  d where d.product_key  = f.product_key)
   or not exists (select 1 from dim_store    d where d.store_key    = f.store_key)
   or not exists (select 1 from dim_channel  d where d.channel_key  = f.channel_key)
   or not exists (select 1 from dim_payment  d where d.payment_key  = f.payment_key);

-- test: fact_sales channel and payment always map (no Unknown members used)
select sales_line_id from fact_sales where channel_key = -1 or payment_key = -1;

-- test: known customers always match a dimension version valid on the order date
select f.sales_line_id from fact_sales f
join stg.order_lines ol on ol.order_line_id = f.sales_line_id
where ol.customer_id is not null and f.customer_key = -1;

-- test: fact_sales amounts are consistent (net = gross - discount, nothing negative)
select sales_line_id from fact_sales
where net_amount <> gross_amount - discount_amount
   or gross_amount < 0 or discount_amount < 0 or net_amount < 0
   or discount_amount > gross_amount;

-- test: fact_returns grain - one row per return
select return_id from fact_returns group by return_id having count(*) > 1;

-- test: fact_returns foreign keys all resolve to a dimension row
select return_id from fact_returns f
where not exists (select 1 from dim_date          d where d.date_key          = f.return_date_key)
   or not exists (select 1 from dim_date          d where d.date_key          = f.order_date_key)
   or not exists (select 1 from dim_product       d where d.product_key       = f.product_key)
   or not exists (select 1 from dim_customer      d where d.customer_key      = f.customer_key)
   or not exists (select 1 from dim_store         d where d.store_key         = f.store_key)
   or not exists (select 1 from dim_return_reason d where d.return_reason_key = f.return_reason_key);

-- test: every return links back to a sale
select return_id from fact_returns where order_date_key = -1;

-- test: returns are not larger than the sale they reverse, and happen after it
select r.return_id from fact_returns r
join fact_sales s using (sales_line_id)
where r.quantity_returned > s.quantity
   or r.refund_amount > s.net_amount + 0.01
   or r.return_date_key < s.date_key;

-- test: one line is not returned more times than it was bought
select r.sales_line_id from fact_returns r
join fact_sales s using (sales_line_id)
group by r.sales_line_id, s.quantity
having sum(r.quantity_returned) > s.quantity;

-- test: every sale carries its cost at the time of sale
select sales_line_id from fact_sales where unit_cost is null or unit_cost < 0;

-- test: in the latest month, cost at time of sale agrees with the product's current cost
select s.sales_line_id from fact_sales s
join dim_product p using (product_key)
where s.date_key >= (select max(date_key) // 100 * 100 from fact_sales)
  and s.unit_cost <> p.unit_cost;
