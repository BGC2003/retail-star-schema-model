"""Rebuild the model into a temporary database and check it end to end.

Uses the committed staging/ files, so it runs without the data_pipeline project.
"""
import sys
from pathlib import Path

import duckdb
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import build  # noqa: E402


@pytest.fixture(scope="module")
def db(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("model")
    path = tmp / "test.duckdb"
    assert build.main(["--skip-clean", "--db", str(path), "--export-dir", str(tmp / "exports")]) == 0
    con = duckdb.connect(str(path), read_only=True)
    yield con, tmp
    con.close()


def test_all_star_tables_exported(db):
    _, tmp = db
    for t in build.STAR_TABLES:
        assert (tmp / "exports" / f"{t}.csv").stat().st_size > 0


def test_sales_reconcile_to_pipeline_output(db):
    con, _ = db
    staged = con.execute("select count(*), sum(cast(qty as int)) from read_csv(?, all_varchar=true)",
                         [str(ROOT / "staging" / "order_lines" / "clean.csv")]).fetchone()
    model = con.execute("select count(*), sum(quantity) from fact_sales").fetchone()
    assert staged == model


def test_scd2_picks_the_tier_valid_on_the_order_date(db):
    con, _ = db
    wrong = con.execute("""
        select count(*) from fact_sales f
        join dim_customer c using (customer_key)
        join dim_date d using (date_key)
        where f.customer_key > 0 and not (d.full_date between c.valid_from and c.valid_to)
    """).fetchone()[0]
    assert wrong == 0


def test_some_customers_changed_tier(db):
    con, _ = db
    changed = con.execute("select count(*) from dim_customer where version_number > 1").fetchone()[0]
    assert changed > 0


def test_guest_orders_use_the_guest_member(db):
    con, _ = db
    guests = con.execute("select count(*) from fact_sales where customer_key = -2").fetchone()[0]
    assert guests > 0


def test_orphan_sku_lands_on_unknown_product(db):
    con, _ = db
    n = con.execute("select count(*) from fact_sales where product_key = -1").fetchone()[0]
    assert n == 1          # the planted SKU 999999 row


def test_measures_are_additive_and_consistent(db):
    con, _ = db
    gross, disc, net = con.execute(
        "select sum(gross_amount), sum(discount_amount), sum(net_amount) from fact_sales").fetchone()
    assert net == gross - disc
