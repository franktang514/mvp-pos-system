"""SQLite 持久化：每日營業數據（SoR 業務函式）。

連線層見 `app.db.connection`（WAL / busy_timeout / health）。
新程式可 `from app import database as db`（相容）或 `from app.db import ...`。
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime, timedelta
from typing import Any

from app.db.connection import DB_PATH, check_db_health, get_conn, set_db_path

__all__ = [
    "DB_PATH",
    "get_conn",
    "check_db_health",
    "set_db_path",
]


def init_db() -> None:
    with get_conn() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS daily_records (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                record_date TEXT NOT NULL UNIQUE,
                cups INTEGER NOT NULL,
                avg_price REAL NOT NULL,
                revenue REAL NOT NULL,
                cogs REAL DEFAULT 0,
                fixed_cost REAL DEFAULT 0,
                notes TEXT DEFAULT '',
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS products (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                price REAL NOT NULL,
                cost REAL NOT NULL DEFAULT 6.0,
                category TEXT DEFAULT '咖啡',
                is_active INTEGER NOT NULL DEFAULT 1,
                sort_order INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS daily_product_sales (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                record_date TEXT NOT NULL,
                product_id INTEGER NOT NULL,
                quantity INTEGER NOT NULL DEFAULT 0,
                unit_price REAL NOT NULL,
                unit_cost REAL NOT NULL,
                FOREIGN KEY (product_id) REFERENCES products(id) ON DELETE CASCADE,
                UNIQUE(record_date, product_id)
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS receipts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                receipt_no TEXT NOT NULL UNIQUE,
                receipt_date TEXT NOT NULL,
                created_at TEXT NOT NULL,
                payment_method TEXT NOT NULL DEFAULT '現金',
                status TEXT NOT NULL DEFAULT 'paid',
                subtotal REAL NOT NULL DEFAULT 0,
                discount REAL NOT NULL DEFAULT 0,
                total REAL NOT NULL DEFAULT 0,
                cups INTEGER NOT NULL DEFAULT 0,
                cogs_total REAL NOT NULL DEFAULT 0,
                customer_name TEXT DEFAULT '',
                notes TEXT DEFAULT ''
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS receipt_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                receipt_id INTEGER NOT NULL,
                product_id INTEGER,
                product_name TEXT NOT NULL,
                quantity INTEGER NOT NULL,
                unit_price REAL NOT NULL,
                unit_cost REAL NOT NULL DEFAULT 0,
                line_total REAL NOT NULL,
                FOREIGN KEY (receipt_id) REFERENCES receipts(id) ON DELETE CASCADE
            )
            """
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_receipts_date ON receipts(receipt_date)"
        )
        # ----- 食材 / 庫存 / AI Agent -----
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS ingredients (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                unit TEXT NOT NULL DEFAULT 'unit',
                shelf_life_days INTEGER NOT NULL DEFAULT 7,
                reorder_point REAL NOT NULL DEFAULT 0,
                reorder_qty REAL NOT NULL DEFAULT 0,
                unit_cost REAL NOT NULL DEFAULT 0,
                category TEXT DEFAULT '原料',
                storage TEXT DEFAULT '常溫',
                is_active INTEGER NOT NULL DEFAULT 1
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS inventory_batches (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ingredient_id INTEGER NOT NULL,
                quantity REAL NOT NULL,
                expiry_date TEXT,
                received_at TEXT NOT NULL,
                supplier TEXT DEFAULT '',
                notes TEXT DEFAULT '',
                FOREIGN KEY (ingredient_id) REFERENCES ingredients(id) ON DELETE CASCADE
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS product_recipes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                product_id INTEGER NOT NULL,
                ingredient_id INTEGER NOT NULL,
                amount_per_unit REAL NOT NULL,
                UNIQUE(product_id, ingredient_id),
                FOREIGN KEY (product_id) REFERENCES products(id) ON DELETE CASCADE,
                FOREIGN KEY (ingredient_id) REFERENCES ingredients(id) ON DELETE CASCADE
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS store_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                event_date TEXT NOT NULL,
                name TEXT NOT NULL,
                impact TEXT DEFAULT 'medium',
                notes TEXT DEFAULT ''
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS purchase_suggestions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT NOT NULL,
                ingredient_name TEXT NOT NULL,
                unit TEXT,
                suggested_qty REAL,
                priority TEXT,
                reason TEXT,
                preferred_delivery_date TEXT,
                estimated_cost_hkd REAL DEFAULT 0,
                status TEXT DEFAULT 'pending',
                source TEXT DEFAULT 'ai_agent'
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS deliveries (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                delivery_date TEXT NOT NULL,
                ingredient_name TEXT NOT NULL,
                quantity REAL NOT NULL,
                unit TEXT,
                quality_score REAL DEFAULT 5,
                notes TEXT DEFAULT '',
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS agent_runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                kind TEXT NOT NULL,
                created_at TEXT NOT NULL,
                payload_json TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS social_reviews (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                platform TEXT NOT NULL,
                author TEXT NOT NULL,
                rating REAL,
                content TEXT NOT NULL,
                review_date TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                reply_draft TEXT DEFAULT '',
                replied_at TEXT,
                sentiment TEXT DEFAULT '',
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS members (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                phone TEXT DEFAULT '',
                email TEXT DEFAULT '',
                segment TEXT DEFAULT '一般',
                total_spend REAL DEFAULT 0,
                visit_count INTEGER DEFAULT 0,
                avg_ticket REAL DEFAULT 0,
                favorite_product TEXT DEFAULT '',
                last_visit TEXT,
                prefer_channel TEXT DEFAULT 'WhatsApp',
                notes TEXT DEFAULT '',
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS coupons (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                code TEXT NOT NULL UNIQUE,
                member_id INTEGER,
                member_name TEXT,
                segment TEXT,
                title TEXT NOT NULL,
                discount_type TEXT NOT NULL,
                discount_value REAL NOT NULL,
                message_body TEXT DEFAULT '',
                channel TEXT DEFAULT 'WhatsApp',
                status TEXT DEFAULT 'draft',
                valid_until TEXT,
                created_at TEXT NOT NULL,
                sent_at TEXT,
                FOREIGN KEY (member_id) REFERENCES members(id) ON DELETE SET NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS promo_copies (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                occasion TEXT NOT NULL,
                platform TEXT DEFAULT 'Facebook',
                title TEXT,
                body TEXT NOT NULL,
                hashtags TEXT DEFAULT '',
                cta TEXT DEFAULT '',
                created_at TEXT NOT NULL,
                source TEXT DEFAULT 'ai_agent'
            )
            """
        )
        # ----- 顧客端訂單 / 無障礙支援 -----
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS customer_orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                order_no TEXT NOT NULL UNIQUE,
                customer_name TEXT DEFAULT '',
                status TEXT NOT NULL DEFAULT 'pending_payment',
                payment_method TEXT DEFAULT '',
                subtotal REAL NOT NULL DEFAULT 0,
                discount REAL NOT NULL DEFAULT 0,
                total REAL NOT NULL DEFAULT 0,
                cups INTEGER NOT NULL DEFAULT 0,
                notes TEXT DEFAULT '',
                accessibility_needs TEXT DEFAULT '',
                receipt_id INTEGER,
                created_at TEXT NOT NULL,
                paid_at TEXT,
                updated_at TEXT NOT NULL,
                announced INTEGER NOT NULL DEFAULT 0
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS customer_order_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                order_id INTEGER NOT NULL,
                product_id INTEGER,
                product_name TEXT NOT NULL,
                quantity INTEGER NOT NULL,
                unit_price REAL NOT NULL,
                line_total REAL NOT NULL,
                FOREIGN KEY (order_id) REFERENCES customer_orders(id) ON DELETE CASCADE
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS support_sessions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_code TEXT NOT NULL UNIQUE,
                customer_name TEXT DEFAULT '',
                order_id INTEGER,
                status TEXT NOT NULL DEFAULT 'open',
                preferred_mode TEXT DEFAULT 'text',
                subject TEXT DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                closed_at TEXT,
                FOREIGN KEY (order_id) REFERENCES customer_orders(id) ON DELETE SET NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS support_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id INTEGER NOT NULL,
                sender TEXT NOT NULL,
                mode TEXT NOT NULL DEFAULT 'text',
                content TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (session_id) REFERENCES support_sessions(id) ON DELETE CASCADE
            )
            """
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_customer_orders_status ON customer_orders(status)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_support_sessions_status ON support_sessions(status)"
        )
        # 員工杯數進度（紅綠燈排單：逐杯完成）
        _ensure_column(conn, "customer_orders", "cups_done", "INTEGER NOT NULL DEFAULT 0")
        # ----- WhatsApp AI 客訴屏障（防社交衝突）-----
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS whatsapp_complaints (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ticket_no TEXT NOT NULL UNIQUE,
                customer_name TEXT DEFAULT '',
                customer_phone TEXT DEFAULT '',
                order_id INTEGER,
                order_no TEXT DEFAULT '',
                category TEXT DEFAULT 'general',
                severity TEXT DEFAULT 'medium',
                status TEXT NOT NULL DEFAULT 'open',
                message TEXT NOT NULL,
                ai_reply TEXT DEFAULT '',
                ai_handled INTEGER NOT NULL DEFAULT 0,
                needs_manager INTEGER NOT NULL DEFAULT 0,
                manager_note TEXT DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                closed_at TEXT,
                FOREIGN KEY (order_id) REFERENCES customer_orders(id) ON DELETE SET NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS whatsapp_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                complaint_id INTEGER NOT NULL,
                sender TEXT NOT NULL,
                content TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (complaint_id) REFERENCES whatsapp_complaints(id) ON DELETE CASCADE
            )
            """
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_whatsapp_complaints_status ON whatsapp_complaints(status)"
        )
        # ARCH / Middleware / Orchestration tables
        from app.domain_schema import init_domain_tables

        init_domain_tables(conn)
        conn.commit()
        seed_products_if_empty(conn)
        seed_inventory_if_empty(conn)
        seed_crm_if_empty(conn)
        _seed_product_recipes(conn)


def _seed_product_recipes(conn: sqlite3.Connection) -> None:
    """Align products.recipe_id with ARCH PRODUCT_RECIPE_MAP."""
    try:
        from app.domain import recipe_for_product

        rows = conn.execute("SELECT id, name, recipe_id FROM products").fetchall()
        for r in rows:
            if r["recipe_id"]:
                continue
            rid = recipe_for_product(r["name"])
            conn.execute(
                "UPDATE products SET recipe_id=? WHERE id=?", (rid, r["id"])
            )
        conn.commit()
    except Exception:
        pass


def _ensure_column(
    conn: sqlite3.Connection, table: str, column: str, col_def: str
) -> None:
    cols = [
        r[1] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()
    ]
    if column not in cols:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {col_def}")


def seed_products_if_empty(conn: sqlite3.Connection | None = None) -> int:
    """預設產品目錄（Latte、Americano 等）。"""
    own = conn is None
    if own:
        conn = get_conn()
    try:
        count = conn.execute("SELECT COUNT(*) AS c FROM products").fetchone()["c"]
        if count > 0:
            return 0
        now = datetime.now().isoformat(timespec="seconds")
        # 成本價依 Budget plan：食物飲品成本約 30% of 售價
        defaults = [
            # name, price, cost, category, sort_order
            ("Americano", 28, 8.4, "咖啡", 1),
            ("Latte", 35, 10.5, "咖啡", 2),
            ("Cappuccino", 35, 10.5, "咖啡", 3),
            ("Espresso", 22, 6.6, "咖啡", 4),
            ("Flat White", 36, 10.8, "咖啡", 5),
            ("Mocha", 38, 11.4, "咖啡", 6),
            ("Cold Brew", 32, 9.6, "咖啡", 7),
            ("Tea Latte", 30, 9.0, "茶飲", 8),
            ("Matcha Latte", 38, 11.4, "茶飲", 9),
        ]
        for name, price, cost, category, sort_order in defaults:
            conn.execute(
                """
                INSERT INTO products (name, price, cost, category, is_active, sort_order, created_at)
                VALUES (?, ?, ?, ?, 1, ?, ?)
                """,
                (name, price, cost, category, sort_order, now),
            )
        if own:
            conn.commit()
        else:
            conn.commit()
        return len(defaults)
    finally:
        if own:
            conn.close()


# ---------- Products ----------


def list_products(active_only: bool = False) -> list[dict[str, Any]]:
    query = "SELECT * FROM products"
    if active_only:
        query += " WHERE is_active = 1"
    query += " ORDER BY sort_order ASC, name ASC"
    with get_conn() as conn:
        rows = conn.execute(query).fetchall()
    return [dict(r) for r in rows]


def get_product(product_id: int) -> dict[str, Any] | None:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM products WHERE id = ?", (product_id,)
        ).fetchone()
    return dict(row) if row else None


def create_product(payload: dict[str, Any]) -> dict[str, Any]:
    name = str(payload["name"]).strip()
    if not name:
        raise ValueError("產品名稱不可為空")
    price = float(payload["price"])
    # 預設成本：Budget plan 食物飲品成本約售價 30%
    if payload.get("cost") is not None:
        cost = float(payload["cost"])
    else:
        cost = round(float(payload["price"]) * 0.30, 1)
    category = str(payload.get("category") or "咖啡").strip() or "咖啡"
    is_active = 1 if payload.get("is_active", True) else 0
    sort_order = int(payload.get("sort_order") or 0)
    now = datetime.now().isoformat(timespec="seconds")
    with get_conn() as conn:
        try:
            cur = conn.execute(
                """
                INSERT INTO products (name, price, cost, category, is_active, sort_order, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (name, price, cost, category, is_active, sort_order, now),
            )
            conn.commit()
            row = conn.execute(
                "SELECT * FROM products WHERE id = ?", (cur.lastrowid,)
            ).fetchone()
        except sqlite3.IntegrityError as e:
            raise ValueError(f"產品名稱「{name}」已存在") from e
    return dict(row)


def update_product(product_id: int, payload: dict[str, Any]) -> dict[str, Any]:
    existing = get_product(product_id)
    if not existing:
        raise ValueError("找不到產品")
    name = str(payload.get("name", existing["name"])).strip()
    if not name:
        raise ValueError("產品名稱不可為空")
    price = float(payload["price"]) if "price" in payload else float(existing["price"])
    cost = float(payload["cost"]) if "cost" in payload else float(existing["cost"])
    category = str(
        payload.get("category", existing.get("category") or "咖啡")
    ).strip() or "咖啡"
    if "is_active" in payload:
        is_active = 1 if payload["is_active"] else 0
    else:
        is_active = int(existing["is_active"])
    sort_order = (
        int(payload["sort_order"])
        if "sort_order" in payload and payload["sort_order"] is not None
        else int(existing["sort_order"])
    )
    with get_conn() as conn:
        try:
            conn.execute(
                """
                UPDATE products
                SET name=?, price=?, cost=?, category=?, is_active=?, sort_order=?
                WHERE id=?
                """,
                (name, price, cost, category, is_active, sort_order, product_id),
            )
            conn.commit()
            row = conn.execute(
                "SELECT * FROM products WHERE id = ?", (product_id,)
            ).fetchone()
        except sqlite3.IntegrityError as e:
            raise ValueError(f"產品名稱「{name}」已存在") from e
    return dict(row)


def delete_product(product_id: int) -> bool:
    with get_conn() as conn:
        conn.execute(
            "DELETE FROM daily_product_sales WHERE product_id = ?", (product_id,)
        )
        cur = conn.execute("DELETE FROM products WHERE id = ?", (product_id,))
        conn.commit()
        return cur.rowcount > 0


def product_stats() -> dict[str, Any]:
    """產品目錄摘要 + 各產品累計銷量（若有日銷明細）。"""
    with get_conn() as conn:
        products = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM products ORDER BY sort_order, name"
            ).fetchall()
        ]
        sales = conn.execute(
            """
            SELECT
                p.id AS product_id,
                p.name,
                p.price,
                p.cost,
                COALESCE(SUM(s.quantity), 0) AS total_qty,
                COALESCE(SUM(s.quantity * s.unit_price), 0) AS total_revenue,
                COALESCE(SUM(s.quantity * s.unit_cost), 0) AS total_cogs
            FROM products p
            LEFT JOIN daily_product_sales s ON s.product_id = p.id
            GROUP BY p.id
            ORDER BY total_qty DESC, p.sort_order
            """
        ).fetchall()
    catalog = list_products()
    active = [p for p in catalog if p["is_active"]]
    avg_price = (
        sum(p["price"] for p in active) / len(active) if active else 0.0
    )
    avg_cost = sum(p["cost"] for p in active) / len(active) if active else 0.0
    return {
        "count": len(catalog),
        "active_count": len(active),
        "avg_price": round(avg_price, 2),
        "avg_cost": round(avg_cost, 2),
        "catalog_margin_pct": round(
            ((avg_price - avg_cost) / avg_price * 100) if avg_price > 0 else 0, 1
        ),
        "by_product": [dict(r) for r in sales],
        "products": products,
    }


def get_sales_for_date(record_date: str) -> list[dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT s.*, p.name AS product_name
            FROM daily_product_sales s
            JOIN products p ON p.id = s.product_id
            WHERE s.record_date = ?
            ORDER BY p.sort_order, p.name
            """,
            (record_date,),
        ).fetchall()
    return [dict(r) for r in rows]


def save_daily_with_products(payload: dict[str, Any]) -> dict[str, Any]:
    """
    依產品銷量計算當日總杯數 / 營業額 / COGS 並寫入 daily_records。
    payload: record_date, fixed_cost, notes, items: [{product_id, quantity}]
    """
    record_date = payload["record_date"]
    items = payload.get("items") or []
    fixed_cost = float(payload.get("fixed_cost") or 0)
    notes = str(payload.get("notes") or "")

    total_cups = 0
    total_revenue = 0.0
    total_cogs = 0.0
    line_rows: list[tuple] = []

    with get_conn() as conn:
        for item in items:
            pid = int(item["product_id"])
            qty = int(item.get("quantity") or 0)
            if qty < 0:
                raise ValueError("數量不可為負")
            prod = conn.execute(
                "SELECT * FROM products WHERE id = ?", (pid,)
            ).fetchone()
            if not prod:
                raise ValueError(f"找不到產品 id={pid}")
            # 允許當日覆寫單價（可選）
            unit_price = float(
                item["unit_price"]
                if item.get("unit_price") is not None
                else prod["price"]
            )
            unit_cost = float(
                item["unit_cost"]
                if item.get("unit_cost") is not None
                else prod["cost"]
            )
            total_cups += qty
            total_revenue += qty * unit_price
            total_cogs += qty * unit_cost
            if qty > 0:
                line_rows.append((record_date, pid, qty, unit_price, unit_cost))

        avg_price = (total_revenue / total_cups) if total_cups > 0 else 0.0
        now = datetime.now().isoformat(timespec="seconds")

        # 覆蓋當日產品明細
        conn.execute(
            "DELETE FROM daily_product_sales WHERE record_date = ?", (record_date,)
        )
        conn.executemany(
            """
            INSERT INTO daily_product_sales
                (record_date, product_id, quantity, unit_price, unit_cost)
            VALUES (?, ?, ?, ?, ?)
            """,
            line_rows,
        )
        conn.execute(
            """
            INSERT INTO daily_records
                (record_date, cups, avg_price, revenue, cogs, fixed_cost, notes, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(record_date) DO UPDATE SET
                cups=excluded.cups,
                avg_price=excluded.avg_price,
                revenue=excluded.revenue,
                cogs=excluded.cogs,
                fixed_cost=excluded.fixed_cost,
                notes=excluded.notes,
                created_at=excluded.created_at
            """,
            (
                record_date,
                total_cups,
                round(avg_price, 2),
                round(total_revenue, 2),
                round(total_cogs, 2),
                fixed_cost,
                notes,
                now,
            ),
        )
        conn.commit()
        record = conn.execute(
            "SELECT * FROM daily_records WHERE record_date = ?", (record_date,)
        ).fetchone()
        sales = conn.execute(
            """
            SELECT s.*, p.name AS product_name
            FROM daily_product_sales s
            JOIN products p ON p.id = s.product_id
            WHERE s.record_date = ?
            ORDER BY p.sort_order
            """,
            (record_date,),
        ).fetchall()

    return {
        "record": dict(record),
        "sales": [dict(s) for s in sales],
        "totals": {
            "cups": total_cups,
            "revenue": round(total_revenue, 2),
            "cogs": round(total_cogs, 2),
            "avg_price": round(avg_price, 2),
            "gross_profit": round(total_revenue - total_cogs, 2),
        },
    }


def add_or_update_record(payload: dict[str, Any]) -> dict[str, Any]:
    record_date = payload["record_date"]
    cups = int(payload["cups"])
    avg_price = float(payload.get("avg_price") or 0)
    revenue = float(payload.get("revenue") or (cups * avg_price))
    if avg_price <= 0 and cups > 0:
        avg_price = revenue / cups
    cogs = float(payload.get("cogs") or 0)
    fixed_cost = float(payload.get("fixed_cost") or 0)
    notes = str(payload.get("notes") or "")
    now = datetime.now().isoformat(timespec="seconds")

    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO daily_records
                (record_date, cups, avg_price, revenue, cogs, fixed_cost, notes, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(record_date) DO UPDATE SET
                cups=excluded.cups,
                avg_price=excluded.avg_price,
                revenue=excluded.revenue,
                cogs=excluded.cogs,
                fixed_cost=excluded.fixed_cost,
                notes=excluded.notes,
                created_at=excluded.created_at
            """,
            (record_date, cups, avg_price, revenue, cogs, fixed_cost, notes, now),
        )
        conn.commit()
        row = conn.execute(
            "SELECT * FROM daily_records WHERE record_date = ?", (record_date,)
        ).fetchone()
    return dict(row)


def list_records(
    start: str | None = None, end: str | None = None, limit: int = 365
) -> list[dict[str, Any]]:
    query = "SELECT * FROM daily_records WHERE 1=1"
    params: list[Any] = []
    if start:
        query += " AND record_date >= ?"
        params.append(start)
    if end:
        query += " AND record_date <= ?"
        params.append(end)
    query += " ORDER BY record_date DESC LIMIT ?"
    params.append(limit)
    with get_conn() as conn:
        rows = conn.execute(query, params).fetchall()
    return [dict(r) for r in rows]


def delete_record(record_id: int) -> bool:
    with get_conn() as conn:
        cur = conn.execute("DELETE FROM daily_records WHERE id = ?", (record_id,))
        conn.commit()
        return cur.rowcount > 0


def summary_stats() -> dict[str, Any]:
    with get_conn() as conn:
        row = conn.execute(
            """
            SELECT
                COUNT(*) AS days,
                COALESCE(SUM(cups), 0) AS total_cups,
                COALESCE(SUM(revenue), 0) AS total_revenue,
                COALESCE(AVG(cups), 0) AS avg_cups,
                COALESCE(AVG(avg_price), 0) AS avg_price,
                COALESCE(AVG(revenue), 0) AS avg_revenue,
                COALESCE(SUM(revenue - cogs - fixed_cost), 0) AS total_profit
            FROM daily_records
            """
        ).fetchone()
        recent = conn.execute(
            """
            SELECT * FROM daily_records
            ORDER BY record_date DESC LIMIT 30
            """
        ).fetchall()
    return {
        "days": row["days"],
        "total_cups": row["total_cups"],
        "total_revenue": row["total_revenue"],
        "avg_cups": round(row["avg_cups"], 1),
        "avg_price": round(row["avg_price"], 2),
        "avg_revenue": round(row["avg_revenue"], 0),
        "total_profit": row["total_profit"],
        "recent": [dict(r) for r in recent],
    }


def seed_sample_if_empty() -> int:
    """不再自動寫入示範日結。營運數據由 0 開始，由店長自行輸入。

    保留函式以相容 startup 呼叫；永遠回傳 0。
    """
    return 0


# ---------- Receipts (收據系統) ----------


def _next_receipt_no(conn: sqlite3.Connection, receipt_date: str) -> str:
    """產生收據編號：R-YYYYMMDD-001"""
    day_key = receipt_date.replace("-", "")
    prefix = f"R-{day_key}-"
    row = conn.execute(
        """
        SELECT receipt_no FROM receipts
        WHERE receipt_no LIKE ?
        ORDER BY receipt_no DESC LIMIT 1
        """,
        (prefix + "%",),
    ).fetchone()
    if not row:
        return f"{prefix}001"
    last = row["receipt_no"]
    try:
        seq = int(last.split("-")[-1]) + 1
    except ValueError:
        seq = 1
    return f"{prefix}{seq:03d}"


def recompute_daily_from_receipts(
    record_date: str, conn: sqlite3.Connection | None = None
) -> dict[str, Any] | None:
    """
    以當日「已付款」收據重算 daily_records 與 daily_product_sales。
    若當日沒有有效收據，不刪除既有日結（避免蓋掉手動輸入）。
    """
    own = conn is None
    if own:
        conn = get_conn()
    try:
        paid = conn.execute(
            """
            SELECT COUNT(*) AS c,
                   COALESCE(SUM(cups), 0) AS cups,
                   COALESCE(SUM(total), 0) AS revenue,
                   COALESCE(SUM(cogs_total), 0) AS cogs
            FROM receipts
            WHERE receipt_date = ? AND status = 'paid'
            """,
            (record_date,),
        ).fetchone()

        existing = conn.execute(
            "SELECT fixed_cost, notes FROM daily_records WHERE record_date = ?",
            (record_date,),
        ).fetchone()
        fixed_cost = float(existing["fixed_cost"]) if existing else 0.0
        notes = (existing["notes"] or "") if existing else ""
        from_receipts = "收據匯總" in notes

        # 當日已無有效收據：若日結來自收據匯總則歸零；否則不覆蓋手動日結
        if not paid or paid["c"] == 0:
            if from_receipts and existing:
                now = datetime.now().isoformat(timespec="seconds")
                conn.execute(
                    """
                    UPDATE daily_records
                    SET cups=0, avg_price=0, revenue=0, cogs=0, created_at=?
                    WHERE record_date=?
                    """,
                    (now, record_date),
                )
                conn.execute(
                    "DELETE FROM daily_product_sales WHERE record_date = ?",
                    (record_date,),
                )
            return {
                "record_date": record_date,
                "cups": 0,
                "revenue": 0,
                "cogs": 0,
                "receipt_count": 0,
            }

        cups = int(paid["cups"])
        revenue = float(paid["revenue"])
        cogs = float(paid["cogs"])
        avg_price = (revenue / cups) if cups > 0 else 0.0
        now = datetime.now().isoformat(timespec="seconds")

        if "收據匯總" not in notes:
            notes = (notes + " · 收據匯總").strip(" ·") if notes else "收據匯總"

        conn.execute(
            """
            INSERT INTO daily_records
                (record_date, cups, avg_price, revenue, cogs, fixed_cost, notes, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(record_date) DO UPDATE SET
                cups=excluded.cups,
                avg_price=excluded.avg_price,
                revenue=excluded.revenue,
                cogs=excluded.cogs,
                notes=excluded.notes,
                created_at=excluded.created_at
            """,
            (
                record_date,
                cups,
                round(avg_price, 2),
                round(revenue, 2),
                round(cogs, 2),
                fixed_cost,
                notes,
                now,
            ),
        )

        # 產品明細：由收據明細聚合
        conn.execute(
            "DELETE FROM daily_product_sales WHERE record_date = ?", (record_date,)
        )
        lines = conn.execute(
            """
            SELECT
                ri.product_id,
                SUM(ri.quantity) AS quantity,
                AVG(ri.unit_price) AS unit_price,
                AVG(ri.unit_cost) AS unit_cost
            FROM receipt_items ri
            JOIN receipts r ON r.id = ri.receipt_id
            WHERE r.receipt_date = ? AND r.status = 'paid' AND ri.product_id IS NOT NULL
            GROUP BY ri.product_id
            """,
            (record_date,),
        ).fetchall()
        for line in lines:
            if not line["product_id"]:
                continue
            conn.execute(
                """
                INSERT INTO daily_product_sales
                    (record_date, product_id, quantity, unit_price, unit_cost)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    record_date,
                    int(line["product_id"]),
                    int(line["quantity"]),
                    float(line["unit_price"]),
                    float(line["unit_cost"]),
                ),
            )

        if own:
            conn.commit()
        return {
            "record_date": record_date,
            "cups": cups,
            "revenue": round(revenue, 2),
            "cogs": round(cogs, 2),
            "receipt_count": int(paid["c"]),
        }
    finally:
        if own:
            conn.close()


def create_receipt(payload: dict[str, Any]) -> dict[str, Any]:
    """
    開立收據。
    items: [{product_id, quantity, unit_price?}]
    """
    items = payload.get("items") or []
    if not items:
        raise ValueError("收據至少需要一項產品")

    receipt_date = str(payload.get("receipt_date") or date.today().isoformat())
    payment_method = str(payload.get("payment_method") or "現金").strip() or "現金"
    discount = float(payload.get("discount") or 0)
    if discount < 0:
        raise ValueError("折扣不可為負")
    customer_name = str(payload.get("customer_name") or "").strip()
    notes = str(payload.get("notes") or "").strip()
    now = datetime.now().isoformat(timespec="seconds")

    with get_conn() as conn:
        line_rows: list[dict[str, Any]] = []
        subtotal = 0.0
        cogs_total = 0.0
        cups = 0

        for raw in items:
            pid = int(raw["product_id"])
            qty = int(raw.get("quantity") or 0)
            if qty <= 0:
                continue
            prod = conn.execute(
                "SELECT * FROM products WHERE id = ?", (pid,)
            ).fetchone()
            if not prod:
                raise ValueError(f"找不到產品 id={pid}")
            unit_price = float(
                raw["unit_price"]
                if raw.get("unit_price") is not None
                else prod["price"]
            )
            unit_cost = float(prod["cost"])
            line_total = qty * unit_price
            subtotal += line_total
            cogs_total += qty * unit_cost
            cups += qty
            line_rows.append(
                {
                    "product_id": pid,
                    "product_name": prod["name"],
                    "quantity": qty,
                    "unit_price": unit_price,
                    "unit_cost": unit_cost,
                    "line_total": round(line_total, 2),
                }
            )

        if not line_rows:
            raise ValueError("請至少選擇一項數量 > 0 的產品")

        if discount > subtotal:
            raise ValueError("折扣不可大於小計")

        total = round(subtotal - discount, 2)
        receipt_no = _next_receipt_no(conn, receipt_date)

        cur = conn.execute(
            """
            INSERT INTO receipts (
                receipt_no, receipt_date, created_at, payment_method, status,
                subtotal, discount, total, cups, cogs_total, customer_name, notes
            ) VALUES (?, ?, ?, ?, 'paid', ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                receipt_no,
                receipt_date,
                now,
                payment_method,
                round(subtotal, 2),
                discount,
                total,
                cups,
                round(cogs_total, 2),
                customer_name,
                notes,
            ),
        )
        receipt_id = int(cur.lastrowid)

        for line in line_rows:
            conn.execute(
                """
                INSERT INTO receipt_items (
                    receipt_id, product_id, product_name, quantity,
                    unit_price, unit_cost, line_total
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    receipt_id,
                    line["product_id"],
                    line["product_name"],
                    line["quantity"],
                    line["unit_price"],
                    line["unit_cost"],
                    line["line_total"],
                ),
            )

        # 同步當日營業數據
        day_summary = recompute_daily_from_receipts(receipt_date, conn)
        conn.commit()

        return {
            **get_receipt(receipt_id, conn),
            "day_synced": day_summary,
        }


def get_receipt(
    receipt_id: int, conn: sqlite3.Connection | None = None
) -> dict[str, Any]:
    own = conn is None
    if own:
        conn = get_conn()
    try:
        row = conn.execute(
            "SELECT * FROM receipts WHERE id = ?", (receipt_id,)
        ).fetchone()
        if not row:
            raise ValueError("找不到收據")
        items = conn.execute(
            """
            SELECT * FROM receipt_items
            WHERE receipt_id = ?
            ORDER BY id
            """,
            (receipt_id,),
        ).fetchall()
        receipt = dict(row)
        receipt["items"] = [dict(i) for i in items]
        return receipt
    finally:
        if own:
            conn.close()


def get_receipt_by_no(receipt_no: str) -> dict[str, Any] | None:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT id FROM receipts WHERE receipt_no = ?", (receipt_no,)
        ).fetchone()
        if not row:
            return None
        return get_receipt(int(row["id"]), conn)


def list_receipts(
    start: str | None = None,
    end: str | None = None,
    status: str | None = None,
    limit: int = 100,
) -> list[dict[str, Any]]:
    query = "SELECT * FROM receipts WHERE 1=1"
    params: list[Any] = []
    if start:
        query += " AND receipt_date >= ?"
        params.append(start)
    if end:
        query += " AND receipt_date <= ?"
        params.append(end)
    if status:
        query += " AND status = ?"
        params.append(status)
    query += " ORDER BY created_at DESC, id DESC LIMIT ?"
    params.append(limit)
    with get_conn() as conn:
        rows = conn.execute(query, params).fetchall()
    return [dict(r) for r in rows]


def void_receipt(receipt_id: int) -> dict[str, Any]:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM receipts WHERE id = ?", (receipt_id,)
        ).fetchone()
        if not row:
            raise ValueError("找不到收據")
        if row["status"] == "void":
            raise ValueError("此收據已作廢")
        conn.execute(
            "UPDATE receipts SET status = 'void' WHERE id = ?", (receipt_id,)
        )
        day_summary = recompute_daily_from_receipts(row["receipt_date"], conn)
        # 若當日已無有效收據，清掉收據匯總註記的日結需手動處理；
        # 這裡若還有其他收據會重算；若沒有則不改日結
        conn.commit()
        result = get_receipt(receipt_id, conn)
        result["day_synced"] = day_summary
        return result


def receipt_day_summary(receipt_date: str | None = None) -> dict[str, Any]:
    d = receipt_date or date.today().isoformat()
    with get_conn() as conn:
        row = conn.execute(
            """
            SELECT
                COUNT(*) AS total_count,
                COALESCE(SUM(CASE WHEN status='paid' THEN 1 ELSE 0 END), 0) AS paid_count,
                COALESCE(SUM(CASE WHEN status='void' THEN 1 ELSE 0 END), 0) AS void_count,
                COALESCE(SUM(CASE WHEN status='paid' THEN total ELSE 0 END), 0) AS revenue,
                COALESCE(SUM(CASE WHEN status='paid' THEN cups ELSE 0 END), 0) AS cups,
                COALESCE(SUM(CASE WHEN status='paid' THEN cogs_total ELSE 0 END), 0) AS cogs,
                COALESCE(SUM(CASE WHEN status='paid' THEN discount ELSE 0 END), 0) AS discount
            FROM receipts
            WHERE receipt_date = ?
            """,
            (d,),
        ).fetchone()
        by_pay = conn.execute(
            """
            SELECT payment_method,
                   COUNT(*) AS cnt,
                   COALESCE(SUM(total), 0) AS amount
            FROM receipts
            WHERE receipt_date = ? AND status = 'paid'
            GROUP BY payment_method
            """,
            (d,),
        ).fetchall()
    revenue = float(row["revenue"])
    cogs = float(row["cogs"])
    return {
        "receipt_date": d,
        "total_count": row["total_count"],
        "paid_count": row["paid_count"],
        "void_count": row["void_count"],
        "revenue": round(revenue, 2),
        "cups": int(row["cups"]),
        "cogs": round(cogs, 2),
        "discount": round(float(row["discount"]), 2),
        "gross_profit": round(revenue - cogs, 2),
        "by_payment": [dict(r) for r in by_pay],
    }


def daily_analytics(target_date: str | None = None) -> dict[str, Any]:
    """
    每日圖表整理：熱門品項、付款方式、時段分佈、與昨日比較。
    優先用收據明細；若無收據則 fallback 到 daily_product_sales / daily_records。
    """
    d = target_date or date.today().isoformat()
    try:
        d_obj = date.fromisoformat(d)
    except ValueError as e:
        raise ValueError("日期格式須為 YYYY-MM-DD") from e
    prev = (d_obj.fromordinal(d_obj.toordinal() - 1)).isoformat()

    with get_conn() as conn:
        summary = receipt_day_summary(d)

        # 熱門品項（收據）
        popular_rows = conn.execute(
            """
            SELECT
                COALESCE(ri.product_id, 0) AS product_id,
                ri.product_name AS name,
                SUM(ri.quantity) AS qty,
                SUM(ri.line_total) AS revenue,
                SUM(ri.quantity * ri.unit_cost) AS cogs,
                COUNT(DISTINCT r.id) AS order_count
            FROM receipt_items ri
            JOIN receipts r ON r.id = ri.receipt_id
            WHERE r.receipt_date = ? AND r.status = 'paid'
            GROUP BY ri.product_id, ri.product_name
            ORDER BY qty DESC, revenue DESC
            """,
            (d,),
        ).fetchall()

        source = "receipts"
        if not popular_rows:
            # fallback：日結產品銷量
            fallback = conn.execute(
                """
                SELECT
                    p.id AS product_id,
                    p.name AS name,
                    s.quantity AS qty,
                    s.quantity * s.unit_price AS revenue,
                    s.quantity * s.unit_cost AS cogs,
                    0 AS order_count
                FROM daily_product_sales s
                JOIN products p ON p.id = s.product_id
                WHERE s.record_date = ?
                ORDER BY s.quantity DESC
                """,
                (d,),
            ).fetchall()
            popular_rows = fallback
            source = "daily_sales" if fallback else "none"

        popular = []
        total_qty = sum(int(r["qty"] or 0) for r in popular_rows) or 0
        total_rev_items = sum(float(r["revenue"] or 0) for r in popular_rows) or 0.0
        for i, r in enumerate(popular_rows):
            qty = int(r["qty"] or 0)
            rev = float(r["revenue"] or 0)
            cogs = float(r["cogs"] or 0)
            popular.append(
                {
                    "rank": i + 1,
                    "product_id": r["product_id"],
                    "name": r["name"],
                    "qty": qty,
                    "revenue": round(rev, 2),
                    "cogs": round(cogs, 2),
                    "gross_profit": round(rev - cogs, 2),
                    "order_count": int(r["order_count"] or 0),
                    "qty_share_pct": round((qty / total_qty * 100) if total_qty else 0, 1),
                    "revenue_share_pct": round(
                        (rev / total_rev_items * 100) if total_rev_items else 0, 1
                    ),
                }
            )

        # 時段分佈（依收據 created_at 小時）
        hourly_raw = conn.execute(
            """
            SELECT
                CAST(substr(created_at, 12, 2) AS INTEGER) AS hour,
                COUNT(*) AS receipt_count,
                COALESCE(SUM(total), 0) AS revenue,
                COALESCE(SUM(cups), 0) AS cups
            FROM receipts
            WHERE receipt_date = ? AND status = 'paid'
            GROUP BY hour
            ORDER BY hour
            """,
            (d,),
        ).fetchall()
        hour_map = {int(r["hour"]): dict(r) for r in hourly_raw if r["hour"] is not None}
        hourly = []
        for h in range(24):
            row = hour_map.get(h)
            hourly.append(
                {
                    "hour": h,
                    "label": f"{h:02d}:00",
                    "receipt_count": int(row["receipt_count"]) if row else 0,
                    "revenue": round(float(row["revenue"]), 2) if row else 0.0,
                    "cups": int(row["cups"]) if row else 0,
                }
            )

        peak_hour = None
        if any(h["receipt_count"] > 0 for h in hourly):
            peak = max(hourly, key=lambda x: (x["receipt_count"], x["revenue"]))
            peak_hour = {
                "hour": peak["hour"],
                "label": peak["label"],
                "receipt_count": peak["receipt_count"],
                "revenue": peak["revenue"],
                "cups": peak["cups"],
            }

        # 昨日比較
        prev_summary = receipt_day_summary(prev)
        day_record = conn.execute(
            "SELECT * FROM daily_records WHERE record_date = ?", (d,)
        ).fetchone()

        # 若無收據但有日結，用日結補 summary 數字
        if summary["paid_count"] == 0 and day_record:
            summary = {
                **summary,
                "revenue": float(day_record["revenue"]),
                "cups": int(day_record["cups"]),
                "cogs": float(day_record["cogs"]),
                "gross_profit": float(day_record["revenue"]) - float(day_record["cogs"]),
                "from_daily_record": True,
            }

        paid = int(summary["paid_count"] or 0)
        avg_ticket = (
            round(float(summary["revenue"]) / paid, 2) if paid > 0 else 0.0
        )
        avg_cups_per_order = (
            round(float(summary["cups"]) / paid, 2) if paid > 0 else 0.0
        )

        def delta(curr: float, before: float) -> dict[str, float | None]:
            if before == 0:
                return {
                    "abs": round(curr - before, 2),
                    "pct": None if curr == 0 else 100.0,
                }
            return {
                "abs": round(curr - before, 2),
                "pct": round((curr - before) / before * 100, 1),
            }

        comparison = {
            "prev_date": prev,
            "revenue": delta(float(summary["revenue"]), float(prev_summary["revenue"])),
            "cups": delta(float(summary["cups"]), float(prev_summary["cups"])),
            "receipts": delta(
                float(summary["paid_count"]), float(prev_summary["paid_count"])
            ),
        }

        top = popular[0] if popular else None
        top_revenue = (
            max(popular, key=lambda x: x["revenue"]) if popular else None
        )

        # 近 7 日趨勢（含當日）
        week_start = (d_obj.fromordinal(d_obj.toordinal() - 6)).isoformat()
        week_rows = conn.execute(
            """
            SELECT receipt_date AS d,
                   COUNT(*) AS paid_count,
                   COALESCE(SUM(total), 0) AS revenue,
                   COALESCE(SUM(cups), 0) AS cups
            FROM receipts
            WHERE receipt_date BETWEEN ? AND ? AND status = 'paid'
            GROUP BY receipt_date
            """,
            (week_start, d),
        ).fetchall()
        week_map = {r["d"]: dict(r) for r in week_rows}
        # 日結補洞
        week_records = conn.execute(
            """
            SELECT record_date AS d, revenue, cups
            FROM daily_records
            WHERE record_date BETWEEN ? AND ?
            """,
            (week_start, d),
        ).fetchall()
        for r in week_records:
            if r["d"] not in week_map:
                week_map[r["d"]] = {
                    "d": r["d"],
                    "paid_count": 0,
                    "revenue": r["revenue"],
                    "cups": r["cups"],
                }

        week_trend = []
        for i in range(6, -1, -1):
            day_i = (d_obj.fromordinal(d_obj.toordinal() - i)).isoformat()
            row = week_map.get(day_i)
            week_trend.append(
                {
                    "date": day_i,
                    "label": day_i[5:],
                    "revenue": round(float(row["revenue"]), 2) if row else 0.0,
                    "cups": int(row["cups"]) if row else 0,
                    "paid_count": int(row["paid_count"]) if row else 0,
                }
            )

    return {
        "date": d,
        "source": source,
        "summary": {
            **summary,
            "avg_ticket": avg_ticket,
            "avg_cups_per_order": avg_cups_per_order,
        },
        "popular_items": popular,
        "top_by_qty": top,
        "top_by_revenue": top_revenue,
        "by_payment": summary.get("by_payment") or [],
        "hourly": hourly,
        "peak_hour": peak_hour,
        "comparison": comparison,
        "week_trend": week_trend,
        "insights": _build_daily_insights(
            popular=popular,
            peak_hour=peak_hour,
            comparison=comparison,
            summary=summary,
            top=top,
            top_revenue=top_revenue,
        ),
    }


def _build_daily_insights(
    popular: list[dict],
    peak_hour: dict | None,
    comparison: dict,
    summary: dict,
    top: dict | None,
    top_revenue: dict | None,
) -> list[str]:
    tips: list[str] = []
    if top:
        tips.append(
            f"今日最受歡迎：{top['name']}（{top['qty']} 杯，佔 {top['qty_share_pct']}%）"
        )
    if top_revenue and (not top or top_revenue["name"] != top["name"]):
        tips.append(
            f"今日營收冠軍：{top_revenue['name']}（${top_revenue['revenue']:.0f}）"
        )
    if peak_hour and peak_hour["receipt_count"] > 0:
        tips.append(
            f"尖峰時段：{peak_hour['label']}（{peak_hour['receipt_count']} 張收據）"
        )
    rev_pct = comparison["revenue"].get("pct")
    if rev_pct is not None:
        direction = "上升" if rev_pct >= 0 else "下降"
        tips.append(f"營業額較昨日{direction} {abs(rev_pct):.1f}%")
    elif float(summary.get("revenue") or 0) > 0:
        tips.append("昨日無收據對比基準，今日已有營業數據")
    if not tips:
        tips.append("此日尚無銷售數據，可先用「收據 / POS」開單。")
    return tips


# ---------- 食材 / 庫存 / 採購 / 配送 / Agent ----------


def seed_inventory_if_empty(conn: sqlite3.Connection | None = None) -> None:
    own = conn is None
    if own:
        conn = get_conn()
    try:
        n = conn.execute("SELECT COUNT(*) AS c FROM ingredients").fetchone()["c"]
        if n > 0:
            return
        ingredients = [
            # name, unit, shelf_life, reorder_point, reorder_qty, unit_cost, category, storage
            ("咖啡豆", "kg", 60, 3, 5, 180, "原料", "常溫密封"),
            ("鮮奶", "L", 5, 8, 15, 18, "乳製品", "冷藏"),
            ("燕麥奶", "L", 7, 3, 6, 28, "乳製品", "冷藏"),
            ("巧克力醬", "L", 30, 1, 2, 45, "原料", "常溫"),
            ("抹茶粉", "kg", 90, 0.3, 0.5, 220, "原料", "常溫密封"),
            ("紅茶包", "盒", 180, 2, 4, 35, "原料", "常溫"),
            ("紙杯 12oz", "個", 365, 200, 500, 0.4, "耗材", "常溫"),
            ("杯蓋", "個", 365, 200, 500, 0.25, "耗材", "常溫"),
            ("糖漿（香草）", "L", 60, 1, 2, 40, "原料", "常溫"),
            ("冰塊", "kg", 1, 5, 10, 3, "耗材", "冷凍"),
        ]
        for row in ingredients:
            conn.execute(
                """
                INSERT INTO ingredients
                (name, unit, shelf_life_days, reorder_point, reorder_qty, unit_cost, category, storage, is_active)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1)
                """,
                row,
            )
        # 批次（含即期）
        today = date.today()
        batches = [
            ("咖啡豆", 4.5, 45, ""),
            ("鮮奶", 6.0, 2, "即期批"),
            ("鮮奶", 10.0, 5, ""),
            ("燕麥奶", 2.0, 3, "即期批"),
            ("燕麥奶", 4.0, 7, ""),
            ("巧克力醬", 1.5, 20, ""),
            ("抹茶粉", 0.4, 60, ""),
            ("紅茶包", 3, 120, ""),
            ("紙杯 12oz", 280, 300, ""),
            ("杯蓋", 250, 300, ""),
            ("糖漿（香草）", 0.8, 40, ""),
            ("冰塊", 4, 1, "每日產製"),
        ]
        for name, qty, days_left, notes in batches:
            ing = conn.execute(
                "SELECT id FROM ingredients WHERE name=?", (name,)
            ).fetchone()
            if not ing:
                continue
            exp = (today + timedelta(days=days_left)).isoformat()
            conn.execute(
                """
                INSERT INTO inventory_batches
                (ingredient_id, quantity, expiry_date, received_at, supplier, notes)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    ing["id"],
                    qty,
                    exp,
                    today.isoformat(),
                    "示範供應商",
                    notes,
                ),
            )

        # 配方 BOM（產品名 → 食材）
        bom = [
            ("Americano", "咖啡豆", 0.018),
            ("Americano", "紙杯 12oz", 1),
            ("Americano", "杯蓋", 1),
            ("Latte", "咖啡豆", 0.018),
            ("Latte", "鮮奶", 0.22),
            ("Latte", "紙杯 12oz", 1),
            ("Latte", "杯蓋", 1),
            ("Cappuccino", "咖啡豆", 0.018),
            ("Cappuccino", "鮮奶", 0.18),
            ("Cappuccino", "紙杯 12oz", 1),
            ("Flat White", "咖啡豆", 0.02),
            ("Flat White", "鮮奶", 0.2),
            ("Mocha", "咖啡豆", 0.018),
            ("Mocha", "鮮奶", 0.2),
            ("Mocha", "巧克力醬", 0.03),
            ("Cold Brew", "咖啡豆", 0.025),
            ("Cold Brew", "冰塊", 0.15),
            ("Cold Brew", "紙杯 12oz", 1),
            ("Matcha Latte", "抹茶粉", 0.01),
            ("Matcha Latte", "鮮奶", 0.22),
            ("Tea Latte", "紅茶包", 0.05),
            ("Tea Latte", "鮮奶", 0.2),
        ]
        for pname, iname, amt in bom:
            p = conn.execute(
                "SELECT id FROM products WHERE name=?", (pname,)
            ).fetchone()
            i = conn.execute(
                "SELECT id FROM ingredients WHERE name=?", (iname,)
            ).fetchone()
            if p and i:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO product_recipes
                    (product_id, ingredient_id, amount_per_unit)
                    VALUES (?, ?, ?)
                    """,
                    (p["id"], i["id"], amt),
                )

        # 節慶
        events = [
            ((today + timedelta(days=2)).isoformat(), "週末市集", "high", "預計客流+20%"),
            ((today + timedelta(days=5)).isoformat(), "公司團建日", "medium", "外帶訂單可能增加"),
            ((today + timedelta(days=10)).isoformat(), "限時促銷週", "high", "第二杯半價"),
        ]
        for ed, name, impact, notes in events:
            conn.execute(
                "INSERT INTO store_events (event_date, name, impact, notes) VALUES (?,?,?,?)",
                (ed, name, impact, notes),
            )

        # 歷史配送
        for i in range(5, 0, -1):
            d = (today - timedelta(days=i * 2)).isoformat()
            conn.execute(
                """
                INSERT INTO deliveries
                (delivery_date, ingredient_name, quantity, unit, quality_score, notes, created_at)
                VALUES (?, '鮮奶', 12, 'L', ?, '晨間到貨', ?)
                """,
                (d, 4.5 + (i % 3) * 0.2, datetime.now().isoformat(timespec="seconds")),
            )
        conn.commit()
    finally:
        if own:
            conn.close()


def inventory_snapshot() -> list[dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT
                i.id, i.name, i.unit, i.shelf_life_days, i.reorder_point,
                i.reorder_qty, i.unit_cost, i.category, i.storage,
                COALESCE(SUM(b.quantity), 0) AS on_hand,
                MIN(b.expiry_date) AS nearest_expiry
            FROM ingredients i
            LEFT JOIN inventory_batches b ON b.ingredient_id = i.id AND b.quantity > 0
            WHERE i.is_active = 1
            GROUP BY i.id
            ORDER BY i.name
            """
        ).fetchall()
    return [dict(r) for r in rows]


def near_expiry_batches(within_days: int = 5) -> list[dict[str, Any]]:
    limit = (date.today() + timedelta(days=within_days)).isoformat()
    today = date.today().isoformat()
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT b.*, i.name AS ingredient_name, i.unit, i.storage
            FROM inventory_batches b
            JOIN ingredients i ON i.id = b.ingredient_id
            WHERE b.quantity > 0 AND b.expiry_date IS NOT NULL
              AND b.expiry_date <= ? AND b.expiry_date >= ?
            ORDER BY b.expiry_date ASC
            """,
            (limit, today),
        ).fetchall()
    return [dict(r) for r in rows]


def list_recipes() -> list[dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT p.name AS product_name, i.name AS ingredient_name,
                   i.unit, r.amount_per_unit
            FROM product_recipes r
            JOIN products p ON p.id = r.product_id
            JOIN ingredients i ON i.id = r.ingredient_id
            ORDER BY p.name, i.name
            """
        ).fetchall()
    return [dict(r) for r in rows]


