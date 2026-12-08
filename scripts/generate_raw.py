"""Generate the raw source extracts for a fictional UK homeware retailer, "Harbour & Home".

The files imitate what an operational system would export: inconsistent formats ("£24.99",
"15 Jan 2025 14:03"), blank customer IDs for guest checkouts, and a handful of genuinely bad
rows (zero quantities, unreadable prices, future dates, unknown payment types, duplicates).
The data_pipeline project cleans these before they are modelled.

Business patterns are deliberately built in so the dashboard has real stories to find:
  * Online grows fast in 2026 while stores are flat.
  * From March 2026 Electronics is discounted much harder (a price-match campaign):
    volume rises, margin falls.
  * Two Garden products from one supplier have a defect problem in spring/summer 2026,
    so their return rate jumps.
  * Arden Interiors (a Home Decor and Bed & Bath supplier) raises its costs by 6% from
    1 January 2026. The till records the cost of each item when it is sold, so the
    warehouse can use the cost at the time of sale; the product file only holds today's cost.

Everything is seeded, so every run produces identical files.

Usage:  python scripts/generate_raw.py            (writes to raw/)
"""
from __future__ import annotations

import csv
import random
from datetime import date, datetime, timedelta
from itertools import accumulate
from pathlib import Path

SEED = 20260101
START, END = date(2025, 1, 1), date(2026, 11, 30)   # data ends at the last full month
ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "raw"

rng = random.Random(SEED)

# --- Reference data ---------------------------------------------------------------------

STORES = [
    # code, name, city, region, country, format, opened, sq ft, weight of in-store traffic
    ("S01", "London Oxford Street", "London", "London", "England", "High Street", "2012-03-01", 12000, 0.24),
    ("S02", "Manchester Arndale", "Manchester", "North West", "England", "Shopping Centre", "2014-09-15", 9500, 0.17),
    ("S03", "Leeds Trinity", "Leeds", "Yorkshire", "England", "Shopping Centre", "2016-05-20", 8000, 0.13),
    ("S04", "Bristol Cabot Circus", "Bristol", "South West", "England", "Shopping Centre", "2015-11-02", 8500, 0.14),
    ("S05", "Glasgow Buchanan", "Glasgow", "Scotland", "Scotland", "High Street", "2018-04-12", 7000, 0.12),
    ("S06", "Birmingham Bullring", "Birmingham", "West Midlands", "England", "Shopping Centre", "2017-08-30", 9000, 0.12),
    ("S07", "Cardiff Retail Park", "Cardiff", "Wales", "Wales", "Retail Park", "2019-06-01", 15000, 0.08),
    ("WEB", "Online Store", "", "Online", "United Kingdom", "Online", "2013-01-01", "", 0.0),
]
PHYSICAL = [s for s in STORES if s[0] != "WEB"]

