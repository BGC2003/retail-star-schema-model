# Model design: Harbour & Home sales star schema

This document explains what the model is for, how it is shaped, and the decisions behind it.
Table and column details are in the [data dictionary](#5-data-dictionary).

## 1. Business context

Harbour & Home is a fictional UK homeware retailer: 7 shops, a website, and click & collect.
The operational systems export order lines, returns, customers, products and stores as flat files.
Those files are messy, so they are cleaned by the `data_pipeline` project first. This model
turns the cleaned files into a **dimensional model** that analysts and Power BI can query directly.

The questions it has to answer:

| Question | Needs |
|---|---|
| How much did we sell, and at what margin? By month, category, store, channel? | Sales amounts, cost, discount at order-line level, with date, product, store and channel |
| Is discounting worth it? | Discount amount and percentage on every line |
| What are we refunding, and why? | Returns with reason, linked back to the original sale |
| Who buys from us, and does loyalty tier matter? | Customer attributes as they were on the day of the sale |

## 2. Shape of the model

Two business processes, **sales** and **returns**, each get a fact table. They share the same
(conformed) dimensions, which makes this a small *constellation* of two stars.

```mermaid
erDiagram
    dim_date          ||--o{ fact_sales   : "date_key"
    dim_customer      ||--o{ fact_sales   : "customer_key"
    dim_product       ||--o{ fact_sales   : "product_key"
    dim_store         ||--o{ fact_sales   : "store_key"
    dim_channel       ||--o{ fact_sales   : "channel_key"
    dim_payment       ||--o{ fact_sales   : "payment_key"

    dim_date          ||--o{ fact_returns : "return_date_key"
    dim_date          ||--o{ fact_returns : "order_date_key (role-playing)"
    dim_customer      ||--o{ fact_returns : "customer_key"
    dim_product       ||--o{ fact_returns : "product_key"
    dim_store         ||--o{ fact_returns : "store_key"
    dim_channel       ||--o{ fact_returns : "channel_key"
    dim_return_reason ||--o{ fact_returns : "return_reason_key"

    fact_sales {
        varchar sales_line_id PK "degenerate"
        varchar order_id "degenerate"
        int date_key FK
        int customer_key FK
        int product_key FK
        int store_key FK
        int channel_key FK
        int payment_key FK
        int quantity
        decimal gross_amount
        decimal discount_amount
        decimal net_amount
        decimal cost_amount
        decimal gross_profit
    }
    fact_returns {
        varchar return_id PK
        varchar sales_line_id "links to the sale"
        int return_date_key FK
        int order_date_key FK
        int return_reason_key FK
        int quantity_returned
        decimal refund_amount
        int days_to_return
    }
    dim_customer {
        int customer_key PK
        varchar customer_id "business key"
        varchar loyalty_tier "SCD Type 2"
        date valid_from
        date valid_to
        boolean is_current
    }
```

### Layers

```
raw/          source extracts as delivered (messy)
  │  data_pipeline: tidy names, parse dates & money, dedupe, validate against specs/
staging/      clean.csv + rejected.csv + run_report.json per source
  │  sql/01_staging.sql   typed views (stg.*): explicit casts, conformed values, no filtering
  │  sql/02_dimensions.sql
  │  sql/03_facts.sql
warehouse.duckdb   the star schema
  │  sql/04_tests.sql     18 data tests; the build fails if any test returns rows
exports/      one CSV per star table, read by Power BI
```

Keeping cleaning (Python) apart from modelling (SQL) means each has one job: the pipeline decides
whether a *row* is valid, the model decides how valid rows *relate* to each other.

## 3. Grain

Grain is decided first, because every other choice follows from it.

| Fact | Grain | Why this grain |
|---|---|---|
| `fact_sales` | One row per **order line** (one product on one order) | The lowest level the source provides. Discount and product only exist at line level, so anything coarser (an order) would lose the ability to answer "which products are discounted". Order-level figures (orders, AOV) are still available with `count(distinct order_id)`. |
| `fact_returns` | One row per **return event on an order line** | A line can be returned in part, and later. Keeping returns as their own fact (not columns on the sale) stops sales rows from changing after the event, and lets returns carry their own date and reason. |

## 4. Design decisions

### Surrogate keys
Each dimension has an integer `<name>_key` that the facts reference. The source's own identifier
(`sku`, `store_code`, `customer_id`) is kept as an ordinary column. Surrogate keys:
- let one customer have several rows over time (needed for SCD Type 2, below);
- keep the facts narrow and joins fast (integers rather than strings);
- protect the model if a source system reuses or reformats its codes.

`dim_date` is the exception: its key is the readable integer `yyyymmdd` (e.g. `20261130`). Dates
never change, so a meaningful key costs nothing and makes facts easy to read.

### Unknown and Guest members: no NULL foreign keys
Every dimension has a `-1 Unknown` row, and `dim_customer` also has `-2 Guest`. A fact row that
can't be matched is pointed at one of these rather than left NULL. That way:
- totals never silently drop rows (an inner join to a NULL key loses the row);
- "Unknown" shows up in reports as a visible bucket that someone can investigate;
- Power BI relationships behave predictably.

There is one real example in the data: an order line for SKU `999999`, which passed the pipeline's
format checks (6 digits) but isn't in the product catalogue. It lands on *Unknown product*;
its cost still comes from the till, and a test (`test_orphan_sku_lands_on_unknown_product`) keeps it visible.

27% of order lines are guest checkouts (no customer ID). They're a normal business case, not a
data error, so they get their own `Guest` member instead of being mixed in with Unknown.

### Slowly changing dimension (Type 2) on customer loyalty tier
Customers move between Bronze, Silver and Gold. If the dimension only held the *current* tier,
a customer who became Gold in 2026 would make all their 2025 Bronze-era spending look like Gold
spending, and revenue by tier would be wrong.

So `dim_customer` keeps one row per customer **per tier period**:

| customer_key | customer_id | loyalty_tier | valid_from | valid_to | is_current |
|---|---|---|---|---|---|
| 1 | C00001 | Bronze | 2024-09-22 | 2025-11-21 | false |
| 2 | C00001 | Silver | 2025-11-22 | 2026-03-29 | false |
| 3 | C00001 | Gold | 2026-03-30 | 9999-12-31 | true |

The fact load joins on `customer_id` **and** `order date between valid_from and valid_to`, so each
sale points at the version that was true on the day. Tests check that there is exactly one current
row per customer and that versions never overlap or leave gaps. Other customer attributes (region,
age band) are treated as Type 1: overwritten, because history of them isn't needed.

`dim_product` is Type 1 throughout: latest name, category and **current** cost.

### Cost at time of sale: on the fact, not as product history
Product cost changes too. Arden Interiors raised its costs 6% on 1 January 2026. If margin were
calculated from `dim_product.unit_cost`, every 2025 sale would be costed at the 2026 price, so
2025 margin would look too low and the year-on-year change would look better than it was.

There are two ways to keep the history:

| Option | How | When it fits |
|---|---|---|
| SCD Type 2 on `dim_product` | A new product row each time the cost changes; sales join to the row valid on the day | Descriptive attributes that change slowly and that people filter by (like loyalty tier) |
| **Cost on the fact** (chosen) | The till records the cost of each item when it is sold; `fact_sales.unit_cost` keeps it | Numbers that belong to the transaction itself, like price and cost |

Cost is a number about the sale, not a description of the product, so it goes on the fact, the same
way `unit_price` does. `dim_product.unit_cost` stays as today's cost for reference (list margin, price
bands). A test checks the two agree for the latest month.