def list_events(
    start: str | None = None, end: str | None = None
) -> list[dict[str, Any]]:
    q = "SELECT * FROM store_events WHERE 1=1"
    params: list[Any] = []
    if start:
        q += " AND event_date >= ?"
        params.append(start)
    if end:
        q += " AND event_date <= ?"
        params.append(end)
    q += " ORDER BY event_date ASC"
    with get_conn() as conn:
        return [dict(r) for r in conn.execute(q, params).fetchall()]


def add_event(payload: dict[str, Any]) -> dict[str, Any]:
    with get_conn() as conn:
        cur = conn.execute(
            """
            INSERT INTO store_events (event_date, name, impact, notes)
            VALUES (?, ?, ?, ?)
            """,
            (
                payload["event_date"],
                payload["name"],
                payload.get("impact") or "medium",
                payload.get("notes") or "",
            ),
        )
        conn.commit()
        row = conn.execute(
            "SELECT * FROM store_events WHERE id=?", (cur.lastrowid,)
        ).fetchone()
    return dict(row)


def list_ingredients() -> list[dict[str, Any]]:
    with get_conn() as conn:
        return [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM ingredients WHERE is_active=1 ORDER BY name"
            ).fetchall()
        ]


def adjust_inventory(
    ingredient_id: int, quantity_delta: float, expiry_date: str | None = None, notes: str = ""
) -> dict[str, Any]:
    """正數入庫、負數出庫（從最近效期批次扣）。"""
    with get_conn() as conn:
        ing = conn.execute(
            "SELECT * FROM ingredients WHERE id=?", (ingredient_id,)
        ).fetchone()
        if not ing:
            raise ValueError("找不到食材")
        if quantity_delta > 0:
            exp = expiry_date or (
                date.today() + timedelta(days=int(ing["shelf_life_days"]))
            ).isoformat()
            conn.execute(
                """
                INSERT INTO inventory_batches
                (ingredient_id, quantity, expiry_date, received_at, notes)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    ingredient_id,
                    quantity_delta,
                    exp,
                    date.today().isoformat(),
                    notes or "手動入庫",
                ),
            )
        elif quantity_delta < 0:
            need = -quantity_delta
            batches = conn.execute(
                """
                SELECT * FROM inventory_batches
                WHERE ingredient_id=? AND quantity > 0
                ORDER BY (expiry_date IS NULL), expiry_date ASC, id ASC
                """,
                (ingredient_id,),
            ).fetchall()
            for b in batches:
                if need <= 0:
                    break
                take = min(float(b["quantity"]), need)
                new_q = float(b["quantity"]) - take
                conn.execute(
                    "UPDATE inventory_batches SET quantity=? WHERE id=?",
                    (new_q, b["id"]),
                )
                need -= take
            if need > 0.001:
                raise ValueError("庫存不足，無法扣減")
        conn.commit()
    snap = [x for x in inventory_snapshot() if x["id"] == ingredient_id]
    return snap[0] if snap else {}


def save_purchase_suggestions(
    items: list[dict[str, Any]], source: str = "ai_agent"
) -> int:
    now = datetime.now().isoformat(timespec="seconds")
    with get_conn() as conn:
        # 清除舊的 pending 建議，保留已接受
        conn.execute(
            "DELETE FROM purchase_suggestions WHERE status='pending' AND source=?",
            (source,),
        )
        n = 0
        for it in items:
            conn.execute(
                """
                INSERT INTO purchase_suggestions
                (created_at, ingredient_name, unit, suggested_qty, priority,
                 reason, preferred_delivery_date, estimated_cost_hkd, status, source)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?)
                """,
                (
                    now,
                    it.get("ingredient_name") or "",
                    it.get("unit") or "",
                    float(it.get("suggested_qty") or 0),
                    it.get("priority") or "medium",
                    it.get("reason") or "",
                    it.get("preferred_delivery_date") or "",
                    float(it.get("estimated_cost_hkd") or 0),
                    source,
                ),
            )
            n += 1
        conn.commit()
    return n


def list_purchase_suggestions(status: str | None = "pending") -> list[dict[str, Any]]:
    q = "SELECT * FROM purchase_suggestions WHERE 1=1"
    params: list[Any] = []
    if status:
        q += " AND status=?"
        params.append(status)
    q += " ORDER BY CASE priority WHEN 'urgent' THEN 0 WHEN 'high' THEN 1 WHEN 'medium' THEN 2 ELSE 3 END, id DESC"
    with get_conn() as conn:
        return [dict(r) for r in conn.execute(q, params).fetchall()]


def update_purchase_status(suggestion_id: int, status: str) -> bool:
    with get_conn() as conn:
        cur = conn.execute(
            "UPDATE purchase_suggestions SET status=? WHERE id=?",
            (status, suggestion_id),
        )
        conn.commit()
        return cur.rowcount > 0


def list_deliveries(limit: int = 20) -> list[dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM deliveries ORDER BY delivery_date DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [dict(r) for r in rows]


def add_delivery(payload: dict[str, Any]) -> dict[str, Any]:
    now = datetime.now().isoformat(timespec="seconds")
    with get_conn() as conn:
        cur = conn.execute(
            """
            INSERT INTO deliveries
            (delivery_date, ingredient_name, quantity, unit, quality_score, notes, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                payload["delivery_date"],
                payload["ingredient_name"],
                float(payload["quantity"]),
                payload.get("unit") or "",
                float(payload.get("quality_score") or 5),
                payload.get("notes") or "",
                now,
            ),
        )
        conn.commit()
        row = conn.execute(
            "SELECT * FROM deliveries WHERE id=?", (cur.lastrowid,)
        ).fetchone()
    return dict(row)


