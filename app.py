"""
app.py
------
The Flask application for Karibu Skin, a skincare store that ships
worldwide from Nairobi.

Route map
---------
Frontend (static HTML/CSS/JS, served straight from the /frontend folder):
    GET  /                      -> frontend/index.html
    GET  /<page>.html           -> any other frontend page
    GET  /css/<file>, /js/<file> -> frontend assets

JSON API (everything the frontend's JavaScript talks to):
    GET    /api/products              list products (supports ?category= & ?search=)
    GET    /api/products/<id>         a single product
    POST   /api/products              create a product   (admin)
    PATCH  /api/products/<id>         update a product    (admin)
    DELETE /api/products/<id>         delete a product     (admin)

    GET    /api/countries             list every country we ship to

    GET    /api/cart                  view the current session's cart
    POST   /api/cart                  add {product_id, quantity} to the cart
    PATCH  /api/cart/<product_id>     change quantity of one line item
    DELETE /api/cart/<product_id>     remove one line item
    DELETE /api/cart                  empty the cart

    POST   /api/checkout              turn the cart into an Order
    GET    /api/orders/<id>           look up a past order (order confirmation)

Why a session-based cart?
    This is a teaching/demo project with no login system, so the cart
    is stored in the Flask session (a signed cookie) rather than a
    database table keyed to a user account. It's the simplest thing
    that lets each visitor keep their own cart. A production version
    would attach carts to a logged-in user id instead.
"""

from flask import Flask, request, jsonify, session, send_from_directory
from flask_cors import CORS
import os

import database as db

FRONTEND_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "frontend")

app = Flask(__name__, static_folder=None)
app.secret_key = "dev-secret-change-this-in-production"  # needed for session cookies
CORS(app, supports_credentials=True)  # allows the frontend to call the API if hosted separately

db.init_db()


# ---------------------------------------------------------------------------
# Serving the frontend
# ---------------------------------------------------------------------------

@app.route("/")
def serve_home():
    return send_from_directory(FRONTEND_DIR, "index.html")


@app.route("/<path:filename>")
def serve_frontend_file(filename):
    # Serves index.html, products.html, cart.html, css/style.css, js/*.js, etc.
    return send_from_directory(FRONTEND_DIR, filename)


# ---------------------------------------------------------------------------
# Products API
# ---------------------------------------------------------------------------

@app.route("/api/products", methods=["GET"])
def list_products():
    category = request.args.get("category")
    search = request.args.get("search")

    conn = db.get_connection()
    cur = conn.cursor()

    query = "SELECT * FROM products WHERE 1=1"
    params = []
    if category:
        query += " AND category = ?"
        params.append(category)
    if search:
        query += " AND name LIKE ?"
        params.append(f"%{search}%")

    cur.execute(query, params)
    products = [db.row_to_product(r) for r in cur.fetchall()]
    conn.close()
    return jsonify(products)


@app.route("/api/products/<int:product_id>", methods=["GET"])
def get_product(product_id):
    conn = db.get_connection()
    row = conn.execute("SELECT * FROM products WHERE id = ?", (product_id,)).fetchone()
    conn.close()
    if row is None:
        return jsonify({"error": "Product not found"}), 404
    return jsonify(db.row_to_product(row))


