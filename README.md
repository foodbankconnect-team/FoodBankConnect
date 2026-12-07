# FoodBank Connect

Inventory management system for a university residential college FoodBank, built with Flask and SQLite.

## Features

- Dashboard with summary cards and low-stock / expiry alerts (red/yellow badges)
- Inventory management: add, edit, delete, and search items
- Stock In / Stock Out with automatic stock updates and full transaction history
- Validation prevents negative stock and invalid inputs
- Reports page with CSV export (inventory, low-stock, expiry, transactions)

## Tech stack

- Python 3 + Flask
- SQLite (no server needed — the database file is created automatically)
- Bootstrap 5 (via CDN)

## Getting started

```bash
python -m venv venv
venv\Scripts\pip install -r requirements.txt   # Windows
venv\Scripts\python app.py
```

Then open http://127.0.0.1:5000 in your browser.

On first run the app creates `inventory.db` and seeds it with sample food items.
