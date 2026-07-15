"""
database.py
------------
Everything to do with data storage lives here, separate from the Flask
routes in app.py. This mirrors the pattern used across the Moringa
Flask labs: routes stay thin, data logic stays in its own module.

We use SQLite (via Python's built-in `sqlite3` module) as the database
engine because it needs no separate server -- the whole database is a
single file, `karibu.db`, that lives next to this script. The two JSON
files in data/ are only used ONCE, to seed that database the first
time the app runs. After that, SQLite is the source of truth.
"""

import sqlite3
import json
import os

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "karibu.db")
PRODUCTS_SEED = os.path.join(BASE_DIR, "data", "products_seed.json")
COUNTRIES_SEED = os.path.join(BASE_DIR, "data", "countries_seed.json")


def get_connection():
    """
    Open a new connection to the SQLite file.

    row_factory = sqlite3.Row lets us access columns by name
    (row["name"]) instead of only by index (row[1]), which keeps the
    route code in app.py readable.
    """
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    """
    Create every table if it doesn't exist yet, then seed the
    products/countries tables from the JSON files if they are empty.
    Safe to call every time the app starts -- it never wipes existing
    data.
    """
    conn = get_connection()
    cur = conn.cursor()

    cur.executescript(
        """
        CREATE TABLE IF NOT EXISTS products (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            name          TEXT NOT NULL,
            category      TEXT NOT NULL,
            skin_type     TEXT,
            description   TEXT,
            ingredients   TEXT,      -- stored as a JSON-encoded list
            price_usd     REAL NOT NULL,
            stock         INTEGER NOT NULL DEFAULT 0,
            accent_color  TEXT DEFAULT '#7C9070'
        );

        CREATE TABLE IF NOT EXISTS countries (
            code             TEXT PRIMARY KEY,
            name             TEXT NOT NULL,
            zone             TEXT NOT NULL,
            shipping_fee_usd REAL NOT NULL,
            eta_days         TEXT
        );

        CREATE TABLE IF NOT EXISTS orders (
            id                INTEGER PRIMARY KEY AUTOINCREMENT,
            customer_name     TEXT NOT NULL,
            customer_email    TEXT NOT NULL,
            address_line      TEXT NOT NULL,
            city              TEXT NOT NULL,
            country_code      TEXT NOT NULL REFERENCES countries(code),
            subtotal_usd      REAL NOT NULL,
            shipping_fee_usd  REAL NOT NULL,
            total_usd         REAL NOT NULL,
            status            TEXT NOT NULL DEFAULT 'placed',
            created_at        TEXT NOT NULL DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS order_items (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            order_id     INTEGER NOT NULL REFERENCES orders(id),
            product_id   INTEGER NOT NULL REFERENCES products(id),
            product_name TEXT NOT NULL,
            unit_price_usd REAL NOT NULL,
            quantity     INTEGER NOT NULL
        );
        """
    )
    conn.commit()

    # Seed products only if the table is currently empty.
    cur.execute("SELECT COUNT(*) AS n FROM products")
    if cur.fetchone()["n"] == 0:
        with open(PRODUCTS_SEED) as f:
            products = json.load(f)
        for p in products:
            cur.execute(
                """INSERT INTO products
                   (name, category, skin_type, description, ingredients,
                    price_usd, stock, accent_color)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    p["name"],
                    p["category"],
                    p["skin_type"],
                    p["description"],
                    json.dumps(p["ingredients"]),
                    p["price_usd"],
                    p["stock"],
                    p["accent_color"],
                ),
            )

    # Seed countries only if the table is currently empty.
    cur.execute("SELECT COUNT(*) AS n FROM countries")
    if cur.fetchone()["n"] == 0:
        with open(COUNTRIES_SEED) as f:
            countries = json.load(f)
        for c in countries:
            cur.execute(
                """INSERT INTO countries
                   (code, name, zone, shipping_fee_usd, eta_days)
                   VALUES (?, ?, ?, ?, ?)""",
                (c["code"], c["name"], c["zone"], c["shipping_fee_usd"], c["eta_days"]),
            )

    conn.commit()
    conn.close()


def row_to_product(row):
    """Convert a sqlite3.Row for `products` into a plain JSON-ready dict."""
    return {
        "id": row["id"],
        "name": row["name"],
        "category": row["category"],
        "skin_type": row["skin_type"],
        "description": row["description"],
        "ingredients": json.loads(row["ingredients"]),
        "price_usd": row["price_usd"],
        "stock": row["stock"],
        "accent_color": row["accent_color"],
    }


def row_to_country(row):
    """Convert a sqlite3.Row for `countries` into a plain JSON-ready dict."""
    return {
        "code": row["code"],
        "name": row["name"],
        "zone": row["zone"],
        "shipping_fee_usd": row["shipping_fee_usd"],
        "eta_days": row["eta_days"],
    }