def save_agent_run(kind: str, payload: dict[str, Any]) -> None:
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO agent_runs (kind, created_at, payload_json) VALUES (?, ?, ?)",
            (
                kind,
                datetime.now().isoformat(timespec="seconds"),
                json_dumps(payload),
            ),
        )
        conn.commit()


def json_dumps(obj: Any) -> str:
    import json

    return json.dumps(obj, ensure_ascii=False, default=str)


def list_agent_runs(limit: int = 10) -> list[dict[str, Any]]:
    import json

    with get_conn() as conn:
        rows = conn.execute(
            "SELECT id, kind, created_at, payload_json FROM agent_runs ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        try:
            d["payload"] = json.loads(d.pop("payload_json"))
        except Exception:
            d["payload"] = {"raw": d.pop("payload_json", "")}
        out.append(d)
    return out


# ---------- 社群評價 / 會員 / 優惠券 ----------


def seed_crm_if_empty(conn: sqlite3.Connection | None = None) -> None:
    own = conn is None
    if own:
        conn = get_conn()
    try:
        n = conn.execute("SELECT COUNT(*) AS c FROM social_reviews").fetchone()["c"]
        if n > 0:
            return
        now = datetime.now().isoformat(timespec="seconds")
        today = date.today()
        reviews = [
            (
                "Google Maps",
                "Chan T.",
                5,
                "Latte 很好喝，店員親切！成為附近上班的固定咖啡站。",
                (today - timedelta(days=1)).isoformat(),
                "positive",
            ),
            (
                "Google Maps",
                "Winnie L.",
                2,
                "等了差不多20分鐘才拿到美式，尖峰時段人手好像不夠。",
                (today - timedelta(days=0)).isoformat(),
                "negative",
            ),
            (
                "Facebook",
                "Alex Wong",
                4,
                "空間舒服，Matcha Latte 不錯，希望可以多些素食小食。",
                (today - timedelta(days=2)).isoformat(),
                "positive",
            ),
            (
                "Facebook",
                "Mandy",
                1,
                "點了少糖結果很甜，而且杯蓋漏。不會再來了。",
                (today - timedelta(days=1)).isoformat(),
                "negative",
            ),
            (
                "Google Maps",
                "Chris",
                3,
                "咖啡一般，但冷氣很凍，適合下午讀書。價錢偏高。",
                (today - timedelta(days=3)).isoformat(),
                "neutral",
            ),
            (
                "Facebook",
                "Jojo",
                5,
                "第二次造訪！Flat White 奶泡細緻，會推介朋友。",
                (today - timedelta(days=4)).isoformat(),
                "positive",
            ),
        ]
        for platform, author, rating, content, rdate, sentiment in reviews:
            conn.execute(
                """
                INSERT INTO social_reviews
                (platform, author, rating, content, review_date, status, sentiment, created_at)
                VALUES (?, ?, ?, ?, ?, 'pending', ?, ?)
                """,
                (platform, author, rating, content, rdate, sentiment, now),
            )

        members = [
            (
                "Amy Cheung",
                "9123xxxx",
                "amy@example.com",
                "高頻上班族",
                2480,
                32,
                77.5,
                "Latte",
                (today - timedelta(days=1)).isoformat(),
                "WhatsApp",
                "每週至少3次，偏好早晨外帶",
            ),
            (
                "Ben Liu",
                "6111xxxx",
                "ben@example.com",
                "週末休閒客",
                620,
                6,
                103.3,
                "Mocha",
                (today - timedelta(days=12)).isoformat(),
                "Facebook",
                "週末下午堂食，愛甜飲",
            ),
            (
                "Cathy Ng",
                "9555xxxx",
                "cathy@example.com",
                "沉睡會員",
                890,
                8,
                111.2,
                "Cappuccino",
                (today - timedelta(days=45)).isoformat(),
                "Email",
                "超過一個月未到店",
            ),
            (
                "David Ho",
                "9888xxxx",
                "david@example.com",
                "健康取向",
                1340,
                15,
                89.3,
                "Matcha Latte",
                (today - timedelta(days=5)).isoformat(),
                "WhatsApp",
                "偏好燕麥奶、低糖",
            ),
            (
                "Eva Lam",
                "9000xxxx",
                "eva@example.com",
                "價格敏感",
                410,
                9,
                45.5,
                "Americano",
                (today - timedelta(days=8)).isoformat(),
                "SMS",
                "常點最平款，對優惠反應高",
            ),
            (
                "Frank Yu",
                "9333xxxx",
                "frank@example.com",
                "高消費VIP",
                5120,
                28,
                182.8,
                "Flat White",
                (today - timedelta(days=2)).isoformat(),
                "WhatsApp",
                "常與朋友分享、愛新品",
            ),
        ]
        for m in members:
            conn.execute(
                """
                INSERT INTO members
                (name, phone, email, segment, total_spend, visit_count, avg_ticket,
                 favorite_product, last_visit, prefer_channel, notes, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (*m, now),
            )
        conn.commit()
    finally:
        if own:
            conn.close()


def list_reviews(
    status: str | None = None, platform: str | None = None, limit: int = 50
) -> list[dict[str, Any]]:
    q = "SELECT * FROM social_reviews WHERE 1=1"
    params: list[Any] = []
    if status:
        q += " AND status=?"
        params.append(status)
    if platform:
        q += " AND platform=?"
        params.append(platform)
    q += " ORDER BY review_date DESC, id DESC LIMIT ?"
    params.append(limit)
    with get_conn() as conn:
        return [dict(r) for r in conn.execute(q, params).fetchall()]


def add_review(payload: dict[str, Any]) -> dict[str, Any]:
    now = datetime.now().isoformat(timespec="seconds")
    with get_conn() as conn:
        cur = conn.execute(
            """
            INSERT INTO social_reviews
            (platform, author, rating, content, review_date, status, sentiment, created_at)
            VALUES (?, ?, ?, ?, ?, 'pending', ?, ?)
            """,
            (
                payload.get("platform") or "Google Maps",
                payload.get("author") or "匿名",
                float(payload["rating"]) if payload.get("rating") is not None else None,
                payload["content"],
                payload.get("review_date") or date.today().isoformat(),
                payload.get("sentiment") or "",
                now,
            ),
        )
        conn.commit()
        row = conn.execute(
            "SELECT * FROM social_reviews WHERE id=?", (cur.lastrowid,)
        ).fetchone()
    return dict(row)


def update_review_reply(
    review_id: int,
    reply_draft: str,
    status: str = "drafted",
    sentiment: str | None = None,
) -> dict[str, Any]:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM social_reviews WHERE id=?", (review_id,)
        ).fetchone()
        if not row:
            raise ValueError("找不到評價")
        replied_at = (
            datetime.now().isoformat(timespec="seconds")
            if status in ("replied", "approved")
            else row["replied_at"]
        )
        conn.execute(
            """
            UPDATE social_reviews
            SET reply_draft=?, status=?, replied_at=?,
                sentiment=COALESCE(?, sentiment)
            WHERE id=?
            """,
            (reply_draft, status, replied_at, sentiment, review_id),
        )
        conn.commit()
        row = conn.execute(
            "SELECT * FROM social_reviews WHERE id=?", (review_id,)
        ).fetchone()
    return dict(row)


def review_stats() -> dict[str, Any]:
    with get_conn() as conn:
        row = conn.execute(
            """
            SELECT
              COUNT(*) AS total,
              SUM(CASE WHEN status='pending' THEN 1 ELSE 0 END) AS pending,
              SUM(CASE WHEN status IN ('drafted','approved') THEN 1 ELSE 0 END) AS drafted,
              SUM(CASE WHEN status='replied' THEN 1 ELSE 0 END) AS replied,
              AVG(rating) AS avg_rating
            FROM social_reviews
            """
        ).fetchone()
        by_platform = conn.execute(
            """
            SELECT platform, COUNT(*) AS cnt, AVG(rating) AS avg_rating
            FROM social_reviews GROUP BY platform
            """
        ).fetchall()
    return {
        "total": row["total"] or 0,
        "pending": row["pending"] or 0,
        "drafted": row["drafted"] or 0,
        "replied": row["replied"] or 0,
        "avg_rating": round(float(row["avg_rating"] or 0), 2),
        "by_platform": [dict(r) for r in by_platform],
    }


def list_members(segment: str | None = None) -> list[dict[str, Any]]:
    q = "SELECT * FROM members WHERE 1=1"
    params: list[Any] = []
    if segment:
        q += " AND segment=?"
        params.append(segment)
    q += " ORDER BY total_spend DESC"
    with get_conn() as conn:
        return [dict(r) for r in conn.execute(q, params).fetchall()]


def add_member(payload: dict[str, Any]) -> dict[str, Any]:
    now = datetime.now().isoformat(timespec="seconds")
    with get_conn() as conn:
        cur = conn.execute(
            """
            INSERT INTO members
            (name, phone, email, segment, total_spend, visit_count, avg_ticket,
             favorite_product, last_visit, prefer_channel, notes, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                payload["name"],
                payload.get("phone") or "",
                payload.get("email") or "",
                payload.get("segment") or "一般",
                float(payload.get("total_spend") or 0),
                int(payload.get("visit_count") or 0),
                float(payload.get("avg_ticket") or 0),
                payload.get("favorite_product") or "",
                payload.get("last_visit") or None,
                payload.get("prefer_channel") or "WhatsApp",
                payload.get("notes") or "",
                now,
            ),
        )
        conn.commit()
        row = conn.execute(
            "SELECT * FROM members WHERE id=?", (cur.lastrowid,)
        ).fetchone()
    return dict(row)


def save_coupons(items: list[dict[str, Any]], source: str = "ai_agent") -> int:
    now = datetime.now().isoformat(timespec="seconds")
    n = 0
    with get_conn() as conn:
        for it in items:
            code = it.get("code") or _gen_coupon_code(conn)
            try:
                conn.execute(
                    """
                    INSERT INTO coupons
                    (code, member_id, member_name, segment, title, discount_type,
                     discount_value, message_body, channel, status, valid_until, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'draft', ?, ?)
                    """,
                    (
                        code,
                        it.get("member_id"),
                        it.get("member_name") or "",
                        it.get("segment") or "",
                        it.get("title") or "專屬優惠",
                        it.get("discount_type") or "percent",
                        float(it.get("discount_value") or 0),
                        it.get("message_body") or it.get("message") or "",
                        it.get("channel") or "WhatsApp",
                        it.get("valid_until")
                        or (date.today() + timedelta(days=14)).isoformat(),
                        now,
                    ),
                )
                n += 1
            except sqlite3.IntegrityError:
                continue
        conn.commit()
    return n


def _gen_coupon_code(conn: sqlite3.Connection) -> str:
    import random
    import string

    for _ in range(20):
        code = "AIC-" + "".join(
            random.choices(string.ascii_uppercase + string.digits, k=6)
        )
        exists = conn.execute(
            "SELECT 1 FROM coupons WHERE code=?", (code,)
        ).fetchone()
        if not exists:
            return code
    return f"AIC-{int(datetime.now().timestamp())}"


def list_coupons(status: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
    q = "SELECT * FROM coupons WHERE 1=1"
    params: list[Any] = []
    if status:
        q += " AND status=?"
        params.append(status)
    q += " ORDER BY id DESC LIMIT ?"
    params.append(limit)
    with get_conn() as conn:
        return [dict(r) for r in conn.execute(q, params).fetchall()]


def update_coupon_status(coupon_id: int, status: str) -> dict[str, Any]:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM coupons WHERE id=?", (coupon_id,)
        ).fetchone()
        if not row:
            raise ValueError("找不到優惠券")
        sent_at = (
            datetime.now().isoformat(timespec="seconds")
            if status == "sent"
            else row["sent_at"]
        )
        conn.execute(
            "UPDATE coupons SET status=?, sent_at=? WHERE id=?",
            (status, sent_at, coupon_id),
        )
        conn.commit()
        row = conn.execute(
            "SELECT * FROM coupons WHERE id=?", (coupon_id,)
        ).fetchone()
    return dict(row)


def save_promo_copies(items: list[dict[str, Any]]) -> int:
    now = datetime.now().isoformat(timespec="seconds")
    n = 0
    with get_conn() as conn:
        for it in items:
            conn.execute(
                """
                INSERT INTO promo_copies
                (occasion, platform, title, body, hashtags, cta, created_at, source)
                VALUES (?, ?, ?, ?, ?, ?, ?, 'ai_agent')
                """,
                (
                    it.get("occasion") or "一般",
                    it.get("platform") or "Facebook",
                    it.get("title") or "",
                    it.get("body") or it.get("copy") or "",
                    it.get("hashtags")
                    if isinstance(it.get("hashtags"), str)
                    else " ".join(it.get("hashtags") or []),
                    it.get("cta") or "",
                    now,
                ),
            )
            n += 1
        conn.commit()
    return n


def list_promo_copies(limit: int = 20) -> list[dict[str, Any]]:
    with get_conn() as conn:
        return [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM promo_copies ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        ]


def crm_snapshot() -> dict[str, Any]:
    return {
        "reviews": list_reviews(limit=30),
        "review_stats": review_stats(),
        "members": list_members(),
        "coupons": list_coupons(limit=30),
        "promo_copies": list_promo_copies(10),
    }


# ---------- 顧客端訂單 / 無障礙支援 ----------


def _next_order_no(conn: sqlite3.Connection, order_date: str) -> str:
    day_key = order_date.replace("-", "")
    prefix = f"C-{day_key}-"
    row = conn.execute(
        """
        SELECT order_no FROM customer_orders
        WHERE order_no LIKE ?
        ORDER BY order_no DESC LIMIT 1
        """,
        (prefix + "%",),
    ).fetchone()
    if not row:
        return f"{prefix}001"
    try:
        seq = int(row["order_no"].split("-")[-1]) + 1
    except ValueError:
        seq = 1
    return f"{prefix}{seq:03d}"


def _next_session_code(conn: sqlite3.Connection) -> str:
    day_key = date.today().strftime("%Y%m%d")
    prefix = f"S-{day_key}-"
    row = conn.execute(
        """
        SELECT session_code FROM support_sessions
        WHERE session_code LIKE ?
        ORDER BY session_code DESC LIMIT 1
        """,
        (prefix + "%",),
    ).fetchone()
    if not row:
        return f"{prefix}001"
    try:
        seq = int(row["session_code"].split("-")[-1]) + 1
    except ValueError:
        seq = 1
    return f"{prefix}{seq:03d}"


def get_customer_order(
    order_id: int, conn: sqlite3.Connection | None = None
) -> dict[str, Any]:
    own = conn is None
    if own:
        conn = get_conn()
    try:
        row = conn.execute(
            "SELECT * FROM customer_orders WHERE id = ?", (order_id,)
        ).fetchone()
        if not row:
            raise ValueError("找不到訂單")
        items = conn.execute(
            """
            SELECT * FROM customer_order_items
            WHERE order_id = ? ORDER BY id
            """,
            (order_id,),
        ).fetchall()
        order = dict(row)
        order["items"] = [dict(i) for i in items]
        return order
    finally:
        if own:
            conn.close()


def create_customer_order(payload: dict[str, Any]) -> dict[str, Any]:
    """
    顧客下單。預設 status=pending_payment；
    若 payload.pay_now=True 則直接標記 paid 並同步開立收據。
    items: [{product_id, quantity}]
    """
    items = payload.get("items") or []
    if not items:
        raise ValueError("訂單至少需要一項產品")

    customer_name = str(payload.get("customer_name") or "").strip() or "顧客"
    notes = str(payload.get("notes") or "").strip()
    accessibility_needs = str(payload.get("accessibility_needs") or "").strip()
    payment_method = str(payload.get("payment_method") or "").strip()
    discount = float(payload.get("discount") or 0)
    if discount < 0:
        raise ValueError("折扣不可為負")
    pay_now = bool(payload.get("pay_now"))
    now = datetime.now().isoformat(timespec="seconds")
    order_date = date.today().isoformat()

    with get_conn() as conn:
        line_rows: list[dict[str, Any]] = []
        subtotal = 0.0
        cups = 0

        for raw in items:
            pid = int(raw["product_id"])
            qty = int(raw.get("quantity") or 0)
            if qty <= 0:
                continue
            prod = conn.execute(
                "SELECT * FROM products WHERE id = ? AND is_active = 1", (pid,)
            ).fetchone()
            if not prod:
                raise ValueError(f"找不到上架產品 id={pid}")
            unit_price = float(prod["price"])
            line_total = qty * unit_price
            subtotal += line_total
            cups += qty
            line_rows.append(
                {
                    "product_id": pid,
                    "product_name": prod["name"],
                    "quantity": qty,
                    "unit_price": unit_price,
                    "line_total": round(line_total, 2),
                }
            )

        if not line_rows:
            raise ValueError("請至少選擇一項數量 > 0 的產品")
        if discount > subtotal:
            raise ValueError("折扣不可大於小計")

        total = round(subtotal - discount, 2)
        order_no = _next_order_no(conn, order_date)
        status = "paid" if pay_now else "pending_payment"
        paid_at = now if pay_now else None
        if pay_now and not payment_method:
            payment_method = "線上付款"

        cur = conn.execute(
            """
            INSERT INTO customer_orders (
                order_no, customer_name, status, payment_method,
                subtotal, discount, total, cups, notes, accessibility_needs,
                receipt_id, created_at, paid_at, updated_at, announced
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?, ?, ?, 0)
            """,
            (
                order_no,
                customer_name,
                status,
                payment_method,
                round(subtotal, 2),
                discount,
                total,
                cups,
                notes,
                accessibility_needs,
                now,
                paid_at,
                now,
            ),
        )
        order_id = int(cur.lastrowid)

        for line in line_rows:
            conn.execute(
                """
                INSERT INTO customer_order_items (
                    order_id, product_id, product_name, quantity,
                    unit_price, line_total
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    order_id,
                    line["product_id"],
                    line["product_name"],
                    line["quantity"],
                    line["unit_price"],
                    line["line_total"],
                ),
            )

        receipt_id = None
        if pay_now:
            receipt_id = _sync_order_to_receipt(conn, order_id, payment_method)
            conn.execute(
                "UPDATE customer_orders SET receipt_id=? WHERE id=?",
                (receipt_id, order_id),
            )

        conn.commit()
        return get_customer_order(order_id, conn)


def _sync_order_to_receipt(
    conn: sqlite3.Connection, order_id: int, payment_method: str
) -> int:
    """將已付款顧客訂單同步為收據（並重算日結）。"""
    order = get_customer_order(order_id, conn)
    receipt_date = date.today().isoformat()
    now = datetime.now().isoformat(timespec="seconds")
    discount = float(order.get("discount") or 0)

    line_rows: list[dict[str, Any]] = []
    subtotal = 0.0
    cogs_total = 0.0
    cups = 0

    for item in order["items"]:
        pid = item.get("product_id")
        qty = int(item["quantity"])
        unit_price = float(item["unit_price"])
        unit_cost = 0.0
        if pid:
            prod = conn.execute(
                "SELECT cost FROM products WHERE id = ?", (pid,)
            ).fetchone()
            if prod:
                unit_cost = float(prod["cost"])
        line_total = qty * unit_price
        subtotal += line_total
        cogs_total += qty * unit_cost
        cups += qty
        line_rows.append(
            {
                "product_id": pid,
                "product_name": item["product_name"],
                "quantity": qty,
                "unit_price": unit_price,
                "unit_cost": unit_cost,
                "line_total": round(line_total, 2),
            }
        )

    total = round(subtotal - discount, 2)
    receipt_no = _next_receipt_no(conn, receipt_date)
    notes = f"顧客訂單 {order['order_no']}"
    if order.get("notes"):
        notes += f" · {order['notes']}"

    cur = conn.execute(
        """
        INSERT INTO receipts (
            receipt_no, receipt_date, created_at, payment_method, status,
            subtotal, discount, total, cups, cogs_total, customer_name, notes
        ) VALUES (?, ?, ?, ?, 'paid', ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            receipt_no,
            receipt_date,
            now,
            payment_method or "線上付款",
            round(subtotal, 2),
            discount,
            total,
            cups,
            round(cogs_total, 2),
            order.get("customer_name") or "",
            notes,
        ),
    )
    receipt_id = int(cur.lastrowid)
    for line in line_rows:
        conn.execute(
            """
            INSERT INTO receipt_items (
                receipt_id, product_id, product_name, quantity,
                unit_price, unit_cost, line_total
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                receipt_id,
                line["product_id"],
                line["product_name"],
                line["quantity"],
                line["unit_price"],
                line["unit_cost"],
                line["line_total"],
            ),
        )
    recompute_daily_from_receipts(receipt_date, conn)
    return receipt_id


def pay_customer_order(
    order_id: int, payment_method: str = "線上付款"
) -> dict[str, Any]:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM customer_orders WHERE id = ?", (order_id,)
        ).fetchone()
        if not row:
            raise ValueError("找不到訂單")
        if row["status"] not in ("pending_payment",):
            raise ValueError(f"訂單狀態「{row['status']}」無法付款")
        now = datetime.now().isoformat(timespec="seconds")
        method = (payment_method or "線上付款").strip() or "線上付款"
        receipt_id = _sync_order_to_receipt(conn, order_id, method)
        conn.execute(
            """
            UPDATE customer_orders
            SET status='paid', payment_method=?, paid_at=?, updated_at=?, receipt_id=?
            WHERE id=?
            """,
            (method, now, now, receipt_id, order_id),
        )
        conn.commit()
        return get_customer_order(order_id, conn)


def normalize_order_status(status: str) -> str:
    """
    Accept ARCH + legacy UI statuses; persist legacy-compatible values
    so existing frontend keeps working (P1 status unification).
    """
    s = (status or "").strip()
    arch_to_stored = {
        "received": "pending_payment",
        "brewing": "preparing",
        "queued": "preparing",
        "error": "cancelled",  # terminal failure → cancel path for UI
    }
    return arch_to_stored.get(s, s)


def update_customer_order_status(
    order_id: int, status: str, announced: bool | None = None
) -> dict[str, Any]:
    status = normalize_order_status(status)
    allowed = {
        "pending_payment",
        "paid",
        "preparing",
        "ready",
        "completed",
        "cancelled",
    }
    if status not in allowed:
        raise ValueError(
            f"無效狀態：{status}（可用 legacy 或 ARCH：received/paid/queued/brewing/ready/completed/cancelled/error）"
        )
    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM customer_orders WHERE id = ?", (order_id,)
        ).fetchone()
        if not row:
            raise ValueError("找不到訂單")
        now = datetime.now().isoformat(timespec="seconds")
        if announced is None:
            conn.execute(
                "UPDATE customer_orders SET status=?, updated_at=? WHERE id=?",
                (status, now, order_id),
            )
        else:
            conn.execute(
                """
                UPDATE customer_orders
                SET status=?, updated_at=?, announced=?
                WHERE id=?
                """,
                (status, now, 1 if announced else 0, order_id),
            )
        conn.commit()
        return get_customer_order(order_id, conn)


def mark_order_announced(order_id: int) -> dict[str, Any]:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT id FROM customer_orders WHERE id = ?", (order_id,)
        ).fetchone()
        if not row:
            raise ValueError("找不到訂單")
        now = datetime.now().isoformat(timespec="seconds")
        conn.execute(
            "UPDATE customer_orders SET announced=1, updated_at=? WHERE id=?",
            (now, order_id),
        )
        conn.commit()
        return get_customer_order(order_id, conn)


def list_customer_orders(
    status: str | None = None,
    active_only: bool = False,
    limit: int = 50,
) -> list[dict[str, Any]]:
    query = "SELECT * FROM customer_orders WHERE 1=1"
    params: list[Any] = []
    if status:
        query += " AND status = ?"
        params.append(status)
    if active_only:
        query += (
            " AND status IN ('pending_payment','paid','preparing','ready')"
        )
    query += " ORDER BY created_at DESC, id DESC LIMIT ?"
    params.append(limit)
    with get_conn() as conn:
        rows = conn.execute(query, params).fetchall()
        result = []
        for r in rows:
            order = dict(r)
            items = conn.execute(
                """
                SELECT * FROM customer_order_items
                WHERE order_id = ? ORDER BY id
                """,
                (order["id"],),
            ).fetchall()
            order["items"] = [dict(i) for i in items]
            result.append(order)
    return result


def customer_order_stats() -> dict[str, Any]:
    with get_conn() as conn:
        today = date.today().isoformat()
        row = conn.execute(
            """
            SELECT
                COUNT(*) AS total,
                COALESCE(SUM(CASE WHEN status='pending_payment' THEN 1 ELSE 0 END),0) AS pending_payment,
                COALESCE(SUM(CASE WHEN status='paid' THEN 1 ELSE 0 END),0) AS paid,
                COALESCE(SUM(CASE WHEN status='preparing' THEN 1 ELSE 0 END),0) AS preparing,
                COALESCE(SUM(CASE WHEN status='ready' THEN 1 ELSE 0 END),0) AS ready,
                COALESCE(SUM(CASE WHEN status IN ('paid','preparing','ready')
                    AND date(created_at)=? THEN total ELSE 0 END),0) AS today_revenue,
                COALESCE(SUM(CASE WHEN date(created_at)=? THEN 1 ELSE 0 END),0) AS today_count
            FROM customer_orders
            """,
            (today, today),
        ).fetchone()
        open_support = conn.execute(
            "SELECT COUNT(*) AS c FROM support_sessions WHERE status='open'"
        ).fetchone()["c"]
    return {
        "total": row["total"],
        "pending_payment": row["pending_payment"],
        "paid": row["paid"],
        "preparing": row["preparing"],
        "ready": row["ready"],
        "today_revenue": round(float(row["today_revenue"]), 2),
        "today_count": row["today_count"],
        "open_support": open_support,
    }


def get_support_session(
    session_id: int, conn: sqlite3.Connection | None = None
) -> dict[str, Any]:
    own = conn is None
    if own:
        conn = get_conn()
    try:
        row = conn.execute(
            "SELECT * FROM support_sessions WHERE id = ?", (session_id,)
        ).fetchone()
        if not row:
            raise ValueError("找不到支援對話")
        messages = conn.execute(
            """
            SELECT * FROM support_messages
            WHERE session_id = ? ORDER BY id ASC
            """,
            (session_id,),
        ).fetchall()
        session = dict(row)
        session["messages"] = [dict(m) for m in messages]
        return session
    finally:
        if own:
            conn.close()


def create_support_session(payload: dict[str, Any]) -> dict[str, Any]:
    customer_name = str(payload.get("customer_name") or "").strip() or "顧客"
    preferred_mode = str(payload.get("preferred_mode") or "text").strip()
    if preferred_mode not in ("text", "voice", "either"):
        preferred_mode = "text"
    subject = str(payload.get("subject") or "").strip() or "需要店長協助"
    order_id = payload.get("order_id")
    initial_message = str(payload.get("message") or "").strip()
    mode = str(payload.get("mode") or preferred_mode).strip()
    if mode not in ("text", "voice"):
        mode = "text"
    now = datetime.now().isoformat(timespec="seconds")

    with get_conn() as conn:
        if order_id is not None:
            exists = conn.execute(
                "SELECT id FROM customer_orders WHERE id = ?", (int(order_id),)
            ).fetchone()
            if not exists:
                raise ValueError("關聯訂單不存在")
            order_id = int(order_id)
        else:
            order_id = None

        code = _next_session_code(conn)
        cur = conn.execute(
            """
            INSERT INTO support_sessions (
                session_code, customer_name, order_id, status,
                preferred_mode, subject, created_at, updated_at, closed_at
            ) VALUES (?, ?, ?, 'open', ?, ?, ?, ?, NULL)
            """,
            (code, customer_name, order_id, preferred_mode, subject, now, now),
        )
        session_id = int(cur.lastrowid)

        if initial_message:
            conn.execute(
                """
                INSERT INTO support_messages (session_id, sender, mode, content, created_at)
                VALUES (?, 'customer', ?, ?, ?)
                """,
                (session_id, mode, initial_message, now),
            )
        else:
            # 預設開場訊息
            conn.execute(
                """
                INSERT INTO support_messages (session_id, sender, mode, content, created_at)
                VALUES (?, 'system', 'text', ?, ?)
                """,
                (
                    session_id,
                    f"已為 {customer_name} 開啟支援。偏好：{preferred_mode}。店長稍後會以文字或語音協助。",
                    now,
                ),
            )
        conn.commit()
        return get_support_session(session_id, conn)


def add_support_message(
    session_id: int, sender: str, content: str, mode: str = "text"
) -> dict[str, Any]:
    content = str(content or "").strip()
    if not content:
        raise ValueError("訊息不可為空")
    if sender not in ("customer", "manager", "system"):
        raise ValueError("sender 必須為 customer / manager / system")
    if mode not in ("text", "voice"):
        mode = "text"
    now = datetime.now().isoformat(timespec="seconds")

    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM support_sessions WHERE id = ?", (session_id,)
        ).fetchone()
        if not row:
            raise ValueError("找不到支援對話")
        if row["status"] == "closed" and sender != "system":
            raise ValueError("此支援對話已關閉")
        conn.execute(
            """
            INSERT INTO support_messages (session_id, sender, mode, content, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (session_id, sender, mode, content, now),
        )
        conn.execute(
            "UPDATE support_sessions SET updated_at=? WHERE id=?",
            (now, session_id),
        )
        conn.commit()
        return get_support_session(session_id, conn)


def list_support_sessions(
    status: str | None = "open", limit: int = 50
) -> list[dict[str, Any]]:
    query = "SELECT * FROM support_sessions WHERE 1=1"
    params: list[Any] = []
    if status:
        query += " AND status = ?"
        params.append(status)
    query += " ORDER BY updated_at DESC, id DESC LIMIT ?"
    params.append(limit)
    with get_conn() as conn:
        rows = conn.execute(query, params).fetchall()
        result = []
        for r in rows:
            session = dict(r)
            last = conn.execute(
                """
                SELECT content, sender, mode, created_at FROM support_messages
                WHERE session_id = ? ORDER BY id DESC LIMIT 1
                """,
                (session["id"],),
            ).fetchone()
            session["last_message"] = dict(last) if last else None
            msg_count = conn.execute(
                "SELECT COUNT(*) AS c FROM support_messages WHERE session_id = ?",
                (session["id"],),
            ).fetchone()["c"]
            session["message_count"] = msg_count
            result.append(session)
    return result


def close_support_session(session_id: int) -> dict[str, Any]:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT id FROM support_sessions WHERE id = ?", (session_id,)
        ).fetchone()
        if not row:
            raise ValueError("找不到支援對話")
        now = datetime.now().isoformat(timespec="seconds")
        conn.execute(
            """
            UPDATE support_sessions
            SET status='closed', closed_at=?, updated_at=?
            WHERE id=?
            """,
            (now, now, session_id),
        )
        conn.execute(
            """
            INSERT INTO support_messages (session_id, sender, mode, content, created_at)
            VALUES (?, 'system', 'text', '支援對話已結束。感謝使用無障礙服務。', ?)
            """,
            (session_id, now),
        )
        conn.commit()
        return get_support_session(session_id, conn)


# ---------- 紅綠燈排單（認知減負 · 員工平板）----------

# 全自動咖啡機按鍵對照：員工只需按數字鍵，不必記食譜
MACHINE_BUTTON_MAP: dict[str, dict[str, Any]] = {
    "Americano": {"button": 1, "label": "1", "hint": "按 1 號鍵"},
    "Latte": {"button": 2, "label": "2", "hint": "按 2 號鍵"},
    "Cappuccino": {"button": 3, "label": "3", "hint": "按 3 號鍵"},
    "Espresso": {"button": 4, "label": "4", "hint": "按 4 號鍵"},
    "Flat White": {"button": 5, "label": "5", "hint": "按 5 號鍵"},
    "Mocha": {"button": 6, "label": "6", "hint": "按 6 號鍵"},
    "Cold Brew": {"button": 7, "label": "7", "hint": "按 7 號鍵"},
    "Tea Latte": {"button": 8, "label": "8", "hint": "按 8 號鍵"},
    "Matcha Latte": {"button": 9, "label": "9", "hint": "按 9 號鍵"},
}

# 僅影響「第 1 杯」是否標成紅（立刻做）；黃／綠由佇列順位決定
# （舊邏輯用等候時間把「每一杯」都上色，超過門檻會整批變紅）
LIGHT_RED_WAIT_SEC = 8 * 60  # 第 1 名且等 ≥ 8 分鐘 → 紅
LIGHT_YELLOW_SLOTS = 3  # 第 2～4 名 → 黃（接著做）


def machine_for_product(product_name: str) -> dict[str, Any]:
    name = (product_name or "").strip()
    if name in MACHINE_BUTTON_MAP:
        m = MACHINE_BUTTON_MAP[name]
        return {
            "button": m["button"],
            "label": m["label"],
            "hint": m["hint"],
            "product_name": name,
        }
    # 未知品項：顯示名稱，仍給固定提示
    return {
        "button": 0,
        "label": "?",
        "hint": f"請店長協助：{name}",
        "product_name": name,
    }


def _parse_iso(ts: str | None) -> datetime | None:
    if not ts:
        return None
    try:
        return datetime.fromisoformat(ts)
    except ValueError:
        return None


def build_traffic_light_queue(limit: int = 24) -> dict[str, Any]:
    """
    AI 背景排程：依等候時間、無障礙優先、杯數，將待做訂單拆成「單杯任務」，
    並標上紅／黃／綠，供員工平板只跟顏色與按鍵操作。
    """
    orders = list_customer_orders(active_only=True, limit=80)
    now = datetime.now()
    raw_tasks: list[dict[str, Any]] = []

    for order in orders:
        status = order.get("status")
        if status not in ("paid", "preparing"):
            continue
        paid_at = _parse_iso(order.get("paid_at")) or _parse_iso(
            order.get("created_at")
        )
        wait_sec = int((now - paid_at).total_seconds()) if paid_at else 0
        a11y = bool(str(order.get("accessibility_needs") or "").strip())
        cups_done = int(order.get("cups_done") or 0)
        total_cups = int(order.get("cups") or 0)
        if total_cups <= 0:
            total_cups = sum(int(i.get("quantity") or 0) for i in order.get("items") or [])

        # 展開為單杯，並跳過已完成杯數
        cup_index = 0
        for item in order.get("items") or []:
            qty = int(item.get("quantity") or 0)
            pname = item.get("product_name") or ""
            machine = machine_for_product(pname)
            for _ in range(qty):
                cup_index += 1
                if cup_index <= cups_done:
                    continue
                # 優先分數：等候愈久愈高；無障礙加權；已開始製作略優先
                score = float(wait_sec)
                if a11y:
                    score += 300
                if status == "preparing":
                    score += 60
                # 同單內靠前的杯略優先
                score += max(0, 20 - cup_index)
                raw_tasks.append(
                    {
                        "task_id": f"{order['id']}-{cup_index}",
                        "order_id": order["id"],
                        "order_no": order.get("order_no"),
                        "customer_name": order.get("customer_name") or "顧客",
                        "product_name": pname,
                        "cup_index": cup_index,
                        "total_cups": total_cups,
                        "cups_done": cups_done,
                        "wait_sec": wait_sec,
                        "wait_min": round(wait_sec / 60, 1),
                        "accessibility_needs": order.get("accessibility_needs") or "",
                        "notes": order.get("notes") or "",
                        "status": status,
                        "machine_button": machine["button"],
                        "machine_label": machine["label"],
                        "machine_hint": machine["hint"],
                        "instruction": f"{machine['hint']} · 做 1 杯 {pname}",
                        "score": score,
                    }
                )

    raw_tasks.sort(key=lambda t: (-t["score"], t["order_id"], t["cup_index"]))

    # 顏色 = 佇列順位（員工好懂），不是「每杯各自看時鐘」
    # AI 已用 score 排好誰先誰後；顏色只告訴員工：現在／接著／稍後
    for rank, t in enumerate(raw_tasks):
        t["rank"] = rank + 1
        overdue = t["wait_sec"] >= LIGHT_RED_WAIT_SEC
        a11y_boost = bool(t.get("accessibility_needs"))

        if rank == 0:
            # 第 1 名：正常＝綠「現在做」；等太久或無障礙優先＝紅「立刻做」
            if overdue or a11y_boost:
                t["light"] = "red"
                t["light_label"] = "立刻做"
                t["light_emoji"] = "🔴"
            else:
                t["light"] = "green"
                t["light_label"] = "現在做"
                t["light_emoji"] = "🟢"
        elif rank <= LIGHT_YELLOW_SLOTS:
            t["light"] = "yellow"
            t["light_label"] = "接著做"
            t["light_emoji"] = "🟡"
        else:
            t["light"] = "green"
            t["light_label"] = "排隊中"
            t["light_emoji"] = "🟢"

        if overdue and rank > 0:
            t["overdue"] = True  # 可選提示，但不把整批刷成紅

    tasks = raw_tasks[:limit]
    counts = {
        "red": sum(1 for t in raw_tasks if t["light"] == "red"),
        "yellow": sum(1 for t in raw_tasks if t["light"] == "yellow"),
        "green": sum(1 for t in raw_tasks if t["light"] == "green"),
        "total_pending_cups": len(raw_tasks),
        "orders_in_queue": len({t["order_id"] for t in raw_tasks}),
    }
    focus = tasks[0] if tasks else None
    return {
        "tasks": tasks,
        "focus": focus,
        "counts": counts,
        "legend": {
            "red": "立刻做（佇列第 1 且等太久／無障礙優先）",
            "yellow": "接著做（第 2～4 杯）",
            "green": "現在做（第 1 杯正常）／排隊中（更後面）",
        },
        "machine_map": [
            {"product": k, **v} for k, v in MACHINE_BUTTON_MAP.items()
        ],
        "generated_at": now.isoformat(timespec="seconds"),
        "cognitive_note": "只需看顏色與大數字按鍵，不必記食譜或自己排次序",
    }


def complete_staff_cup(order_id: int) -> dict[str, Any]:
    """
    員工平板「做完了」：完成該單下一杯。
    全部做完 → ready（可取餐）；否則 → preparing。
    """
    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM customer_orders WHERE id = ?", (order_id,)
        ).fetchone()
        if not row:
            raise ValueError("找不到訂單")
        if row["status"] not in ("paid", "preparing"):
            raise ValueError(f"訂單狀態「{row['status']}」無法標記完成杯數")

        total_cups = int(row["cups"] or 0)
        if total_cups <= 0:
            items = conn.execute(
                "SELECT SUM(quantity) AS q FROM customer_order_items WHERE order_id=?",
                (order_id,),
            ).fetchone()
            total_cups = int(items["q"] or 0)

        cups_done = int(row["cups_done"] or 0)
        if cups_done >= total_cups:
            raise ValueError("此單杯數已全部完成")

        cups_done += 1
        now = datetime.now().isoformat(timespec="seconds")
        if cups_done >= total_cups:
            new_status = "ready"
        else:
            new_status = "preparing"

        conn.execute(
            """
            UPDATE customer_orders
            SET cups_done=?, status=?, updated_at=?
            WHERE id=?
            """,
            (cups_done, new_status, now, order_id),
        )
        conn.commit()
        order = get_customer_order(order_id, conn)
        order["cups_done"] = cups_done
        order["just_completed_cup"] = True
        order["all_cups_done"] = cups_done >= total_cups
        return order


