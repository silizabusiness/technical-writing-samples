# A Practical Guide to Cleaning Messy CSV Data with Python and pandas

Exported spreadsheets rarely arrive ready for analysis. Column names have stray spaces, dates use several formats, prices include currency symbols, and the same order can show up twice under different IDs. If you load that file straight into a dashboard, the totals are wrong and nobody can tell which rows caused it.

This guide builds a small, reproducible ETL cleaning step in Python. It reads a messy orders CSV, standardizes the fields, separates rows that fail validation, removes duplicate orders, and writes both a clean file and a quality report. The commands below were run against the sample file included with the code.

## What you will build

By the end, one command turns `data/orders_raw.csv` into:

- `orders_clean.csv`: validated rows, normalized values, and a computed `line_total`
- `orders_rejected.csv`: rows that failed a rule, with a `rejection_reason`
- `quality_report.json`: counts you can check before anyone trusts the totals

The pipeline is deliberately plain. Cleaning code should be easy to rerun, easy to diff, and strict about bad data.

## Prerequisites

- Python 3.11 or newer
- pandas 2.2 or newer

```bash
python -m pip install "pandas>=2.2,<4"
```

## The input file

The sample file has 15 rows. It is small on purpose, so you can inspect every decision.

```csv
Order ID,Customer Name,Email,Country,Order Date,Quantity,Unit Price,Status
1001,  ana garcia ,Ana.Garcia@Example.com,spain,2026-01-05,2,19.90,paid
1002,LUIS MARTIN,luis.martin@example.com,ES,05/01/2026,1,"1,250.00",Paid
1003,Marta López,marta.lopez@example.com,Spain,2026/01/06,3,15.00,PAID
1004,John Smith,john.smith@example.com,United Kingdom,2026-01-07,1,42.50,refunded
1005,John Smith,JOHN.SMITH@example.com,UK,07-01-2026,1,42.50,Refunded
1006,Sofia Ruiz,sofia.ruiz@example,Spain,2026-01-08,2,9.99,paid
1007,Pablo Díaz,pablo.diaz@example.com,spain,not a date,1,12.00,paid
1008,Elena Vidal,elena.vidal@example.com,France,2026-01-09,-1,22.00,paid
1009,Marc Petit,marc.petit@example.com,France,2026-01-10,4,€18.75,paid
1010,Nora Costa,nora.costa@example.com,Portugal,2026-01-11,2,11.40,cancelled
1011,  ana garcia ,ana.garcia@example.com,Spain,2026-01-05,2,19.90,paid
1012,Iker Alonso,iker.alonso@example.com,Spain,2026-01-12,5,7.25,paid
1013,Clara Serra,clara.serra@example.com,Portugal,13/01/2026,1,30.00,Paid
1014,Hugo Blanc,hugo.blanc@example.com,France,2026-01-14,2,,paid
1015,Laia Ferrer,laia.ferrer@example.com,Spain,2026-01-15,3,8.10,paid
```

Problems already visible:

- Header names contain spaces and capitals.
- Names have extra spaces and inconsistent case.
- Emails mix upper and lower case, and one address has no domain suffix.
- Countries use `spain`, `ES`, `UK`, and `United Kingdom`.
- Dates use `YYYY-MM-DD`, `DD/MM/YYYY`, `YYYY/MM/DD`, and `DD-MM-YYYY`, plus one invalid value.
- One price uses a thousands separator, and another includes `€`.
- One quantity is negative, and one price is empty.
- Orders `1004` and `1005` are the same purchase under two IDs. Orders `1001` and `1011` are the same purchase too.

## Step 1: Load everything as text

If pandas infers types too early, you can lose the original spelling of a value or parse a date with the wrong day/month order. Read every column as text and convert deliberately.

```python
import pandas as pd

raw = pd.read_csv("data/orders_raw.csv", dtype=str)
print(raw.shape)
print(list(raw.columns))
```

## Step 2: Normalize column names

Downstream code should not depend on `"Order ID"` versus `"order_id"`. Convert headers once:

```python
def normalize_columns(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df.columns = (
        df.columns.str.strip()
        .str.lower()
        .str.replace(r"[^a-z0-9]+", "_", regex=True)
        .str.strip("_")
    )
    return df
```

`Order ID` becomes `order_id`. `Unit Price` becomes `unit_price`.

Then fail fast if a required column is missing. A silent missing column is worse than a crash, because later steps may continue with empty values.

```python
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
```