@app.route("/api/products", methods=["POST"])
def create_product():
    data = request.get_json(force=True)
    required = ["name", "category", "price_usd"]
    missing = [f for f in required if f not in data]
    if missing:
        return jsonify({"error": f"Missing fields: {', '.join(missing)}"}), 400

    import json
    conn = db.get_connection()
    cur = conn.execute(
        """INSERT INTO products
           (name, category, skin_type, description, ingredients, price_usd, stock, accent_color)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            data["name"],
            data["category"],
            data.get("skin_type", ""),
            data.get("description", ""),
            json.dumps(data.get("ingredients", [])),
            data["price_usd"],
            data.get("stock", 0),
            data.get("accent_color", "#7C9070"),
        ),
    )
    conn.commit()
    new_id = cur.lastrowid
    row = conn.execute("SELECT * FROM products WHERE id = ?", (new_id,)).fetchone()
    conn.close()
    return jsonify(db.row_to_product(row)), 201


@app.route("/api/products/<int:product_id>", methods=["PATCH"])
def update_product(product_id):
    data = request.get_json(force=True)
    conn = db.get_connection()
    row = conn.execute("SELECT * FROM products WHERE id = ?", (product_id,)).fetchone()
    if row is None:
        conn.close()
        return jsonify({"error": "Product not found"}), 404

    import json
    current = db.row_to_product(row)
    updated = {**current, **data}  # any field in the request body overrides the stored value

    conn.execute(
        """UPDATE products SET
               name = ?, category = ?, skin_type = ?, description = ?,
               ingredients = ?, price_usd = ?, stock = ?, accent_color = ?
           WHERE id = ?""",
        (
            updated["name"],
            updated["category"],
            updated["skin_type"],
            updated["description"],
            json.dumps(updated["ingredients"]),
            updated["price_usd"],
            updated["stock"],
            updated["accent_color"],
            product_id,
        ),
    )
    conn.commit()
    row = conn.execute("SELECT * FROM products WHERE id = ?", (product_id,)).fetchone()
    conn.close()
    return jsonify(db.row_to_product(row))


@app.route("/api/products/<int:product_id>", methods=["DELETE"])
def delete_product(product_id):
    conn = db.get_connection()
    row = conn.execute("SELECT id FROM products WHERE id = ?", (product_id,)).fetchone()
    if row is None:
        conn.close()
        return jsonify({"error": "Product not found"}), 404
    conn.execute("DELETE FROM products WHERE id = ?", (product_id,))
    conn.commit()
    conn.close()
    return jsonify({"message": "Product deleted"}), 200


# ---------------------------------------------------------------------------
# Countries API (powers the worldwide shipping selector at checkout)
# ---------------------------------------------------------------------------

@app.route("/api/countries", methods=["GET"])
def list_countries():
    conn = db.get_connection()
    rows = conn.execute("SELECT * FROM countries ORDER BY name").fetchall()
    conn.close()
    return jsonify([db.row_to_country(r) for r in rows])


# ---------------------------------------------------------------------------
# Cart API (stored in the Flask session, per visitor)
# ---------------------------------------------------------------------------

def _get_cart():
    """session["cart"] is a dict of {product_id_str: quantity}."""
    return session.setdefault("cart", {})


@app.route("/api/cart", methods=["GET"])
def view_cart():
    cart = _get_cart()
    conn = db.get_connection()
    items = []
    subtotal = 0.0
    for product_id_str, quantity in cart.items():
        row = conn.execute("SELECT * FROM products WHERE id = ?", (int(product_id_str),)).fetchone()
        if row is None:
            continue
        product = db.row_to_product(row)
        line_total = round(product["price_usd"] * quantity, 2)
        subtotal += line_total
        items.append({**product, "quantity": quantity, "line_total_usd": line_total})
    conn.close()
    return jsonify({"items": items, "subtotal_usd": round(subtotal, 2)})


@app.route("/api/cart", methods=["POST"])
def add_to_cart():
    data = request.get_json(force=True)
    product_id = str(data.get("product_id"))
    quantity = int(data.get("quantity", 1))

    conn = db.get_connection()
    row = conn.execute("SELECT id FROM products WHERE id = ?", (product_id,)).fetchone()
    conn.close()
    if row is None:
        return jsonify({"error": "Product not found"}), 404

    cart = _get_cart()
    cart[product_id] = cart.get(product_id, 0) + quantity
    session.modified = True
    return jsonify({"message": "Added to cart", "cart": cart}), 201


@app.route("/api/cart/<int:product_id>", methods=["PATCH"])
def update_cart_item(product_id):
    data = request.get_json(force=True)
    quantity = int(data.get("quantity", 1))
    cart = _get_cart()
    key = str(product_id)
    if key not in cart:
        return jsonify({"error": "Item not in cart"}), 404
    if quantity <= 0:
        del cart[key]
    else:
        cart[key] = quantity
    session.modified = True
    return jsonify({"cart": cart})


@app.route("/api/cart/<int:product_id>", methods=["DELETE"])
def remove_cart_item(product_id):
    cart = _get_cart()
    cart.pop(str(product_id), None)
    session.modified = True
    return jsonify({"cart": cart})


@app.route("/api/cart", methods=["DELETE"])
def clear_cart():
    session["cart"] = {}
    session.modified = True
    return jsonify({"cart": {}})


# ---------------------------------------------------------------------------
# Checkout API
# ---------------------------------------------------------------------------

@app.route("/api/checkout", methods=["POST"])
def checkout():
    data = request.get_json(force=True)
    required = ["customer_name", "customer_email", "address_line", "city", "country_code"]
    missing = [f for f in required if f not in data or not data[f]]
    if missing:
        return jsonify({"error": f"Missing fields: {', '.join(missing)}"}), 400

    cart = _get_cart()
    if not cart:
        return jsonify({"error": "Cart is empty"}), 400

    conn = db.get_connection()

    country_row = conn.execute(
        "SELECT * FROM countries WHERE code = ?", (data["country_code"],)
    ).fetchone()
    if country_row is None:
        conn.close()
        return jsonify({"error": "We don't currently ship to that country"}), 400

    # Build the order line items and work out the subtotal from the DB
    # (never trust prices sent by the client).
    line_items = []
    subtotal = 0.0
    for product_id_str, quantity in cart.items():
        row = conn.execute("SELECT * FROM products WHERE id = ?", (int(product_id_str),)).fetchone()
        if row is None:
            continue
        product = db.row_to_product(row)
        line_total = product["price_usd"] * quantity
        subtotal += line_total
        line_items.append({"product": product, "quantity": quantity})

    shipping_fee = country_row["shipping_fee_usd"]
    total = round(subtotal + shipping_fee, 2)

    cur = conn.execute(
        """INSERT INTO orders
           (customer_name, customer_email, address_line, city, country_code,
            subtotal_usd, shipping_fee_usd, total_usd)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            data["customer_name"],
            data["customer_email"],
            data["address_line"],
            data["city"],
            data["country_code"],
            round(subtotal, 2),
            shipping_fee,
            total,
        ),
    )
    order_id = cur.lastrowid

    for item in line_items:
        conn.execute(
            """INSERT INTO order_items
               (order_id, product_id, product_name, unit_price_usd, quantity)
               VALUES (?, ?, ?, ?, ?)""",
            (order_id, item["product"]["id"], item["product"]["name"],
             item["product"]["price_usd"], item["quantity"]),
        )
        # Reduce stock now that the order is placed
        conn.execute(
            "UPDATE products SET stock = MAX(stock - ?, 0) WHERE id = ?",
            (item["quantity"], item["product"]["id"]),
        )

    conn.commit()
    conn.close()

    session["cart"] = {}
    session.modified = True

    return jsonify({
        "order_id": order_id,
        "subtotal_usd": round(subtotal, 2),
        "shipping_fee_usd": shipping_fee,
        "total_usd": total,
        "eta_days": country_row["eta_days"],
        "message": "Order placed! We ship from Nairobi within 24 hours.",
    }), 201


@app.route("/api/orders/<int:order_id>", methods=["GET"])
def get_order(order_id):
    conn = db.get_connection()
    order_row = conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
    if order_row is None:
        conn.close()
        return jsonify({"error": "Order not found"}), 404

    item_rows = conn.execute(
        "SELECT * FROM order_items WHERE order_id = ?", (order_id,)
    ).fetchall()
    conn.close()

    order = dict(order_row)
    order["items"] = [dict(r) for r in item_rows]
    return jsonify(order)


if __name__ == "__main__":
    # debug=True gives auto-reload + tracebacks in the browser while developing.
    app.run(debug=True, port=5000)