What it changes (Jan-Nov, 2026 vs 2025):

| | Cost at time of sale (model) | Today's cost for both years |
|---|---|---|
| Home Decor margin | 54.0% → 53.5% (**−0.5 pts**) | 52.2% → 53.5% (+1.3 pts) |
| Company margin | 46.8% → 45.3% (**−1.5 pts**) | 46.5% → 45.3% (−1.2 pts) |

With today's cost, Home Decor would look like it was improving when it was actually getting worse,
and the margin decline would be understated by 0.3 pts.

### Role-playing date dimension
A return has two dates: when the item was **sold** and when it was **returned**. Both keys point at
the same `dim_date`. Analysts choose which one to use:
- *return rate* uses `order_date_key` (returns of items sold in a month ÷ units sold that month),
  so a November sale returned in December counts against November;
- *refunds paid this month* (cash view) uses `return_date_key`.

In Power BI the order-date relationship is the active one and the return-date relationship is
inactive, switched on with `USERELATIONSHIP` in the measures that need it.

### Additive measures only; ratios calculated at query time
The facts store only amounts that can be summed: `gross_amount`, `discount_amount`, `net_amount`,
`cost_amount`, `gross_profit`, `quantity`, `refund_amount`. Ratios such as margin %, discount
rate, AOV and return rate are **never stored**, because averaging stored percentages gives the
wrong answer (the average of the stores' margin % is not the company's margin %). They are
calculated as `sum(numerator) / sum(denominator)` in SQL or as DAX measures.