## Step 3: Standardize text fields

Trim whitespace, collapse repeated spaces, and make comparisons case-insensitive before mapping values.

```python
df["customer_name"] = (
    df["customer_name"].astype(str).str.strip().str.replace(r"\s+", " ", regex=True).str.title()
)
df["email"] = df["email"].astype(str).str.strip().str.lower()
```

Country names need an explicit map. Guessing from partial strings creates new errors. Unknown values become `Unknown` and are rejected later, rather than being left as free text.

```python
COUNTRY_MAP = {
    "spain": "Spain",
    "es": "Spain",
    "uk": "United Kingdom",
    "united kingdom": "United Kingdom",
    "france": "France",
    "portugal": "Portugal",
}

df["country"] = (
    df["country"].astype(str).str.strip().str.lower().map(COUNTRY_MAP).fillna("Unknown")
)
```

Status values get the same treatment, including both spellings of cancelled:

```python
STATUS_MAP = {
    "paid": "paid",
    "refunded": "refunded",
    "cancelled": "cancelled",
    "canceled": "cancelled",
}
df["status"] = df["status"].astype(str).str.strip().str.lower().map(STATUS_MAP)
```

## Step 4: Parse dates with known formats

`pandas.to_datetime` can guess, but guessing is how `05/01/2026` becomes May 1 in one environment and January 5 in another. Try a short list of formats and keep the first successful parse.

```python
DATE_FORMATS = ("%Y-%m-%d", "%d/%m/%Y", "%Y/%m/%d", "%d-%m-%Y")

def parse_date(value):
    if pd.isna(value):
        return pd.NaT
    text = str(value).strip()
    for fmt in DATE_FORMATS:
        parsed = pd.to_datetime(text, format=fmt, errors="coerce")
        if not pd.isna(parsed):
            return parsed
    return pd.NaT
```

The sample uses day-first dates when the year is last. If your source system uses month-first dates, change the format list. Do not leave that decision to automatic inference.

## Step 5: Parse money without dropping valid prices

Prices arrive as `19.90`, `1,250.00`, and `€18.75`. A plain `float()` call fails on the last two. Strip currency symbols, then decide whether a comma is a thousands separator or a decimal separator.

```python
def parse_money(value):
    if pd.isna(value):
        return None
    text = str(value).strip().replace("€", "").replace("$", "").replace(" ", "")
    if not text:
        return None
    if "," in text and "." in text:
        if text.rfind(",") > text.rfind("."):
            text = text.replace(".", "").replace(",", ".")
        else:
            text = text.replace(",", "")
    elif "," in text:
        left, right = text.rsplit(",", 1)
        if right.isdigit() and len(right) <= 2 and left.replace(",", "").isdigit():
            text = left.replace(",", "") + "." + right
        else:
            text = text.replace(",", "")
    try:
        return float(text)
    except ValueError:
        return None
```

This is not a full international money parser. It covers the formats in this export, and it is explicit about the assumption. Keep that assumption next to the function.

## Step 6: Validate and keep rejected rows

Dropping bad rows without a reason makes the pipeline impossible to audit. Record why a row failed, and keep the rejected rows in a separate file.

The rules used here:

- email must look like `name@domain.tld`
- order date must parse
- quantity must be a number greater than zero
- unit price must be present and not negative
- status must be one of the known values
- country must be one of the known values

```python
reasons = pd.Series("", index=df.index, dtype="object")

def flag(mask, reason):
    nonlocal reasons
    reasons = reasons.mask(mask & (reasons == ""), reason)
    reasons = reasons.mask(
        mask & (reasons != "") & ~reasons.str.contains(reason, regex=False),
        reasons + ";" + reason,
    )

flag(~df["email"].str.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", na=False), "invalid_email")
flag(df["order_date"].isna(), "invalid_date")
flag(df["quantity"].isna() | (df["quantity"] <= 0), "invalid_quantity")
flag(df["unit_price"].isna() | (df["unit_price"] < 0), "invalid_price")
flag(df["status"].isna(), "invalid_status")
flag(df["country"].eq("Unknown"), "unknown_country")

rejected = df.loc[reasons != ""].copy()
rejected["rejection_reason"] = reasons[reasons != ""]
accepted = df.loc[reasons == ""].copy()
```

Rejected rows are written out, not deleted. Someone can fix the source data and rerun the pipeline.

## Step 7: Remove duplicates at two levels

First remove repeated `order_id` values. Then catch the harder case: the same purchase exported twice with different IDs.