# ---------- WhatsApp AI 客訴屏障 ----------


def _next_whatsapp_ticket(conn: sqlite3.Connection) -> str:
    day_key = date.today().strftime("%Y%m%d")
    prefix = f"WA-{day_key}-"
    row = conn.execute(
        """
        SELECT ticket_no FROM whatsapp_complaints
        WHERE ticket_no LIKE ?
        ORDER BY ticket_no DESC LIMIT 1
        """,
        (prefix + "%",),
    ).fetchone()
    if not row:
        return f"{prefix}001"
    try:
        seq = int(row["ticket_no"].split("-")[-1]) + 1
    except ValueError:
        seq = 1
    return f"{prefix}{seq:03d}"


def get_whatsapp_complaint(
    complaint_id: int, conn: sqlite3.Connection | None = None
) -> dict[str, Any]:
    own = conn is None
    if own:
        conn = get_conn()
    try:
        row = conn.execute(
            "SELECT * FROM whatsapp_complaints WHERE id = ?", (complaint_id,)
        ).fetchone()
        if not row:
            raise ValueError("找不到 WhatsApp 客訴")
        msgs = conn.execute(
            """
            SELECT * FROM whatsapp_messages
            WHERE complaint_id = ? ORDER BY id ASC
            """,
            (complaint_id,),
        ).fetchall()
        c = dict(row)
        c["messages"] = [dict(m) for m in msgs]
        c["ai_handled"] = bool(c.get("ai_handled"))
        c["needs_manager"] = bool(c.get("needs_manager"))
        return c
    finally:
        if own:
            conn.close()


