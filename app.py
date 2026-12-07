import csv
import io
import sqlite3
from datetime import date, timedelta
from flask import Flask, request, redirect, url_for, flash, render_template, Response

app = Flask(__name__)
app.secret_key = "foodbank-dev-secret"  # needed for flash messages

import os

DATABASE = os.environ.get("DATABASE_PATH", "inventory.db")


def get_db():
    conn = sqlite3.connect(DATABASE)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    """Create tables if they don't exist, and seed sample items on first run."""
    conn = get_db()
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS items (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            name          TEXT    NOT NULL,
            category      TEXT    NOT NULL,
            quantity      REAL    NOT NULL DEFAULT 0,
            unit          TEXT    NOT NULL,
            low_stock_threshold REAL NOT NULL DEFAULT 0,
            expiry_date   TEXT,
            date_added    TEXT    NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS stock_transactions (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            item_id     INTEGER NOT NULL REFERENCES items(id) ON DELETE CASCADE,
            type        TEXT    NOT NULL CHECK (type IN ('IN', 'OUT')),
            quantity    REAL    NOT NULL,
            tx_date     TEXT    NOT NULL,
            note        TEXT
        )
        """
    )
    count = conn.execute("SELECT COUNT(*) FROM items").fetchone()[0]
    if count == 0:
        sample_items = [
            ("Rice (5kg bag)", "Grains", 12, "bag", 5, "2027-03-15"),
            ("Cooking Oil", "Condiments", 4, "bottle", 6, "2026-12-30"),
            ("Canned Sardines", "Canned Food", 30, "can", 10, "2027-08-01"),
            ("Instant Noodles", "Dry Food", 45, "pack", 15, "2026-12-10"),
            ("Milk Powder (1kg)", "Beverages", 8, "tin", 4, "2027-01-20"),
            ("Biscuits", "Snacks", 2, "pack", 8, "2026-09-01"),
        ]
        conn.executemany(
            "INSERT INTO items (name, category, quantity, unit, low_stock_threshold, expiry_date, date_added)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            [(n, c, q, u, t, e, date.today().isoformat()) for n, c, q, u, t, e in sample_items],
        )
    conn.commit()
    conn.close()


def validate_stock_form(form):
    """Validate Stock In / Stock Out forms. Returns (errors, item_id, quantity, tx_date, note)."""
    errors = []
    item_id = form.get("item_id", "").strip()
    quantity = form.get("quantity", "").strip()
    tx_date = form.get("tx_date", "").strip()
    note = form.get("note", "").strip() or None

    if not item_id or not item_id.isdigit():
        errors.append("Please select an item.")
    else:
        item_id = int(item_id)
    try:
        quantity = float(quantity)
        if quantity <= 0:
            errors.append("Quantity must be greater than zero.")
    except ValueError:
        errors.append("Quantity must be a number.")
    if not tx_date:
        tx_date = date.today().isoformat()
    else:
        try:
            date.fromisoformat(tx_date)
        except ValueError:
            errors.append("Transaction date must be a valid date.")
    return errors, item_id, quantity, tx_date, note


UNITS = ["bag", "bottle", "box", "can", "carton", "kg", "pack", "tin"]
CATEGORIES = [
    "Beverages", "Canned Food", "Condiments", "Dry Food",
    "Grains", "Snacks", "Fresh Produce", "Other",
]


def validate_item_form(form):
    """Return (clean_data, error) — error is a list of messages, empty if valid."""
    errors = []
    name = form.get("name", "").strip()
    category = form.get("category", "").strip()
    quantity = form.get("quantity", "").strip()
    unit = form.get("unit", "").strip()
    threshold = form.get("low_stock_threshold", "").strip()
    expiry = form.get("expiry_date", "").strip()

    if not name:
        errors.append("Item name is required.")
    if category not in CATEGORIES:
        errors.append("Please choose a valid category.")
    if unit not in UNITS:
        errors.append("Please choose a valid unit.")
    try:
        quantity = float(quantity)
        if quantity < 0:
            errors.append("Quantity cannot be negative.")
    except ValueError:
        errors.append("Quantity must be a number.")
    try:
        threshold = float(threshold)
        if threshold < 0:
            errors.append("Minimum stock threshold cannot be negative.")
    except ValueError:
        errors.append("Minimum stock threshold must be a number.")
    if expiry:
        try:
            date.fromisoformat(expiry)
        except ValueError:
            errors.append("Expiry date must be a valid date (YYYY-MM-DD).")

    clean = {
        "name": name,
        "category": category,
        "quantity": quantity,
        "unit": unit,
        "low_stock_threshold": threshold,
        "expiry_date": expiry or None,
    }
    return clean, errors


EXPIRY_SOON_DAYS = 30


@app.route("/")
def dashboard():
    today = date.today()
    soon_limit = (today + timedelta(days=EXPIRY_SOON_DAYS)).isoformat()
    today_iso = today.isoformat()

    conn = get_db()
    items = conn.execute("SELECT * FROM items").fetchall()
    conn.close()

    low_stock = [i for i in items if i["quantity"] <= i["low_stock_threshold"]]
    expired = [i for i in items if i["expiry_date"] and i["expiry_date"] < today_iso]
    expiring_soon = [i for i in items if i["expiry_date"] and today_iso <= i["expiry_date"] <= soon_limit]

    stats = {
        "total_items": len(items),
        "total_quantity": sum(i["quantity"] for i in items),
        "low_stock_count": len(low_stock),
        "expired_count": len(expired),
        "expiring_soon_count": len(expiring_soon),
    }
    return render_template("dashboard.html", stats=stats,
                           low_stock=low_stock, expired=expired,
                           expiring_soon=expiring_soon, today=today_iso)


@app.route("/inventory")
def inventory():
    search = request.args.get("search", "").strip()
    category = request.args.get("category", "").strip()
    today = date.today().isoformat()

    query = "SELECT * FROM items WHERE 1=1"
    params = []
    if search:
        query += " AND name LIKE ?"
        params.append(f"%{search}%")
    if category:
        query += " AND category = ?"
        params.append(category)
    query += " ORDER BY name"

    conn = get_db()
    items = conn.execute(query, params).fetchall()
    conn.close()
    return render_template(
        "inventory.html", items=items, today=today,
        search=search, selected_category=category,
        categories=CATEGORIES,
    )


@app.route("/items/add", methods=["GET", "POST"])
def add_item():
    if request.method == "POST":
        clean, errors = validate_item_form(request.form)
        if errors:
            for e in errors:
                flash(e, "danger")
        else:
            conn = get_db()
            conn.execute(
                "INSERT INTO items (name, category, quantity, unit, low_stock_threshold, expiry_date, date_added)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                (clean["name"], clean["category"], clean["quantity"], clean["unit"],
                 clean["low_stock_threshold"], clean["expiry_date"], date.today().isoformat()),
            )
            conn.commit()
            conn.close()
            flash(f'Item "{clean["name"]}" added successfully.', "success")
            return redirect(url_for("inventory"))
    return render_template("item_form.html", item=None, units=UNITS,
                           categories=CATEGORIES, title="Add Item")


@app.route("/items/<int:item_id>/edit", methods=["GET", "POST"])
def edit_item(item_id):
    conn = get_db()
    if request.method == "POST":
        clean, errors = validate_item_form(request.form)
        if errors:
            for e in errors:
                flash(e, "danger")
        else:
            conn.execute(
                "UPDATE items SET name=?, category=?, quantity=?, unit=?,"
                " low_stock_threshold=?, expiry_date=? WHERE id=?",
                (clean["name"], clean["category"], clean["quantity"], clean["unit"],
                 clean["low_stock_threshold"], clean["expiry_date"], item_id),
            )
            conn.commit()
            conn.close()
            flash(f'Item "{clean["name"]}" updated successfully.', "success")
            return redirect(url_for("inventory"))
    item = conn.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()
    conn.close()
    if item is None:
        flash("Item not found.", "danger")
        return redirect(url_for("inventory"))
    return render_template("item_form.html", item=item, units=UNITS,
                           categories=CATEGORIES, title="Edit Item")


def stock_movement(item_id, move_type, quantity, tx_date, note):
    """Record a stock transaction and update the item's quantity atomically.

    Returns (True, success_message) or (False, error_message).
    A DB transaction guarantees both the history row and the new stock
    level are saved together, or neither is.
    """
    conn = get_db()
    try:
        item = conn.execute("SELECT name, quantity FROM items WHERE id = ?", (item_id,)).fetchone()
        if item is None:
            return False, "Item not found."
        if move_type == "OUT" and quantity > item["quantity"]:
            return False, (
                f'Not enough stock: "{item["name"]}" has only '
                f'{item["quantity"]} in stock, cannot take out {quantity}.'
            )
        new_qty = item["quantity"] + quantity if move_type == "IN" else item["quantity"] - quantity
        conn.execute(
            "INSERT INTO stock_transactions (item_id, type, quantity, tx_date, note)"
            " VALUES (?, ?, ?, ?, ?)",
            (item_id, move_type, quantity, tx_date, note),
        )
        conn.execute("UPDATE items SET quantity = ? WHERE id = ?", (new_qty, item_id))
        conn.commit()
        return True, (
            f'{move_type}: {quantity} x "{item["name"]}" recorded. '
            f'New stock: {new_qty}.'
        )
    finally:
        conn.close()


@app.route("/stock/in", methods=["GET", "POST"])
def stock_in():
    conn = get_db()
    items = conn.execute("SELECT id, name, quantity, unit FROM items ORDER BY name").fetchall()

    if request.method == "POST":
        errors, item_id, quantity, tx_date, note = validate_stock_form(request.form)
        if errors:
            for e in errors:
                flash(e, "danger")
        else:
            ok, message = stock_movement(item_id, "IN", quantity, tx_date, note)
            if ok:
                flash(message, "success")
                return redirect(url_for("inventory"))
            flash(message, "danger")
    conn.close()
    return render_template("stock_form.html", items=items, title="Stock In (Received)",
                           action_url=url_for("stock_in"))


@app.route("/stock/out", methods=["GET", "POST"])
def stock_out():
    conn = get_db()
    items = conn.execute("SELECT id, name, quantity, unit FROM items ORDER BY name").fetchall()

    if request.method == "POST":
        errors, item_id, quantity, tx_date, note = validate_stock_form(request.form)
        if errors:
            for e in errors:
                flash(e, "danger")
        else:
            ok, message = stock_movement(item_id, "OUT", quantity, tx_date, note)
            if ok:
                flash(message, "success")
                return redirect(url_for("inventory"))
            flash(message, "danger")
    conn.close()
    return render_template("stock_form.html", items=items, title="Stock Out (Distributed)",
                           action_url=url_for("stock_out"))


@app.route("/transactions")
def transactions():
    today = date.today().isoformat()
    conn = get_db()
    rows = conn.execute(
        """
        SELECT t.id, i.name AS item_name, t.type, t.quantity, t.tx_date, t.note
        FROM stock_transactions t
        JOIN items i ON i.id = t.item_id
        ORDER BY t.tx_date DESC, t.id DESC
        """
    ).fetchall()
    conn.close()
    return render_template("transactions.html", rows=rows, today=today)


def csv_response(header, rows, filename):
    """Build a downloadable CSV file (Excel-friendly) from header + data rows."""
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(header)
    writer.writerows(rows)
    return Response(
        "\ufeff" + output.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


@app.route("/reports")
def reports():
    today = date.today()
    soon_limit = (today + timedelta(days=EXPIRY_SOON_DAYS)).isoformat()
    today_iso = today.isoformat()

    conn = get_db()
    all_items = conn.execute("SELECT * FROM items ORDER BY name").fetchall()
    tx_rows = conn.execute(
        """SELECT t.id, i.name AS item_name, t.type, t.quantity, t.tx_date, t.note
           FROM stock_transactions t JOIN items i ON i.id = t.item_id
           ORDER BY t.tx_date DESC, t.id DESC"""
    ).fetchall()
    conn.close()

    low_stock = [i for i in all_items if i["quantity"] <= i["low_stock_threshold"]]
    expired = [i for i in all_items if i["expiry_date"] and i["expiry_date"] < today_iso]
    expiring_soon = [i for i in all_items if i["expiry_date"] and today_iso <= i["expiry_date"] <= soon_limit]
    return render_template("reports.html", all_items=all_items, low_stock=low_stock,
                           expired=expired, expiring_soon=expiring_soon, tx_rows=tx_rows)


@app.route("/reports/csv/<report_type>")
def report_csv(report_type):
    today_iso = date.today().isoformat()
    soon_limit = (date.today() + timedelta(days=EXPIRY_SOON_DAYS)).isoformat()
    conn = get_db()

    if report_type == "inventory":
        rows = conn.execute(
            "SELECT name, category, quantity, unit, low_stock_threshold, expiry_date, date_added"
            " FROM items ORDER BY name"
        ).fetchall()
        header = ["Item Name", "Category", "Current Quantity", "Unit",
                  "Minimum Stock Threshold", "Expiry Date", "Date Added"]
        filename = "inventory_report.csv"
    elif report_type == "low_stock":
        rows = conn.execute(
            "SELECT name, category, quantity, unit, low_stock_threshold FROM items"
            " WHERE quantity <= low_stock_threshold ORDER BY name"
        ).fetchall()
        header = ["Item Name", "Category", "Current Quantity", "Unit", "Minimum Stock Threshold"]
        filename = "low_stock_report.csv"
    elif report_type == "expiry":
        rows = conn.execute(
            "SELECT name, category, expiry_date, quantity FROM items"
            " WHERE expiry_date IS NOT NULL AND expiry_date <= ? ORDER BY expiry_date",
            (soon_limit,),
        ).fetchall()
        header = ["Item Name", "Category", "Expiry Date", "Current Quantity"]
        filename = "expiry_report.csv"
    elif report_type == "transactions":
        rows = conn.execute(
            "SELECT t.id, i.name, t.type, t.quantity, t.tx_date, t.note"
            " FROM stock_transactions t JOIN items i ON i.id = t.item_id"
            " ORDER BY t.tx_date DESC, t.id DESC"
        ).fetchall()
        header = ["Transaction ID", "Item Name", "Type (IN/OUT)", "Quantity", "Date", "Note"]
        filename = "transaction_report.csv"
    else:
        conn.close()
        flash("Unknown report type.", "danger")
        return redirect(url_for("reports"))
    conn.close()
    return csv_response(header, [tuple(r) for r in rows], filename)


@app.route("/items/<int:item_id>/delete", methods=["POST"])
def delete_item(item_id):
    conn = get_db()
    item = conn.execute("SELECT name FROM items WHERE id = ?", (item_id,)).fetchone()
    if item:
        conn.execute("DELETE FROM items WHERE id = ?", (item_id,))
        conn.commit()
        flash(f'Item "{item["name"]}" deleted.', "success")
    else:
        flash("Item not found.", "danger")
    conn.close()
    return redirect(url_for("inventory"))


init_db()

if __name__ == "__main__":
    app.run(debug=True, host="127.0.0.1", port=5000)