# category -> list of (subcategory, product name, brand, supplier, list price, cost ratio)
CATALOGUE = {
    "Kitchen": [
        ("Cookware", "Cast Iron Casserole 24cm", "Harbour", "Northfield Housewares", 59.00, 0.48),
        ("Cookware", "Non-Stick Frying Pan 28cm", "Harbour", "Northfield Housewares", 24.99, 0.45),
        ("Cookware", "Stainless Saucepan Set", "Harbour", "Northfield Housewares", 79.00, 0.50),
        ("Tableware", "Stoneware Dinner Set 12pc", "Coastline", "Pembroke Ceramics", 49.00, 0.42),
        ("Tableware", "Glass Tumblers Set of 6", "Coastline", "Pembroke Ceramics", 14.99, 0.40),
        ("Tableware", "Oak Serving Board", "Coastline", "Pembroke Ceramics", 22.00, 0.44),
        ("Utensils", "Silicone Utensil Set", "Harbour", "Northfield Housewares", 12.99, 0.38),
        ("Utensils", "Chef's Knife 20cm", "Harbour", "Northfield Housewares", 34.00, 0.46),
        ("Storage", "Glass Storage Jars Set of 3", "Harbour", "Northfield Housewares", 18.50, 0.40),
        ("Storage", "Bamboo Bread Bin", "Harbour", "Northfield Housewares", 27.00, 0.43),
    ],
    "Home Decor": [
        ("Lighting", "Ceramic Table Lamp", "Lumen & Co", "Brightside Lighting", 45.00, 0.44),
        ("Lighting", "Rattan Pendant Shade", "Lumen & Co", "Brightside Lighting", 39.00, 0.42),
        ("Lighting", "LED Floor Lamp", "Lumen & Co", "Brightside Lighting", 89.00, 0.50),
        ("Mirrors", "Round Brass Mirror 60cm", "Coastline", "Arden Interiors", 65.00, 0.45),
        ("Mirrors", "Full Length Mirror", "Coastline", "Arden Interiors", 95.00, 0.48),
        ("Accessories", "Linen Cushion Cover", "Coastline", "Arden Interiors", 16.00, 0.35),
        ("Accessories", "Scented Candle Large", "Coastline", "Arden Interiors", 19.50, 0.32),
        ("Accessories", "Ceramic Vase", "Coastline", "Arden Interiors", 24.00, 0.38),
        ("Accessories", "Wool Throw", "Coastline", "Arden Interiors", 55.00, 0.46),
        ("Wall Art", "Framed Coastal Print", "Coastline", "Arden Interiors", 35.00, 0.36),
    ],
    "Garden": [
        ("Furniture", "Folding Garden Chair", "GreenLeaf", "GreenLeaf Outdoor", 45.00, 0.52),
        ("Furniture", "Rattan Bistro Set", "GreenLeaf", "GreenLeaf Outdoor", 189.00, 0.55),
        ("Furniture", "Acacia Garden Bench", "Harbour", "Oakridge Garden Supply", 149.00, 0.50),
        ("Planters", "Terracotta Planter Large", "Harbour", "Oakridge Garden Supply", 29.00, 0.40),
        ("Planters", "Hanging Basket", "Harbour", "Oakridge Garden Supply", 15.00, 0.38),
        ("Lighting", "Solar Festoon Lights", "GreenLeaf", "GreenLeaf Outdoor", 32.00, 0.45),
        ("Lighting", "Solar Path Lights 6pk", "GreenLeaf", "GreenLeaf Outdoor", 24.00, 0.44),
        ("Tools", "Pruning Shears", "Harbour", "Oakridge Garden Supply", 18.00, 0.42),
        ("Tools", "Garden Hose 30m", "Harbour", "Oakridge Garden Supply", 35.00, 0.47),
        ("BBQ", "Charcoal Kettle BBQ", "Harbour", "Oakridge Garden Supply", 99.00, 0.55),
    ],
    "Electronics": [
        ("Audio", "Bluetooth Speaker", "Sonance", "Volt Distribution", 59.00, 0.62),
        ("Audio", "Wireless Headphones", "Sonance", "Volt Distribution", 89.00, 0.64),
        ("Audio", "Smart Radio", "Sonance", "Volt Distribution", 69.00, 0.62),
        ("Small Appliances", "Electric Kettle", "Brew & Co", "Volt Distribution", 39.00, 0.58),
        ("Small Appliances", "4-Slice Toaster", "Brew & Co", "Volt Distribution", 45.00, 0.58),
        ("Small Appliances", "Bean-to-Cup Coffee Machine", "Brew & Co", "Volt Distribution", 249.00, 0.66),
        ("Small Appliances", "Air Fryer 5L", "Brew & Co", "Volt Distribution", 99.00, 0.63),
        ("Smart Home", "Smart Plug 2pk", "Sonance", "Volt Distribution", 24.99, 0.55),
        ("Smart Home", "Video Doorbell", "Sonance", "Volt Distribution", 119.00, 0.65),
        ("Smart Home", "Smart LED Bulbs 4pk", "Sonance", "Volt Distribution", 34.99, 0.56),
    ],
    "Bed & Bath": [
        ("Bedding", "Cotton Duvet Cover Double", "Harbour", "Weavers Textiles", 45.00, 0.40),
        ("Bedding", "Feather Pillow Pair", "Harbour", "Weavers Textiles", 29.00, 0.38),
        ("Bedding", "Linen Sheet Set King", "Harbour", "Weavers Textiles", 85.00, 0.45),
        ("Bedding", "Mattress Topper Double", "Harbour", "Weavers Textiles", 69.00, 0.47),
        ("Towels", "Egyptian Cotton Towel Bale", "Harbour", "Weavers Textiles", 49.00, 0.40),
        ("Towels", "Bath Mat", "Harbour", "Weavers Textiles", 14.00, 0.35),
        ("Bathroom", "Bamboo Bath Caddy", "Coastline", "Arden Interiors", 22.00, 0.40),
        ("Bathroom", "Ceramic Soap Dispenser", "Coastline", "Arden Interiors", 12.00, 0.34),
        ("Bathroom", "Shower Curtain", "Coastline", "Arden Interiors", 18.00, 0.36),
        ("Bathroom", "Heated Towel Rail", "Harbour", "Weavers Textiles", 129.00, 0.55),
    ],
}
DEFECTIVE = {"Folding Garden Chair", "Rattan Bistro Set"}   # the 2026 supplier quality issue
COST_RISE_SUPPLIER, COST_RISE_FROM, COST_RISE = "Arden Interiors", date(2026, 1, 1), 1.06