def create_whatsapp_complaint(payload: dict[str, Any]) -> dict[str, Any]:
    customer_name = str(payload.get("customer_name") or "").strip() or "顧客"
    customer_phone = str(payload.get("customer_phone") or "").strip()
    message = str(payload.get("message") or "").strip()
    if not message:
        raise ValueError("請輸入客訴內容")
    category = str(payload.get("category") or "general").strip() or "general"
    order_id = payload.get("order_id")
    order_no = str(payload.get("order_no") or "").strip()
    now = datetime.now().isoformat(timespec="seconds")

    with get_conn() as conn:
        if order_id is not None:
            o = conn.execute(
                "SELECT id, order_no FROM customer_orders WHERE id = ?",
                (int(order_id),),
            ).fetchone()
            if not o:
                raise ValueError("關聯訂單不存在")
            order_id = int(o["id"])
            order_no = o["order_no"] or order_no
        else:
            order_id = None

        ticket = _next_whatsapp_ticket(conn)
        cur = conn.execute(
            """
            INSERT INTO whatsapp_complaints (
                ticket_no, customer_name, customer_phone, order_id, order_no,
                category, severity, status, message, ai_reply, ai_handled,
                needs_manager, manager_note, created_at, updated_at, closed_at
            ) VALUES (?, ?, ?, ?, ?, ?, 'medium', 'open', ?, '', 0, 0, '', ?, ?, NULL)
            """,
            (
                ticket,
                customer_name,
                customer_phone,
                order_id,
                order_no,
                category,
                message,
                now,
                now,
            ),
        )
        cid = int(cur.lastrowid)
        conn.execute(
            """
            INSERT INTO whatsapp_messages (complaint_id, sender, content, created_at)
            VALUES (?, 'customer', ?, ?)
            """,
            (cid, message, now),
        )
        conn.commit()
        return get_whatsapp_complaint(cid, conn)


