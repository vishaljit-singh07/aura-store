```python
"""
AURA Australia — Complete Backend Server (FastAPI + SQLite)
-----------------------------------------------------------
Features included:
1. Automatic SQLite database creation & seeding (products, orders)
2. GET  /api/products          -> List/filter curated AU products
3. GET  /api/products/{id}     -> Single product detail
4. POST /api/ai-stylist        -> Smart budget & vibe matching engine
5. POST /api/photo-match       -> Photo vibe matching endpoint
6. POST /api/orders            -> Create order (AUD, Afterpay/Apple Pay, AU Post tracking)
7. GET  /api/orders            -> Admin view of all orders & profit summary

How to run locally:
  pip install fastapi uvicorn python-multipart pydantic
  uvicorn aura_backend:app --reload --port 8000
"""

from fastapi import FastAPI, HTTPException, UploadFile, File
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from typing import List, Optional
import sqlite3
import json
import re
import uuid
from datetime import datetime

DB_PATH = "aura_australia.db"

app = FastAPI(
    title="AURA Australia API",
    description="Backend API for AURA Australia minimalist storefront & AI Stylist",
    version="1.0.0",
)

# Enable CORS so aura_australia_live.html can call this API from any local port/file
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ---------------------------------------------------------------------------
# Database Setup & Seeding
# ---------------------------------------------------------------------------
def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_db()
    cur = conn.cursor()

    cur.execute("""
        CREATE TABLE IF NOT EXISTS products (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            category TEXT NOT NULL,
            price REAL NOT NULL,
            cost REAL NOT NULL DEFAULT 0,
            type TEXT NOT NULL,
            shipping TEXT NOT NULL,
            rating TEXT NOT NULL,
            image TEXT NOT NULL,
            stock INTEGER NOT NULL DEFAULT 50,
            tags TEXT NOT NULL
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS orders (
            order_id TEXT PRIMARY KEY,
            customer_name TEXT,
            customer_email TEXT,
            shipping_address TEXT,
            payment_method TEXT,
            items_json TEXT NOT NULL,
            total_aud REAL NOT NULL,
            estimated_profit_aud REAL NOT NULL,
            tracking_number TEXT,
            status TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
    """)

    # Seed initial catalog if empty
    count = cur.execute("SELECT COUNT(*) FROM products").fetchone()[0]
    if count == 0:
        seed_products = [
            (
                1,
                "500gsm Heavyweight Boxy Hoodie",
                "Apparel",
                89.0,
                44.0,
                "Direct AU Drop",
                "5–7 days AU Post",
                "4.9 (42)",
                "https://images.unsplash.com/photo-1556821840-3a63f95609a7?auto=format&fit=crop&w=800&q=80",
                120,
                json.dumps(["winter", "melbourne", "quiet luxury", "hoodie", "apparel", "outfit", "fit"]),
            ),
            (
                2,
                "Pro Wireless Monitor Light Bar",
                "Desk",
                119.0,
                67.0,
                "Direct AU Drop",
                "5–8 days AU Post",
                "4.8 (67)",
                "https://images.unsplash.com/photo-1527443224154-c4a3942d3acf?auto=format&fit=crop&w=800&q=80",
                85,
                json.dumps(["desk", "wfh", "minimalist", "light", "setup", "office"]),
            ),
            (
                3,
                "Wool Blend Architectural Overcoat",
                "Apparel",
                189.0,
                160.0,
                "Partner • Zara AU",
                "3–5 days Express",
                "4.7 (19)",
                "https://images.unsplash.com/photo-1539533018447-63fcce2678e3?auto=format&fit=crop&w=800&q=80",
                40,
                json.dumps(["winter", "melbourne", "quiet luxury", "coat", "outfit", "fit"]),
            ),
            (
                4,
                "Walnut Matte Desk Shelf Riser",
                "Desk",
                165.0,
                105.0,
                "Direct AU Drop",
                "6–10 days AU Post",
                "5.0 (28)",
                "https://images.unsplash.com/photo-1499951360447-b19be8fe80f5?auto=format&fit=crop&w=800&q=80",
                60,
                json.dumps(["desk", "wfh", "minimalist", "setup", "wood", "apartment"]),
            ),
            (
                5,
                "Sculptural Ceramic Table Lamp",
                "Home",
                94.0,
                52.0,
                "Direct AU Drop",
                "5–9 days AU Post",
                "4.8 (31)",
                "https://images.unsplash.com/photo-1507473885765-e6ed057f782c?auto=format&fit=crop&w=800&q=80",
                75,
                json.dumps(["apartment", "sydney", "home", "minimalist", "lamp", "upgrade"]),
            ),
            (
                6,
                "Sony WH-1000XM5 Matte Black",
                "Desk",
                499.0,
                465.0,
                "Partner • Amazon AU",
                "1–3 days Prime AU",
                "4.9 (1.2k)",
                "https://images.unsplash.com/photo-1505740420928-5e560c06d30e?auto=format&fit=crop&w=800&q=80",
                25,
                json.dumps(["desk", "wfh", "headphones", "tech", "sony"]),
            ),
        ]
        cur.executemany(
            """
            INSERT INTO products (id, name, category, price, cost, type, shipping, rating, image, stock, tags)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            seed_products,
        )

    conn.commit()
    conn.close()


init_db()


def row_to_product(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "name": row["name"],
        "category": row["category"],
        "price": row["price"],
        "type": row["type"],
        "shipping": row["shipping"],
        "rating": row["rating"],
        "image": row["image"],
        "stock": row["stock"],
        "tags": json.loads(row["tags"]),
        "afterpay_installment": round(row["price"] / 4, 2),
    }


# ---------------------------------------------------------------------------
# Request / Response Models
# ---------------------------------------------------------------------------
class StylistRequest(BaseModel):
    prompt: str = Field(..., min_length=2, max_length=300)


class OrderItem(BaseModel):
    product_id: int
    qty: int = Field(..., ge=1, le=20)


class OrderRequest(BaseModel):
    customer_name: Optional[str] = "AU Guest"
    customer_email: Optional[str] = "guest@example.com"
    shipping_address: Optional[str] = "Sydney, NSW 2000, Australia"
    payment_method: Optional[str] = "Afterpay"
    items: List[OrderItem]


# ---------------------------------------------------------------------------
# API Routes
# ---------------------------------------------------------------------------
@app.get("/")
def health_check():
    return {"status": "ok", "service": "AURA Australia Backend", "currency": "AUD"}


@app.get("/api/products")
def list_products(category: Optional[str] = None):
    conn = get_db()
    if category and category.lower() != "all":
        rows = conn.execute(
            "SELECT * FROM products WHERE LOWER(category) = LOWER(?)", (category,)
        ).fetchall()
    else:
        rows = conn.execute("SELECT * FROM products").fetchall()
    conn.close()
    return {"products": [row_to_product(r) for r in rows]}


@app.get("/api/products/{product_id}")
def get_product(product_id: int):
    conn = get_db()
    row = conn.execute("SELECT * FROM products WHERE id = ?", (product_id,)).fetchone()
    conn.close()
    if not row:
        raise HTTPException(status_code=404, detail="Product not found")
    return row_to_product(row)


@app.post("/api/ai-stylist")
def ai_stylist(payload: StylistRequest):
    query = payload.prompt.strip()
    lower = query.lower()

    # Extract AU budget if present (e.g. "under A$500", "below 200")
    budget_match = re.search(r"(?:under|below|max|\$)\s*(\d+)", lower)
    max_budget = int(budget_match.group(1)) if budget_match else None

    conn = get_db()
    rows = conn.execute("SELECT * FROM products").fetchall()
    conn.close()

    all_products = [row_to_product(r) for r in rows]

    matched = [
        p
        for p in all_products
        if (any(t in lower for t in p["tags"]) or p["category"].lower() in lower)
        and (p["price"] <= max_budget if max_budget else True)
    ]

    if not matched:
        matched = (
            [p for p in all_products if p["price"] <= max_budget]
            if max_budget
            else all_products[:3]
        )

    total_aud = round(sum(p["price"] for p in matched), 2)

    return {
        "prompt": query,
        "max_budget": max_budget,
        "total_aud": total_aud,
        "afterpay_total_per_payment": round(total_aud / 4, 2),
        "message": f"Curated {len(matched)} minimalist piece(s) for '{query}'.",
        "products": matched,
    }


@app.post("/api/photo-match")
async def photo_match(file: UploadFile = File(...)):
    # Stub ready for OpenAI Vision / CLIP embeddings integration
    conn = get_db()
    rows = conn.execute(
        "SELECT * FROM products WHERE category = 'Apparel' LIMIT 2"
    ).fetchall()
    conn.close()
    return {
        "filename": file.filename,
        "vibe_detected": "Quiet Luxury / Minimalist",
        "products": [row_to_product(r) for r in rows],
    }


@app.post("/api/orders")
def create_order(order: OrderRequest):
    if not order.items:
        raise HTTPException(status_code=400, detail="Order must contain at least one item.")

    conn = get_db()
    cur = conn.cursor()

    total_aud = 0.0
    total_profit = 0.0
    resolved_items = []

    for item in order.items:
        row = cur.execute("SELECT * FROM products WHERE id = ?", (item.product_id,)).fetchone()
        if not row:
            conn.close()
            raise HTTPException(status_code=404, detail=f"Product ID {item.product_id} not found")
        if row["stock"] < item.qty:
            conn.close()
            raise HTTPException(status_code=400, detail=f"Insufficient stock for {row['name']}")

        line_total = row["price"] * item.qty
        line_profit = (row["price"] - row["cost"]) * item.qty
        total_aud += line_total
        total_profit += line_profit

        resolved_items.append(
            {
                "product_id": row["id"],
                "name": row["name"],
                "qty": item.qty,
                "unit_price": row["price"],
                "line_total": round(line_total, 2),
            }
        )

        # Decrement stock
        cur.execute(
            "UPDATE products SET stock = stock - ? WHERE id = ?",
            (item.qty, item.product_id),
        )

    order_id = f"AURA-{uuid.uuid4().hex[:8].upper()}"
    tracking_number = f"AP{uuid.uuid4().hex[:10].upper()}"
    created_at = datetime.utcnow().isoformat() + "Z"

    cur.execute(
        """
        INSERT INTO orders (
            order_id, customer_name, customer_email, shipping_address,
            payment_method, items_json, total_aud, estimated_profit_aud,
            tracking_number, status, created_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            order_id,
            order.customer_name,
            order.customer_email,
            order.shipping_address,
            order.payment_method,
            json.dumps(resolved_items),
            round(total_aud, 2),
            round(total_profit, 2),
            tracking_number,
            "PAID_TEST",
            created_at,
        ),
    )

    conn.commit()
    conn.close()

    return {
        "order_id": order_id,
        "status": "PAID_TEST",
        "currency": "AUD",
        "total_aud": round(total_aud, 2),
        "estimated_profit_aud": round(total_profit, 2),
        "tracking_number": tracking_number,
        "carrier": "Australia Post (5–10 Business Days)",
        "items": resolved_items,
        "created_at": created_at,
    }


@app.get("/api/orders")
def list_orders():
    conn = get_db()
    rows = conn.execute("SELECT * FROM orders ORDER BY created_at DESC").fetchall()
    conn.close()

    orders = []
    total_revenue = 0.0
    total_profit = 0.0

    for r in rows:
        total_revenue += r["total_aud"]
        total_profit += r["estimated_profit_aud"]
        orders.append(
            {
                "order_id": r["order_id"],
                "customer_name": r["customer_name"],
                "payment_method": r["payment_method"],
                "total_aud": r["total_aud"],
                "estimated_profit_aud": r["estimated_profit_aud"],
                "tracking_number": r["tracking_number"],
                "status": r["status"],
                "items": json.loads(r["items_json"]),
                "created_at": r["created_at"],
            }
        )

    return {
        "order_count": len(orders),
        "total_revenue_aud": round(total_revenue, 2),
        "total_profit_aud": round(total_profit, 2),
        "orders": orders,
    }

```