REGIONS = [("London", 0.22), ("North West", 0.14), ("Yorkshire", 0.11), ("South West", 0.12),
           ("Scotland", 0.10), ("West Midlands", 0.11), ("Wales", 0.07), ("South East", 0.13)]
CITY_BY_REGION = {"London": "London", "North West": "Manchester", "Yorkshire": "Leeds",
                  "South West": "Bristol", "Scotland": "Glasgow", "West Midlands": "Birmingham",
                  "Wales": "Cardiff", "South East": "Brighton"}
STORE_BY_REGION = {s[3]: s for s in PHYSICAL}
AGE_BANDS = [("18-24", 0.10), ("25-34", 0.24), ("35-44", 0.24), ("45-54", 0.19), ("55-64", 0.14), ("65+", 0.09)]

MONTH_SEASON = {1: 0.85, 2: 0.80, 3: 0.92, 4: 1.00, 5: 1.05, 6: 1.05,
                7: 1.00, 8: 0.98, 9: 0.94, 10: 1.00, 11: 1.35, 12: 1.55}
CATEGORY_WEIGHT = {"Kitchen": 0.24, "Home Decor": 0.22, "Garden": 0.14, "Electronics": 0.18, "Bed & Bath": 0.22}
RETURN_REASONS_GENERAL = [("Changed mind", 0.38), ("Wrong size or colour", 0.20), ("Not as described", 0.16),
                          ("Damaged or defective", 0.16), ("Arrived late", 0.10)]


def pick(weighted):
    """Pick from [(value, weight), ...]."""
    values, weights = zip(*weighted)
    return rng.choices(values, weights=weights, k=1)[0]


def money(x: float) -> str:
    return f"{x:.2f}"


# --- Builders ---------------------------------------------------------------------------

def build_products():
    rows, products = [], []
    sku = 100100
    for category, items in CATALOGUE.items():
        for sub, name, brand, supplier, price, cost_ratio in items:
            sku += rng.randint(7, 40)
            sku_text = f"{sku:06d}"
            cost = round(price * cost_ratio, 2)                       # cost in 2025
            new_cost = round(cost * COST_RISE, 2) if supplier == COST_RISE_SUPPLIER else cost
            products.append({"sku": sku_text, "name": name, "category": category, "price": price,
                             "cost": cost, "new_cost": new_cost, "supplier": supplier})
            # Raw export quirks: £ prices, occasional lower-case category, padded text.
            rows.append({
                "SKU": sku_text,
                "Product Name": f" {name} " if rng.random() < 0.1 else name,
                "Category": category.lower() if rng.random() < 0.15 else category,
                "Subcategory": sub,
                "Brand": brand,
                "Supplier": supplier,
                "Unit Cost": f"£{new_cost:,.2f}",                  # today's cost only
                "List Price": f"£{price:,.2f}",
                "Launched": "2022-01-01" if rng.random() < 0.7 else f"{rng.randint(1, 28)} Jun 2023",
            })
    rows.append(dict(rows[3]))                                         # exact duplicate row
    rows.append({**rows[5], "SKU": "N/A", "Product Name": "Sample Item"})  # missing key
    return rows, products


