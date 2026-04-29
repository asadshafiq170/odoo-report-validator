"""
Mock data generators.

Produces two pandas DataFrames per report:
  - the "report" (what Odoo's report screen would have generated)
  - the "odoo" source-of-truth dataset

For a realistic demo, we deliberately introduce a small number of
discrepancies (missing rows, mismatched values) so the validation
engine can find them.
"""
import random
from datetime import date, timedelta

import pandas as pd


def _seeded_random(seed: str) -> random.Random:
    rng = random.Random()
    rng.seed(seed)
    return rng


def generate_sales_summary(seed: str = "sales", introduce_discrepancies: bool = True):
    rng = _seeded_random(seed)
    partners = ["DWP Group", "Acme Foods", "Northwind Ltd", "Globex Corp",
                "Initech", "Soylent Inc", "Hooli", "Pied Piper", "Stark Industries",
                "Wayne Enterprises", "Umbrella Corp", "Vandelay Imports"]

    rows = []
    base_date = date(2026, 1, 1)
    for i in range(1, 121):
        partner = rng.choice(partners)
        d = base_date + timedelta(days=rng.randint(0, 89))
        amount = round(rng.uniform(500, 25000), 2)
        rows.append({
            "name": f"SO/2026/{i:04d}",
            "partner_id": partner,
            "date_order": d.isoformat(),
            "amount_total": amount,
            "state": "sale",
        })

    odoo_df = pd.DataFrame(rows)
    report_df = odoo_df.copy()

    if introduce_discrepancies:
        # 3 mismatched amounts
        for idx in rng.sample(range(len(report_df)), 3):
            report_df.at[idx, "amount_total"] = round(report_df.at[idx, "amount_total"] + rng.uniform(10, 200), 2)
        # 2 missing rows in report (present in Odoo, missing from report)
        drop_idx = rng.sample(range(len(report_df)), 2)
        report_df = report_df.drop(drop_idx).reset_index(drop=True)
        # 1 extra row in report (not in Odoo)
        report_df = pd.concat([report_df, pd.DataFrame([{
            "name": "SO/2026/9999",
            "partner_id": "Phantom Co",
            "date_order": "2026-02-15",
            "amount_total": 4321.00,
            "state": "sale",
        }])], ignore_index=True)

    return report_df, odoo_df


def generate_aged_receivables(seed: str = "aged", introduce_discrepancies: bool = True):
    rng = _seeded_random(seed)
    partners = ["DWP Group", "Acme Foods", "Northwind Ltd", "Globex Corp", "Initech"]
    buckets = ["0-30", "31-60", "61-90", "90+"]

    rows = []
    for partner in partners:
        for bucket in buckets:
            rows.append({
                "partner_id": partner,
                "age_bucket": bucket,
                "amount_due": round(rng.uniform(0, 50000), 2),
            })

    odoo_df = pd.DataFrame(rows)
    report_df = odoo_df.copy()

    if introduce_discrepancies:
        idx = rng.randint(0, len(report_df) - 1)
        report_df.at[idx, "amount_due"] = round(report_df.at[idx, "amount_due"] + 99.99, 2)

    return report_df, odoo_df


def generate_stock_movements(seed: str = "stock", introduce_discrepancies: bool = True):
    rng = _seeded_random(seed)
    products = [f"PROD-{i:03d}" for i in range(1, 31)]
    locations = ["WH/Stock", "WH/Output", "Customers", "Suppliers"]

    rows = []
    base_date = date(2026, 1, 1)
    for i in range(1, 81):
        rows.append({
            "name": f"WH/OUT/{i:05d}",
            "product_id": rng.choice(products),
            "qty": rng.randint(1, 100),
            "src": rng.choice(locations),
            "dest": rng.choice(locations),
            "date": (base_date + timedelta(days=rng.randint(0, 89))).isoformat(),
        })

    odoo_df = pd.DataFrame(rows)
    report_df = odoo_df.copy()

    if introduce_discrepancies:
        for idx in rng.sample(range(len(report_df)), 4):
            report_df.at[idx, "qty"] = report_df.at[idx, "qty"] + rng.randint(1, 5)

    return report_df, odoo_df


def generate_tax_summary(seed: str = "tax", introduce_discrepancies: bool = False):
    """A clean report — fully passes validation, useful for the demo."""
    rng = _seeded_random(seed)
    rows = []
    for tax_rate in [5, 12, 17, 25]:
        rows.append({
            "tax_rate_pct": tax_rate,
            "taxable_amount": round(rng.uniform(10000, 100000), 2),
            "tax_amount": 0.0,  # filled below
        })
    df = pd.DataFrame(rows)
    df["tax_amount"] = (df["taxable_amount"] * df["tax_rate_pct"] / 100).round(2)
    return df.copy(), df.copy()


def generate_partner_balance(seed: str = "partner", introduce_discrepancies: bool = True):
    rng = _seeded_random(seed)
    partners = ["DWP Group", "Acme Foods", "Northwind Ltd", "Globex Corp",
                "Initech", "Soylent Inc", "Hooli", "Pied Piper"]
    rows = [{
        "partner_id": p,
        "debit": round(rng.uniform(0, 100000), 2),
        "credit": round(rng.uniform(0, 100000), 2),
    } for p in partners]
    for r in rows:
        r["balance"] = round(r["debit"] - r["credit"], 2)

    odoo_df = pd.DataFrame(rows)
    report_df = odoo_df.copy()
    if introduce_discrepancies:
        # drop 1 row from report
        report_df = report_df.drop([2]).reset_index(drop=True)
    return report_df, odoo_df


GENERATORS = {
    "sales_summary": generate_sales_summary,
    "aged_receivables": generate_aged_receivables,
    "stock_movements": generate_stock_movements,
    "tax_summary": generate_tax_summary,
    "partner_balance": generate_partner_balance,
}


def generate_for(config_key: str):
    """Returns (report_df, odoo_df) for a given config key."""
    if config_key not in GENERATORS:
        raise ValueError(f"No mock generator for config '{config_key}'")
    return GENERATORS[config_key]()