def apply_whatsapp_ai_reply(
    complaint_id: int,
    ai_reply: str,
    severity: str = "medium",
    category: str | None = None,
    needs_manager: bool = False,
) -> dict[str, Any]:
    ai_reply = str(ai_reply or "").strip()
    if not ai_reply:
        raise ValueError("AI 回覆不可為空")
    if severity not in ("low", "medium", "high", "critical"):
        severity = "medium"
    now = datetime.now().isoformat(timespec="seconds")
    with get_conn() as conn:
        row = conn.execute(
            "SELECT id FROM whatsapp_complaints WHERE id = ?", (complaint_id,)
        ).fetchone()
        if not row:
            raise ValueError("找不到 WhatsApp 客訴")
        fields = [
            "ai_reply=?",
            "ai_handled=1",
            "severity=?",
            "needs_manager=?",
            "status=?",
            "updated_at=?",
        ]
        status = "escalated" if needs_manager else "ai_replied"
        params: list[Any] = [
            ai_reply,
            severity,
            1 if needs_manager else 0,
            status,
            now,
        ]
        if category:
            fields.append("category=?")
            params.append(category)
        params.append(complaint_id)
        conn.execute(
            f"UPDATE whatsapp_complaints SET {', '.join(fields)} WHERE id=?",
            params,
        )
        conn.execute(
            """
            INSERT INTO whatsapp_messages (complaint_id, sender, content, created_at)
            VALUES (?, 'ai', ?, ?)
            """,
            (complaint_id, ai_reply, now),
        )
        conn.commit()
        return get_whatsapp_complaint(complaint_id, conn)