def build_customers(n=6000):
    rows, history, customers = [], [], []
    for i in range(1, n + 1):
        cid = f"C{i:05d}"
        region = pick(REGIONS)
        signup = date(2022, 1, 1) + timedelta(days=rng.randint(0, (END - date(2022, 1, 1)).days))
        tier, tier_changes = "Bronze", [(signup, "Bronze")]
        # Some customers move up a tier during the period (feeds the SCD Type 2 dimension).
        d = max(signup, START) + timedelta(days=rng.randint(60, 400))
        while d <= END and tier != "Gold" and rng.random() < 0.35:
            tier = "Silver" if tier == "Bronze" else "Gold"
            tier_changes.append((d, tier))
            d += timedelta(days=rng.randint(120, 360))
        customers.append({"id": cid, "region": region, "signup": signup, "activity": rng.paretovariate(1.6)})
        rows.append({
            "customer_id": cid,
            "signup_date": signup.isoformat() if rng.random() < 0.85 else signup.strftime("%d %b %Y"),
            "home_city": CITY_BY_REGION[region],
            "region": region,
            "age_band": pick(AGE_BANDS),
            "loyalty_tier": tier,                       # current tier; history file holds changes
            "email_opt_in": rng.choice(["Yes", "No", "Y", "N", "yes"]),
        })
        for eff, t in tier_changes:
            history.append({"customer_id": cid, "loyalty_tier": t, "effective_from": eff.isoformat()})
    rows.append({**rows[10], "email_opt_in": "sometimes"})    # bad boolean (same ID: also dup key)
    rows.append({**rows[20], "customer_id": "", "region": "Atlantis"})
    return rows, history, customers


