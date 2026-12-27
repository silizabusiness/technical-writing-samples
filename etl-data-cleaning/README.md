# ETL data cleaning sample

Reproducible Python pipeline that cleans a messy orders CSV.

## Run

    python -m pip install -r requirements.txt
    python clean_orders.py data/orders_raw.csv output

Outputs:

- output/orders_clean.csv
- output/orders_rejected.csv
- output/quality_report.json