`net_amount` is defined as `gross_amount - discount_amount`, with each part rounded to pence first,
so the parts always add up exactly (a test checks this on every row).

### Small fixed dimensions instead of text on the fact
Channel, payment method and return reason have only a few values, so they could have stayed as text
columns on the fact. They're dimensions because each value has an attribute worth grouping by
(`channel_type`: Physical / Digital / Omnichannel; `payment_type`; `reason_group`: Product quality /
Customer preference / Fulfilment). Their keys are hard-coded so they never change between
rebuilds, and a test fails if a new value appears in the source without being added.

### Degenerate dimensions
`order_id` and `sales_line_id` stay on the fact without a dimension, as there's nothing else to say
about an order. `order_id` is what makes order counts and AOV possible.

### Full rebuild rather than incremental load
The whole warehouse rebuilds from the staging files in about 10 seconds, so `build.py` drops and
recreates it each run. That's simpler and can't drift. The SCD Type 2 logic is still correct because
it's driven from the full tier history file. At larger volumes the facts would switch to an
incremental `insert ... where date_key > (select max(date_key) ...)` and the customer dimension to a
`merge` that closes old versions; the table design wouldn't change.

## 5. Data dictionary

### fact_sales: 50,786 rows, one per order line

| Column | Type | Description |
|---|---|---|
| sales_line_id | varchar | Order line ID from the source (`ORD-100001-1`). Unique. |
| order_id | varchar | Order the line belongs to. Use `count(distinct)` for order counts. |
| line_number | int | Position on the order. |
| date_key | int → dim_date | Order date. |
| customer_key | int → dim_customer | Customer version valid on the order date; `-2` guest, `-1` unknown. |
| product_key | int → dim_product | `-1` if the SKU isn't in the catalogue. |
| store_key | int → dim_store | Store that served the order (`WEB` for online). |
| channel_key | int → dim_channel | In-store, Online, Click & Collect. |
| payment_key | int → dim_payment | Payment method. |
| order_hour | int | Hour of day (8-21). |
| promo_code | varchar | `SEASONAL`, `PRICEMATCH`, `BLACKFRIDAY` or blank. |
| quantity | int | Units. |
| unit_price | decimal | Shelf price charged before discount. |
| unit_cost | decimal | Cost of one unit **at the time of sale**, as recorded by the till. |
| discount_pct | decimal | Discount as a fraction (0.20 = 20%). |
| gross_amount | decimal | `quantity × unit_price`. |
| discount_amount | decimal | `gross_amount × discount_pct`. |
| net_amount | decimal | `gross_amount − discount_amount`. **This is "revenue" everywhere.** |
| cost_amount | decimal | `quantity × unit_cost` (cost at the time of sale). |
| gross_profit | decimal | `net_amount − cost_amount`. |
| is_discounted | boolean | `discount_pct > 0`. |
| discount_band | varchar | `0. No discount`, `1. Under 15%`, `2. 15% - 24%`, `3. 25% and over` (numbered so it sorts). |

### fact_returns: 2,257 rows, one per return