def list_whatsapp_complaints(
    status: str | None = None, limit: int = 50
) -> list[dict[str, Any]]:
    query = "SELECT * FROM whatsapp_complaints WHERE 1=1"
    params: list[Any] = []
    if status:
        query += " AND status = ?"
        params.append(status)
    query += " ORDER BY created_at DESC, id DESC LIMIT ?"
    params.append(limit)
    with get_conn() as conn:
        rows = conn.execute(query, params).fetchall()
        result = []
        for r in rows:
            c = dict(r)
            c["ai_handled"] = bool(c.get("ai_handled"))
            c["needs_manager"] = bool(c.get("needs_manager"))
            last = conn.execute(
                """
                SELECT content, sender, created_at FROM whatsapp_messages
                WHERE complaint_id = ? ORDER BY id DESC LIMIT 1
                """,
                (c["id"],),
            ).fetchone()
            c["last_message"] = dict(last) if last else None
            result.append(c)
    return result


def add_whatsapp_message(
    complaint_id: int, sender: str, content: str
) -> dict[str, Any]:
    content = str(content or "").strip()
    if not content:
        raise ValueError("訊息不可為空")
    if sender not in ("customer", "ai", "manager", "system"):
        raise ValueError("無效發送者")
    now = datetime.now().isoformat(timespec="seconds")
    with get_conn() as conn:
        row = conn.execute(
            "SELECT id, status FROM whatsapp_complaints WHERE id = ?",
            (complaint_id,),
        ).fetchone()
        if not row:
            raise ValueError("找不到 WhatsApp 客訴")
        conn.execute(
            """
            INSERT INTO whatsapp_messages (complaint_id, sender, content, created_at)
            VALUES (?, ?, ?, ?)
            """,
            (complaint_id, sender, content, now),
        )
        new_status = row["status"]
        if sender == "manager" and new_status == "escalated":
            new_status = "manager_replied"
        conn.execute(
            "UPDATE whatsapp_complaints SET updated_at=?, status=? WHERE id=?",
            (now, new_status, complaint_id),
        )
        conn.commit()
        return get_whatsapp_complaint(complaint_id, conn)


