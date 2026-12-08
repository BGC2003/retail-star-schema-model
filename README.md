# Star-schema data model (DuckDB + SQL)

[![Build and test](../../actions/workflows/build.yml/badge.svg)](../../actions/workflows/build.yml)

A dimensional model for a fictional UK homeware retailer, **Harbour & Home**, built in SQL on
DuckDB. It takes the cleaned output of my [data pipeline](https://github.com/BGC2003/PythonDataPipelineExample)
project and models it into fact and dimension tables that can be queried directly or loaded into the
[Power BI dashboard](https://github.com/BGC2003/retail-powerbi-dashboard).

```
raw CSV extracts ──► data_pipeline ──► staging/ (clean.csv) ──► SQL ──► star schema ──► Power BI
   (messy)           clean + validate                          DuckDB    + 20 data tests
```

**What it shows:** building and maintaining a data model. That means choosing a grain, using surrogate
keys, tracking history with a slowly changing dimension (Type 2), a role-playing date dimension, Unknown and
Guest members instead of NULL keys, cost captured at the time of sale, additive measures, automated data
tests run in CI on every push, and documented KPI queries.

| | |
|---|---|
| Fact tables | `fact_sales` (50,786 order lines), `fact_returns` (2,257 returns) |
| Dimensions | `dim_date`, `dim_customer` (SCD Type 2), `dim_product`, `dim_store`, `dim_channel`, `dim_payment`, `dim_return_reason` |
| Period | 1 Jan 2025 to 30 Nov 2026 |
| Build time | about 10 seconds, end to end |

## Quick start

```powershell
cd retail-star-schema-model
uv venv .venv; .venv\Scripts\Activate.ps1      # or: python -m venv .venv
uv pip install -r requirements.txt             # or: pip install -r requirements.txt
                                               # (installs data_pipeline from GitHub)

python build.py --generate      # generate raw/, clean it with data_pipeline, build, test, export
python scripts/run_kpis.py      # run the KPI queries -> docs/kpi_results.md
python -m pytest -q             # 7 end-to-end tests
```

`build.py` options:

| Option | Meaning |
|---|---|
| `--generate` | Generate the raw extracts first (seeded, so output is identical). Needed on a fresh clone: `raw/` isn't committed |
| `--skip-clean` | Model the committed `staging/` files without running `data_pipeline` |
| `--export-dir DIR` | Where to write the star tables as CSV (repeatable). Default `exports/` |
| `--db FILE` | DuckDB file to build. Default `warehouse.duckdb` |

To refresh the Power BI dashboard's data:

```powershell
python build.py --export-dir ../retail-powerbi-dashboard/data
```

Example output:

```
[build] ran sql/03_facts.sql
   fact_sales             50,786 rows
   fact_returns            2,257 rows
   PASS           dim_customer (SCD2) has exactly one current row per customer
   PASS           fact_sales reconciles to the staging row count
   PASS           returns are not larger than the sale they reverse, and happen after it
[build] 20/20 data tests passed
```

## The model

```mermaid
erDiagram
    dim_date ||--o{ fact_sales : date_key
    dim_customer ||--o{ fact_sales : customer_key
    dim_product ||--o{ fact_sales : product_key
    dim_store ||--o{ fact_sales : store_key
    dim_channel ||--o{ fact_sales : channel_key
    dim_payment ||--o{ fact_sales : payment_key
    dim_date ||--o{ fact_returns : "return_date_key / order_date_key"
    dim_customer ||--o{ fact_returns : customer_key
    dim_product ||--o{ fact_returns : product_key
    dim_store ||--o{ fact_returns : store_key
    dim_channel ||--o{ fact_returns : channel_key
    dim_return_reason ||--o{ fact_returns : return_reason_key
```

Key decisions, explained fully in **[docs/model_design.md](docs/model_design.md)**:

- **Grain:** `fact_sales` is one row per order line, the lowest level available, because discount and
  product only exist per line. `fact_returns` is a separate fact with its own date and reason.
- **Conformed dimensions:** sales and returns share dimensions, so "return rate by category / store /
  channel" is a simple join.
- **SCD Type 2 on loyalty tier:** each sale is linked to the tier the customer held *on that day*,
  so revenue by tier isn't rewritten when a customer is upgraded.
- **Role-playing date:** a return has an order date and a return date, both pointing at `dim_date`.
- **No NULL foreign keys:** `-1 Unknown` and `-2 Guest` members keep every row in the totals and
  make problems visible.
- **Cost at the time of sale:** `fact_sales.unit_cost` holds what each item cost when it was sold, so a
  supplier price rise doesn't rewrite last year's margin (see the Arden Interiors finding below).
- **Additive measures only:** ratios (margin %, AOV, return rate) are calculated when queried, never stored.

## KPI queries

[`sql/kpi_queries.sql`](sql/kpi_queries.sql) holds 10 business queries. `scripts/run_kpis.py` runs them and
writes the results to [`docs/kpi_results.md`](docs/kpi_results.md). Highlights (Jan-Nov 2026 vs Jan-Nov 2025):

| KPI | 2025 | 2026 | |
|---|---|---|---|
| Revenue | £1.48m | £1.63m | **+10.3%** |
| Gross margin | 46.8% | 45.3% | **−1.5 pts** |
| Discount rate (discount ÷ gross sales) | 3.8% | 6.8% | |
| Refunds as % of revenue | 3.6% | 5.1% | |
| Online revenue | | £490k | **+56%** (in-store −5%) |

What the queries uncover:

1. **Margin is falling because of Electronics.** Electronics discounting went from 4.1% to 13.2% of
   gross sales after a price-match campaign. Electronics revenue rose 25% but its margin fell from
   34.3% to 29.4%, and as the lowest-margin category it also grew its share of sales from 27% to 30%.
   The lower Electronics margin alone cost about £24k of gross profit.
2. **Garden returns nearly doubled (4.0% → 7.1%)**, and it's two products from one supplier: Rattan Bistro
   Set (21.9% return rate) and Folding Garden Chair (18.2%), both from GreenLeaf Outdoor. Three-quarters
   of those returns say "damaged or defective". Refunds on the two: £28.6k.
3. **A supplier cost rise is hiding in Home Decor.** Arden Interiors raised its costs 6% in January 2026
   (about £5.4k of extra cost this year). Home Decor margin slipped from 54.0% to 53.5%. Costing both years
   at today's prices, as a model without cost history would, shows it *rising* 1.3 pts instead.
4. **Discounts of 25% or more leave a 17% margin**, against 51% for full-price lines (query 4).
5. **Online is the growth engine:** 30% of revenue, up from 21%.

| # | Query | Shows |
|---|---|---|
| 1 | Headline scorecard | Revenue, GP, margin %, orders, AOV, discount rate, refund rate: YTD vs last year |
| 2 | Monthly trend | Revenue and margin by month, with YoY growth |
| 3 | Margin by category | Where gross profit moved, and the discount rate behind it |
| 4 | Discount depth vs margin | Margin in each discount band |
| 5 | Return rate by category | Units returned ÷ units sold, by month of sale |
| 6 | Worst products for returns | Return rate, share that is quality-related, refunds |
| 7 | Channel mix | Revenue share and growth by channel |
| 8 | Store league table | Revenue, margin, revenue per sq ft |
| 9 | Revenue by loyalty tier | Uses the SCD2 history to get the tier at the time of sale |
| 10 | Repeat-customer rate | Share of 2026 customers with 2+ orders |

## Project layout

```
retail-star-schema-model/
├── build.py                  # orchestrates: clean -> staging views -> dims -> facts -> tests -> export
├── raw/                      # source extracts (generated by --generate; git-ignored)
├── specs/                    # data_pipeline rules for each source (types, required, allowed values...)
├── staging/<source>/         # data_pipeline output: clean.csv, rejected.csv, run_report.json, profile.csv
├── sql/
│   ├── 01_staging.sql        # typed, conformed views over the clean files
│   ├── 02_dimensions.sql     # dim_date, dim_store, dim_product, dim_customer (SCD2), small dims
│   ├── 03_facts.sql          # fact_sales, fact_returns
│   ├── 04_tests.sql          # 20 data tests
│   └── kpi_queries.sql       # 10 KPI queries
├── scripts/
│   ├── generate_raw.py       # builds the raw extracts (seeded)
│   └── run_kpis.py           # runs kpi_queries.sql -> docs/kpi_results.md
├── tests/test_model.py       # pytest: rebuilds into a temp DB and checks it
├── docs/
│   ├── model_design.md       # design doc + data dictionary
│   └── kpi_results.md        # generated KPI results
├── exports/                  # star tables as CSV (git-ignored; rebuilt by build.py)
└── .github/workflows/build.yml  # CI: generate, clean, build, test on every push
```

## Maintaining the model

| Change | Where | What to check |
|---|---|---|
| A source adds a column | `specs/<source>_spec.json` (or the pipeline reports schema drift and stops), then `01_staging.sql` | Rebuild; tests still pass |
| New attribute on a dimension | `02_dimensions.sql` | Decide Type 1 (overwrite) or Type 2 (history) first |
| New channel / payment method / return reason | The `values` list in `02_dimensions.sql` | The test *"channel and payment always map"* fails until you do this, by design |
| New business process (e.g. stock levels) | New fact in `03_facts.sql` that reuses the existing dimensions | Add grain, FK and reconciliation tests to `04_tests.sql` |
| New KPI | `sql/kpi_queries.sql` with a `-- kpi:` header | `python scripts/run_kpis.py` |

## Data

The data is synthetic, generated by `scripts/generate_raw.py` with a fixed seed. The generator plants
realistic problems (prices as `£24.99`, mixed date formats, lower-case categories, duplicates, zero
quantities, future dates, an unknown SKU) and realistic business patterns (seasonality, an online shift,
a discount campaign, a supplier quality issue, a supplier cost rise). The findings above show the method
working. They are not facts about a real company.

**The planted patterns are known answers, and that is the point.** Because I know what is in the data,
I can check that the model finds it. The four patterns are:
- Electronics price-matching from March 2026.
- GreenLeaf defects from April to September 2026.
- Online growth in 2026.
- Arden's 6% cost rise from January 2026.

The cleaning has known answers too: there are 15 bad rows and 4 exact duplicates in the raw files, and every
one ends up rejected or dropped, with a reason. The orphan SKU lands on Unknown product. On top of that, the 20 data tests and the
reconciliation to the Power BI cards (to the penny) check the parts that have no planted answer.