| Column | Type | Description |
|---|---|---|
| return_id | varchar | Return ID from the source. Unique. |
| sales_line_id | varchar | The order line being returned (links to `fact_sales`). |
| order_id | varchar | Original order. |
| return_date_key | int → dim_date | Date the return was processed. |
| order_date_key | int → dim_date | Date of the original sale (role-playing). |
| customer_key, product_key, store_key, channel_key | int | Copied from the original sale, so returns slice exactly like sales. |
| return_reason_key | int → dim_return_reason | Reason given. |
| quantity_returned | int | Units returned (≤ units sold on the line). |
| refund_amount | decimal | Money refunded (≤ the line's net amount). |
| days_to_return | int | Days between sale and return. |

### Dimensions

| Table | Rows | Key | Notable columns |
|---|---|---|---|
| dim_date | 730 | date_key (yyyymmdd) | year, quarter, month_name, year_month, year_month_number (sort key), iso_week, day_name, is_weekend, fiscal_year (April start, e.g. `FY2026/27`), has_sales_data (true up to the last day with sales; lets "same period last year" compare Jan-Nov with Jan-Nov) |
| dim_store | 9 | store_key | store_code, store_name, city, region, country, store_format, is_online, opened_date, floor_area_sqft |
| dim_channel | 4 | channel_key | channel_name, channel_type, sort_order |
| dim_payment | 6 | payment_key | payment_method, payment_type |
| dim_product | 51 | product_key | sku, product_name, category, subcategory, brand, supplier, unit_cost (today's cost), list_price, list_margin_pct, price_band |
| dim_customer | 8,404 | customer_key | customer_id, loyalty_tier (Type 2), region, home_city, age_band, signup_date, email_opt_in, version_number, valid_from, valid_to, is_current |
| dim_return_reason | 6 | return_reason_key | return_reason, reason_group |

Row counts include the Unknown/Guest members. `dim_customer` has 6,000 customers and 2,402 tier
changes.

## 6. Data quality

Quality is checked twice, at different levels.

**Row level (data_pipeline, before the model).** Each source has a spec in `specs/`. On the current
data it rejected:

| Source | In | Rejected | Why |
|---|---|---|---|
| order_lines | 50,799 | 10 (+3 duplicates dropped) | quantity `0`, `-1` and `"two"`; price `N/A`; impossible and future dates; discount 140%; payment `Bitcoin`; channel `Telephone`; SKU `ABC123` |
| customers | 6,002 | 2 | missing ID, duplicate ID, region `Atlantis`, opt-in `sometimes` |
| products | 52 | 1 (+1 duplicate) | missing SKU |
| returns | 2,259 | 2 | quantity `0`, missing reason |

Rejected rows, with the reason, are in `staging/<source>/rejected.csv`.

**Model level (`sql/04_tests.sql`, after the build).** 20 tests covering primary-key uniqueness,
every foreign key resolving, SCD2 integrity (one current row, no overlaps or gaps), reconciliation
of fact row counts to staging, amount arithmetic, and returns never exceeding the sale they
reverse, and cost at the time of sale being present and agreeing with current cost for the latest month. Each test is a query that returns offending rows; the build fails on any result.

## 7. How Power BI uses it

The exported star loads into Power BI as-is: one table per dimension and fact, single-direction
one-to-many relationships from each dimension to the facts, and `dim_date` marked as the date table.
Business logic that belongs in the model (grain, history, unknown members, amounts) lives here in SQL;
only aggregation logic (ratios, time intelligence) lives in DAX. See `../powerbi_dashboard`.

## 8. Limitations and next steps

- **Returns are linked by order line ID only.** If the till system allowed returns without a
  receipt, those would need their own unknown-sale handling.
- **Synthetic data.** The source data is generated (seeded, reproducible) by `scripts/generate_raw.py`
  with four business patterns planted on purpose (Electronics price-matching, GreenLeaf defects,
  online growth, the Arden cost rise). They act as known answers: the model and dashboard are
  checked by whether they find them. The findings illustrate the method, not a real company.
- **Next:** an order-level aggregate fact (`fact_orders`) for basket analysis, and a monthly
  snapshot of inventory to join stock levels to sales.