def close_whatsapp_complaint(
    complaint_id: int, manager_note: str = ""
) -> dict[str, Any]:
    now = datetime.now().isoformat(timespec="seconds")
    with get_conn() as conn:
        row = conn.execute(
            "SELECT id FROM whatsapp_complaints WHERE id = ?", (complaint_id,)
        ).fetchone()
        if not row:
            raise ValueError("找不到 WhatsApp 客訴")
        conn.execute(
            """
            UPDATE whatsapp_complaints
            SET status='closed', closed_at=?, updated_at=?, manager_note=?
            WHERE id=?
            """,
            (now, now, str(manager_note or "").strip(), complaint_id),
        )
        conn.execute(
            """
            INSERT INTO whatsapp_messages (complaint_id, sender, content, created_at)
            VALUES (?, 'system', ?, ?)
            """,
            (complaint_id, "此客訴已結案。員工無需面對現場衝突。", now),
        )
        conn.commit()
        return get_whatsapp_complaint(complaint_id, conn)


def whatsapp_complaint_stats() -> dict[str, Any]:
    with get_conn() as conn:
        today = date.today().isoformat()
        row = conn.execute(
            """
            SELECT
                COUNT(*) AS total,
                COALESCE(SUM(CASE WHEN status='open' THEN 1 ELSE 0 END),0) AS open_count,
                COALESCE(SUM(CASE WHEN status='ai_replied' THEN 1 ELSE 0 END),0) AS ai_replied,
                COALESCE(SUM(CASE WHEN status='escalated' THEN 1 ELSE 0 END),0) AS escalated,
                COALESCE(SUM(CASE WHEN ai_handled=1 THEN 1 ELSE 0 END),0) AS ai_handled,
                COALESCE(SUM(CASE WHEN date(created_at)=? THEN 1 ELSE 0 END),0) AS today_count
            FROM whatsapp_complaints
            """,
            (today,),
        ).fetchone()
    return {
        "total": row["total"],
        "open": row["open_count"],
        "ai_replied": row["ai_replied"],
        "escalated": row["escalated"],
        "ai_handled": row["ai_handled"],
        "today_count": row["today_count"],
        "barrier_note": "所有客訴由 WhatsApp AI 處理，阻絕現場突發社交衝突",
    }
