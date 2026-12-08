"""Build the Harbour & Home star schema end to end.

    raw/*.csv ──(data_pipeline: clean + validate)──► staging/<name>/clean.csv
              ──(sql/01..03)──► DuckDB star schema (warehouse.duckdb)
              ──(sql/04)──────► data tests (build fails if any test finds rows)
              ──(export)──────► exports/*.csv for Power BI

Usage:
    python build.py                    # clean, model, test, export
    python build.py --generate         # also regenerate the raw extracts first
    python build.py --skip-clean       # model from the existing staging/ files
    python build.py --export-dir ../powerbi_dashboard/data
"""
from __future__ import annotations

import argparse
import importlib.util
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parent
PIPELINE_DIR = (ROOT / ".." / "data_pipeline").resolve()
SOURCES = ["stores", "products", "customers", "customer_tier_history", "order_lines", "returns"]
SQL_LAYERS = ["01_staging.sql", "02_dimensions.sql", "03_facts.sql"]
STAR_TABLES = ["dim_date", "dim_store", "dim_channel", "dim_payment", "dim_product", "dim_customer",
               "dim_return_reason", "fact_sales", "fact_returns"]


def log(msg: str) -> None:
    print(f"[build] {msg}", flush=True)


def clean_sources() -> None:
    """Run every raw extract through the data_pipeline project (clean, validate, quality gate)."""
    # Normally data_pipeline is pip-installed from GitHub (see requirements.txt). A local
    # checkout next to this folder is used instead if there is one, for working on both at once.
    env = dict(os.environ)
    if (PIPELINE_DIR / "pipeline").is_dir():
        env["PYTHONPATH"] = str(PIPELINE_DIR)
    elif importlib.util.find_spec("pipeline") is None:
        sys.exit("data_pipeline is not installed. Run: pip install -r requirements.txt "
                 "(or use --skip-clean to model the existing staging/ files).")
    for name in SOURCES:
        cmd = [sys.executable, "-m", "pipeline", str(ROOT / "raw" / f"{name}.csv"),
               "--spec", str(ROOT / "specs" / f"{name}_spec.json"),
               "--name", name, "--out", str(ROOT / "staging" / name), "--log-level", "WARNING"]
        result = subprocess.run(cmd, env=env, capture_output=True, text=True)
        if result.returncode != 0:
            print(result.stdout, result.stderr)
            sys.exit(f"Cleaning {name} failed (exit code {result.returncode}).")
        log(f"cleaned {name}: {result.stdout.strip().splitlines()[-1] if result.stdout.strip() else 'ok'}")


def run_sql_file(con: duckdb.DuckDBPyConnection, path: Path) -> None:
    sql = path.read_text(encoding="utf-8").replace("{{ROOT}}", ROOT.as_posix())
    con.execute(sql)


def run_tests(con: duckdb.DuckDBPyConnection) -> int:
    """Each test in 04_tests.sql is a query that returns the rows that break a rule."""
    text = (ROOT / "sql" / "04_tests.sql").read_text(encoding="utf-8")
    tests = re.findall(r"^--\s*test:\s*(.+?)\n(.*?;)", text, flags=re.S | re.M)
    failures = 0
    for name, query in tests:
        bad = con.execute(f"select count(*) from ({query.rstrip(';')})").fetchone()[0]
        status = "PASS" if bad == 0 else f"FAIL ({bad} rows)"
        failures += bad != 0
        print(f"   {status:<14} {name.strip()}")
    log(f"{len(tests) - failures}/{len(tests)} data tests passed")
    return failures


def export(con: duckdb.DuckDBPyConnection, out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    for t in STAR_TABLES:
        path = (out_dir / f"{t}.csv").as_posix()
        con.execute(f"copy {t} to '{path}' (header, delimiter ',')")
    log(f"exported {len(STAR_TABLES)} tables -> {out_dir}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--generate", action="store_true", help="regenerate raw/ first")
    ap.add_argument("--skip-clean", action="store_true", help="use existing staging/ files")
    ap.add_argument("--db", default=str(ROOT / "warehouse.duckdb"))
    ap.add_argument("--export-dir", action="append", default=None,
                    help="where to write the star tables as CSV (repeatable; default exports/)")
    args = ap.parse_args(argv)
    started = time.time()

    if args.generate:
        subprocess.run([sys.executable, str(ROOT / "scripts" / "generate_raw.py")], check=True)
    if not args.skip_clean:
        clean_sources()

    db = Path(args.db)
    db.unlink(missing_ok=True)                      # full rebuild: the model is small and deterministic
    con = duckdb.connect(str(db))
    for layer in SQL_LAYERS:
        run_sql_file(con, ROOT / "sql" / layer)
        log(f"ran sql/{layer}")
    for t in STAR_TABLES:
        n = con.execute(f"select count(*) from {t}").fetchone()[0]
        print(f"   {t:<20} {n:>8,} rows")

    failures = run_tests(con)
    if failures:
        con.close()
        return 1
    for d in args.export_dir or [str(ROOT / "exports")]:
        export(con, Path(d).resolve())
    con.close()
    log(f"done in {time.time() - started:.1f}s -> {db.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