def build_sales(products, customers):
    by_cat = {}
    for p in products:
        by_cat.setdefault(p["category"], []).append(p)
    lines, returns = [], []
    order_no, return_no = 100000, 50000
    day = START
    while day <= END:
        year26 = day.year == 2026
        weekend = day.weekday() >= 5
        base = 40 * MONTH_SEASON[day.month] * (1.18 if weekend else 1.0)
        n_orders = max(1, int(rng.gauss(base * (1.05 if year26 else 1.0), base * 0.12)))
        eligible = [c for c in customers if c["signup"] <= day]
        cum = list(accumulate(c["activity"] for c in eligible))
        black_friday = day.month == 11 and day.day >= 21
        price_match = year26 and day >= date(2026, 3, 1)

        for _ in range(n_orders):
            order_no += 1
            # Channel mix shifts online in 2026.
            channel = pick([("In-store", 0.60), ("Online", 0.30), ("Click & Collect", 0.10)] if year26
                           else [("In-store", 0.69), ("Online", 0.21), ("Click & Collect", 0.10)])
            if channel == "Online":
                store = "WEB"
            else:
                store = pick([(s[0], s[8]) for s in PHYSICAL])
            if channel == "In-store":
                payment = pick([("Card", 0.52), ("Contactless", 0.38), ("Cash", 0.08), ("Gift Card", 0.02)])
            else:
                payment = pick([("Card", 0.74), ("PayPal", 0.23), ("Gift Card", 0.03)])
            known = rng.random() < (0.62 if channel == "In-store" else 0.92)
            cust = rng.choices(eligible, cum_weights=cum, k=1)[0]["id"] if known and eligible else ""

            hour = rng.choices(range(8, 22), weights=[1, 3, 5, 6, 7, 7, 6, 6, 6, 5, 4, 3, 2, 1], k=1)[0]
            ts = datetime(day.year, day.month, day.day, hour, rng.randint(0, 59))
            n_lines = rng.choices([1, 2, 3, 4], weights=[0.55, 0.28, 0.12, 0.05], k=1)[0]

            for line_no in range(1, n_lines + 1):
                cw = dict(CATEGORY_WEIGHT)
                if day.month in (4, 5, 6, 7, 8):
                    cw["Garden"] *= 2.2
                if day.month in (11, 12):
                    cw["Electronics"] *= 1.5
                if price_match:
                    cw["Electronics"] *= 1.35        # discounts pull volume
                category = pick(list(cw.items()))
                prod = rng.choice(by_cat[category])
                price = prod["price"] * (1.03 if year26 else 1.0)   # 3% list price rise in 2026
                unit_cost = prod["new_cost"] if day >= COST_RISE_FROM else prod["cost"]
                qty = rng.choices([1, 2, 3], weights=[0.8, 0.15, 0.05], k=1)[0]

                if black_friday:
                    disc = rng.choice([0.0, 0.20, 0.25])
                elif category == "Electronics" and price_match:
                    disc = rng.choice([0.0, 0.15, 0.20, 0.25, 0.30]) if rng.random() < 0.8 else 0.0
                elif rng.random() < 0.22:
                    disc = rng.choice([0.10, 0.15, 0.20])
                else:
                    disc = 0.0
                promo = ("BLACKFRIDAY" if black_friday else "PRICEMATCH" if category == "Electronics"
                         and price_match else "SEASONAL") if disc else ""

                order_id = f"ORD-{order_no}"
                line = {
                    "order_line_id": f"{order_id}-{line_no}",
                    "order_id": order_id,
                    "line_no": str(line_no),
                    "ordered_at": ts.strftime("%Y-%m-%d %H:%M") if rng.random() < 0.97 else ts.strftime("%d %b %Y %H:%M"),
                    "customer_id": cust,
                    "store_code": store,
                    "channel": channel,
                    "sku": prod["sku"],
                    "qty": str(qty),
                    "unit_price": money(price) if rng.random() < 0.9 else f"£{price:,.2f}",
                    "unit_cost": money(unit_cost),                  # cost of goods at time of sale
                    "discount_pct": f"{disc:.2f}",
                    "payment_method": payment,
                    "promo_code": promo,
                }
                lines.append(line)

                # Returns
                p_ret = 0.035 + (0.04 if channel == "Online" else 0.0)
                defect_window = year26 and prod["name"] in DEFECTIVE and 4 <= day.month <= 9
                if defect_window:
                    p_ret = 0.30
                if rng.random() < p_ret:
                    ret_day = day + timedelta(days=rng.randint(2, 28))
                    if ret_day <= END:
                        return_no += 1
                        q_ret = qty if qty == 1 or rng.random() < 0.6 else rng.randint(1, qty - 1)
                        # refund = the line's net value, pro rata (same rounding as the warehouse)
                        line_price = float(line["unit_price"].lstrip("£").replace(",", ""))
                        line_net = round(qty * line_price, 2) - round(qty * line_price * disc, 2)
                        reason = ("Damaged or defective" if defect_window and rng.random() < 0.8
                                  else pick(RETURN_REASONS_GENERAL))
                        returns.append({
                            "return_id": f"RET-{return_no}",
                            "order_line_id": line["order_line_id"],
                            "returned_on": ret_day.isoformat(),
                            "qty_returned": str(q_ret),
                            "refund_amount": money(line_net * q_ret / qty),
                            "reason": reason,
                        })
        day += timedelta(days=1)

    # Planted bad rows, which the cleaning pipeline must reject.
    bad = [
        {"qty": "0"}, {"qty": "two"}, {"unit_price": "N/A"}, {"ordered_at": "2027-02-30 10:00"},
        {"ordered_at": "2027-01-15 10:00"}, {"payment_method": "Bitcoin"}, {"discount_pct": "1.40"},
        {"channel": "Telephone"}, {"sku": "ABC123"}, {"qty": "-1"},
    ]
    for i, patch in enumerate(bad):
        src = lines[(i + 1) * 997]
        lines.append({**src, **patch, "order_line_id": f"ORD-9{i:05d}-1", "order_id": f"ORD-9{i:05d}"})
    lines.extend(dict(lines[i]) for i in (50, 5000, 25000))             # exact duplicates
    # A referentially-orphaned row: valid format, but the SKU doesn't exist in the catalogue.
    lines.append({**lines[123], "order_line_id": "ORD-999999-1", "order_id": "ORD-999999", "sku": "999999"})
    returns.append({**returns[7], "return_id": "RET-99999", "qty_returned": "0"})
    returns.append({**returns[8], "return_id": "RET-99998", "reason": ""})
    return lines, returns


def write(name, rows, delimiter=","):
    RAW.mkdir(exist_ok=True)
    path = RAW / name
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()), delimiter=delimiter)
        w.writeheader()
        w.writerows(rows)
    print(f"{path.relative_to(ROOT)}: {len(rows):,} rows")


def main():
    store_rows = [{"store_code": s[0], "store_name": s[1], "city": s[2], "region": s[3], "country": s[4],
                   "format": s[5], "opened_on": s[6], "floor_area_sqft": s[7]} for s in STORES]
    product_rows, products = build_products()
    customer_rows, tier_history, customers = build_customers()
    lines, returns = build_sales(products, customers)
    write("stores.csv", store_rows)
    write("products.csv", product_rows)
    write("customers.csv", customer_rows)
    write("customer_tier_history.csv", tier_history)
    write("order_lines.csv", lines)
    write("returns.csv", returns)


if __name__ == "__main__":
    main()