```python
accepted = accepted.sort_values(["order_id", "order_date"]).drop_duplicates(
    subset=["order_id"], keep="first"
)

business_key = ["email", "order_date", "quantity", "unit_price", "status"]
accepted = accepted.sort_values("order_id").drop_duplicates(
    subset=business_key, keep="first"
)
```

Sorting by `order_id` before dropping business duplicates keeps the earliest ID. That choice stays stable across reruns.

A business key is a product decision. If a customer can legitimately place two identical orders on the same day, this key is too aggressive. Write the rule down and review it with whoever owns the data.

## Step 8: Compute the line total and write outputs

```python
accepted["quantity"] = accepted["quantity"].astype(int)
accepted["unit_price"] = accepted["unit_price"].astype(float).round(2)
accepted["line_total"] = (accepted["quantity"] * accepted["unit_price"]).round(2)
accepted["order_date"] = accepted["order_date"].dt.strftime("%Y-%m-%d")
```

The script writes three files and prints the report:

```bash
python clean_orders.py data/orders_raw.csv output
```

Verified output from that run:

```json
{
  "raw_rows": 15,
  "accepted_rows": 9,
  "rejected_rows": 4,
  "duplicate_order_ids_removed": 0,
  "duplicate_business_rows_removed": 2,
  "rejection_reasons": {
    "invalid_email": 1,
    "invalid_date": 1,
    "invalid_quantity": 1,
    "invalid_price": 1
  },
  "accepted_revenue": 1565.65
}
```

The counts reconcile: 9 accepted + 4 rejected + 2 business duplicates = 15 raw rows.

Cleaned rows:

```csv
order_id,customer_name,email,country,order_date,quantity,unit_price,line_total,status
1001,Ana Garcia,ana.garcia@example.com,Spain,2026-01-05,2,19.90,39.80,paid
1002,Luis Martin,luis.martin@example.com,Spain,2026-01-05,1,1250.00,1250.00,paid
1003,Marta López,marta.lopez@example.com,Spain,2026-01-06,3,15.00,45.00,paid
1004,John Smith,john.smith@example.com,United Kingdom,2026-01-07,1,42.50,42.50,refunded
1009,Marc Petit,marc.petit@example.com,France,2026-01-10,4,18.75,75.00,paid
1010,Nora Costa,nora.costa@example.com,Portugal,2026-01-11,2,11.40,22.80,cancelled
1012,Iker Alonso,iker.alonso@example.com,Spain,2026-01-12,5,7.25,36.25,paid
1013,Clara Serra,clara.serra@example.com,Portugal,2026-01-13,1,30.00,30.00,paid
1015,Laia Ferrer,laia.ferrer@example.com,Spain,2026-01-15,3,8.10,24.30,paid
```

Rejected rows:

```csv
order_id,customer_name,email,country,order_date,quantity,unit_price,status,rejection_reason
1006,Sofia Ruiz,sofia.ruiz@example,Spain,2026-01-08,2,9.99,paid,invalid_email
1007,Pablo Díaz,pablo.diaz@example.com,Spain,,1,12.00,paid,invalid_date
1008,Elena Vidal,elena.vidal@example.com,France,2026-01-09,-1,22.00,paid,invalid_quantity
1014,Hugo Blanc,hugo.blanc@example.com,France,2026-01-14,2,,paid,invalid_price
```

## What this pipeline does not do

- It does not correct invalid emails or dates. It isolates them.
- It does not treat refunded or cancelled orders as revenue adjustments. `accepted_revenue` is the sum of `line_total` for accepted rows, including refunded and cancelled statuses. If finance needs net revenue, filter by status after cleaning.
- It does not infer country from email domains or addresses.

Those limits are useful. A cleaning step that quietly fixes ambiguous values is harder to trust than one that reports them.

## A checklist before you reuse this on another CSV

1. Read source columns as text.
2. Normalize headers before selecting columns.
3. Map categorical values explicitly.
4. Parse dates with named formats.
5. Keep rejected rows and the reason they failed.
6. Define duplicate rules separately from validation rules.
7. Check that accepted rows, rejected rows, and removed duplicates add up to the input row count.
8. Save the quality report with the cleaned file.

## Conclusion

Data cleaning is easier to defend when every transformation is explicit and every rejected row has a reason. The script in this guide is small enough to read in one sitting, and the sample file is small enough to verify by hand. Start from that, then add rules only when a real export proves you need them.
