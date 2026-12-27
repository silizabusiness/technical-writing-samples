"""Clean a messy orders CSV and write a cleaned file plus a quality report.

Usage:
    python clean_orders.py data/orders_raw.csv output
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

COUNTRY_MAP = {
    "spain": "Spain",
    "es": "Spain",
    "uk": "United Kingdom",
    "united kingdom": "United Kingdom",
    "france": "France",
    "portugal": "Portugal",
}

STATUS_MAP = {
    "paid": "paid",
    "refunded": "refunded",
    "cancelled": "cancelled",
    "canceled": "cancelled",
}

DATE_FORMATS = ("%Y-%m-%d", "%d/%m/%Y", "%Y/%m/%d", "%d-%m-%Y")


def normalize_columns(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df.columns = (
        df.columns.str.strip()
        .str.lower()
        .str.replace(r"[^a-z0-9]+", "_", regex=True)
        .str.strip("_")
    )
    return df


def parse_date(value: object) -> pd.Timestamp | pd.NaT:
    if pd.isna(value):
        return pd.NaT
    text = str(value).strip()
    for fmt in DATE_FORMATS:
        parsed = pd.to_datetime(text, format=fmt, errors="coerce")
        if not pd.isna(parsed):
            return parsed
    return pd.NaT


def parse_money(value: object) -> float | None:
    if pd.isna(value):
        return None
    text = str(value).strip().replace("€", "").replace("$", "").replace(" ", "")
    if not text:
        return None
    # European thousands separator: 1,250.00 keeps the dot as decimal.
    # If both separators exist, the last one is the decimal separator.
    if "," in text and "." in text:
        if text.rfind(",") > text.rfind("."):
            text = text.replace(".", "").replace(",", ".")
        else:
            text = text.replace(",", "")
    elif "," in text:
        # A single comma is treated as a decimal separator only when it has 1-2 digits after it.
        left, right = text.rsplit(",", 1)
        if right.isdigit() and len(right) <= 2 and left.replace(",", "").isdigit():
            text = left.replace(",", "") + "." + right
        else:
            text = text.replace(",", "")
    try:
        return float(text)
    except ValueError:
        return None


def clean_orders(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    df = normalize_columns(df)
    required = [
        "order_id",
        "customer_name",
        "email",
        "country",
        "order_date",
        "quantity",
        "unit_price",
        "status",
    ]
    missing = [c for c in required if c not in df.columns]
    if missing:
        raise ValueError(f"Missing required columns: {missing}")

    raw_rows = len(df)
    df["order_id"] = df["order_id"].astype(str).str.strip()
    df["customer_name"] = (
        df["customer_name"].astype(str).str.strip().str.replace(r"\s+", " ", regex=True).str.title()
    )
    df["email"] = df["email"].astype(str).str.strip().str.lower()
    df["country"] = (
        df["country"].astype(str).str.strip().str.lower().map(COUNTRY_MAP).fillna("Unknown")
    )
    df["status"] = df["status"].astype(str).str.strip().str.lower().map(STATUS_MAP)
    df["order_date"] = df["order_date"].map(parse_date)
    df["quantity"] = pd.to_numeric(df["quantity"], errors="coerce")
    df["unit_price"] = df["unit_price"].map(parse_money)

    reasons = pd.Series("", index=df.index, dtype="object")

    def flag(mask: pd.Series, reason: str) -> None:
        nonlocal reasons
        reasons = reasons.mask(mask & (reasons == ""), reason)
        reasons = reasons.mask(mask & (reasons != "") & ~reasons.str.contains(reason, regex=False), reasons + ";" + reason)

    flag(~df["email"].str.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", na=False), "invalid_email")
    flag(df["order_date"].isna(), "invalid_date")
    flag(df["quantity"].isna() | (df["quantity"] <= 0), "invalid_quantity")
    flag(df["unit_price"].isna() | (df["unit_price"] < 0), "invalid_price")
    flag(df["status"].isna(), "invalid_status")
    flag(df["country"].eq("Unknown"), "unknown_country")

    rejected = df.loc[reasons != ""].copy()
    rejected["rejection_reason"] = reasons[reasons != ""]
    accepted = df.loc[reasons == ""].copy()

    before_dedup = len(accepted)
    accepted = accepted.sort_values(["order_id", "order_date"]).drop_duplicates(
        subset=["order_id"], keep="first"
    )
    duplicate_order_ids_removed = before_dedup - len(accepted)

    # Same purchase exported twice under different order IDs.
    business_key = ["email", "order_date", "quantity", "unit_price", "status"]
    before_business = len(accepted)
    accepted = accepted.sort_values("order_id").drop_duplicates(subset=business_key, keep="first")
    duplicate_business_rows_removed = before_business - len(accepted)

    accepted["quantity"] = accepted["quantity"].astype(int)
    accepted["unit_price"] = accepted["unit_price"].astype(float).round(2)
    accepted["line_total"] = (accepted["quantity"] * accepted["unit_price"]).round(2)
    accepted["order_date"] = accepted["order_date"].dt.strftime("%Y-%m-%d")
    accepted = accepted[
        [
            "order_id",
            "customer_name",
            "email",
            "country",
            "order_date",
            "quantity",
            "unit_price",
            "line_total",
            "status",
        ]
    ].sort_values("order_id")

    report = {
        "raw_rows": raw_rows,
        "accepted_rows": int(len(accepted)),
        "rejected_rows": int(len(rejected)),
        "duplicate_order_ids_removed": int(duplicate_order_ids_removed),
        "duplicate_business_rows_removed": int(duplicate_business_rows_removed),
        "rejection_reasons": rejected["rejection_reason"].value_counts().to_dict()
        if len(rejected)
        else {},
        "accepted_revenue": round(float(accepted["line_total"].sum()), 2) if len(accepted) else 0.0,
    }
    return accepted, rejected, report


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print("Usage: python clean_orders.py <input.csv> <output_dir>", file=sys.stderr)
        return 2
    source = Path(argv[1])
    out_dir = Path(argv[2])
    out_dir.mkdir(parents=True, exist_ok=True)

    raw = pd.read_csv(source, dtype=str)
    accepted, rejected, report = clean_orders(raw)

    accepted.to_csv(out_dir / "orders_clean.csv", index=False, float_format="%.2f")
    rejected.to_csv(out_dir / "orders_rejected.csv", index=False)
    (out_dir / "quality_report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
