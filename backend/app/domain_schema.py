"""
POS / Middleware / Orchestration tables — AIC-ARCH-001 logical model (SQLite).
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any

from app.database import get_conn
from app import domain as D


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _uid(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:12]}"


def init_domain_tables(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS task_cards (
            id TEXT PRIMARY KEY,
            order_id INTEGER,
            order_item_id INTEGER,
            job_id TEXT,
            card_type TEXT NOT NULL,
            title TEXT NOT NULL,
            steps_json TEXT NOT NULL DEFAULT '[]',
            priority_color TEXT NOT NULL DEFAULT 'green',
            assignee_role TEXT DEFAULT 'staff',
            status TEXT NOT NULL DEFAULT 'open',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS machine_jobs (
            id TEXT PRIMARY KEY,
            order_id INTEGER,
            order_item_id INTEGER,
            recipe_id TEXT NOT NULL,
            priority INTEGER NOT NULL DEFAULT 100,
            payload_json TEXT NOT NULL DEFAULT '{}',
            status TEXT NOT NULL DEFAULT 'queued',
            error_code TEXT,
            idempotency_key TEXT NOT NULL UNIQUE,
            started_at TEXT,
            finished_at TEXT,
            created_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS event_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            event_type TEXT NOT NULL,
            ref_type TEXT,
            ref_id TEXT,
            payload_json TEXT DEFAULT '{}',
            created_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS workflow_runs (
            id TEXT PRIMARY KEY,
            order_id INTEGER NOT NULL,
            order_item_id INTEGER,
            workflow_key TEXT NOT NULL,
            current_node TEXT NOT NULL,
            status TEXT NOT NULL,
            context_json TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS idempotency_keys (
            key TEXT PRIMARY KEY,
            result_json TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS queue_control (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            held INTEGER NOT NULL DEFAULT 0,
            reason TEXT DEFAULT '',
            updated_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        INSERT OR IGNORE INTO queue_control (id, held, reason, updated_at)
        VALUES (1, 0, '', ?)
        """,
        (_now(),),
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_machine_jobs_status ON machine_jobs(status)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_task_cards_status ON task_cards(status)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_workflow_runs_order ON workflow_runs(order_id)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_jobs_dispatch ON machine_jobs(status, priority, created_at)"
    )
    # AIC-MW-001 extra job columns (idempotent ALTER)
    job_cols = [r[1] for r in conn.execute("PRAGMA table_info(machine_jobs)").fetchall()]
    for col, spec in (
        ("store_id", "TEXT"),
        ("vendor_code", "TEXT"),
        ("attempt_count", "INTEGER DEFAULT 0"),
        ("machine_id", "TEXT"),
        ("updated_at", "TEXT"),
    ):
        if col not in job_cols:
            conn.execute(f"ALTER TABLE machine_jobs ADD COLUMN {col} {spec}")
    qc_cols = [r[1] for r in conn.execute("PRAGMA table_info(queue_control)").fetchall()]
    if "error_streak" not in qc_cols:
        conn.execute("ALTER TABLE queue_control ADD COLUMN error_streak INTEGER NOT NULL DEFAULT 0")
    # recipe_id on products (ARCH)
    cols = [r[1] for r in conn.execute("PRAGMA table_info(products)").fetchall()]
    if "recipe_id" not in cols:
        conn.execute("ALTER TABLE products ADD COLUMN recipe_id TEXT")
    # line_status on customer_order_items
    cols = [
        r[1] for r in conn.execute("PRAGMA table_info(customer_order_items)").fetchall()
    ]
    if "line_status" not in cols:
        conn.execute(
            "ALTER TABLE customer_order_items ADD COLUMN line_status TEXT DEFAULT 'pending'"
        )
    if "recipe_id" not in cols:
        conn.execute("ALTER TABLE customer_order_items ADD COLUMN recipe_id TEXT")
    # store_id / channel / idempotency on customer_orders
    cols = [r[1] for r in conn.execute("PRAGMA table_info(customer_orders)").fetchall()]
    for col, default in [
        ("store_id", f"TEXT DEFAULT '{D.DEFAULT_STORE_ID}'"),
        ("channel", "TEXT DEFAULT 'qr_web'"),
        ("idempotency_key", "TEXT"),
    ]:
        if col not in cols:
            conn.execute(f"ALTER TABLE customer_orders ADD COLUMN {col} {default}")


def append_event(
    event_type: str,
    ref_type: str | None = None,
    ref_id: str | None = None,
    payload: dict[str, Any] | None = None,
    conn: sqlite3.Connection | None = None,
) -> None:
    own = conn is None
    if own:
        conn = get_conn()
    try:
        conn.execute(
            """
            INSERT INTO event_log (event_type, ref_type, ref_id, payload_json, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                event_type,
                ref_type,
                str(ref_id) if ref_id is not None else None,
                json.dumps(payload or {}, ensure_ascii=False),
                _now(),
            ),
        )
        if own:
            conn.commit()
    finally:
        if own:
            conn.close()


def idempotency_get(key: str) -> dict[str, Any] | None:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT result_json FROM idempotency_keys WHERE key = ?", (key,)
        ).fetchone()
    if not row:
        return None
    return json.loads(row["result_json"])


def idempotency_put(key: str, result: dict[str, Any]) -> None:
    with get_conn() as conn:
        conn.execute(
            """
            INSERT OR REPLACE INTO idempotency_keys (key, result_json, created_at)
            VALUES (?, ?, ?)
            """,
            (key, json.dumps(result, ensure_ascii=False), _now()),
        )
        conn.commit()


def create_task_card(
    *,
    order_id: int | None,
    order_item_id: int | None,
    job_id: str | None,
    card_type: str,
    title: str,
    steps: list[str],
    priority_color: str = D.COLOR_YELLOW,
    assignee_role: str = "staff",
) -> dict[str, Any]:
    tid = _uid("TASK")
    now = _now()
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO task_cards
            (id, order_id, order_item_id, job_id, card_type, title, steps_json,
             priority_color, assignee_role, status, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                tid,
                order_id,
                order_item_id,
                job_id,
                card_type,
                title,
                json.dumps(steps, ensure_ascii=False),
                priority_color,
                assignee_role,
                D.CARD_OPEN,
                now,
                now,
            ),
        )
        conn.commit()
    append_event(D.EVT_TASK_CREATED, "task", tid, {"title": title, "order_id": order_id})
    return get_task_card(tid)


def get_task_card(task_id: str) -> dict[str, Any]:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM task_cards WHERE id = ?", (task_id,)
        ).fetchone()
    if not row:
        raise ValueError("找不到任務卡")
    d = dict(row)
    d["steps"] = json.loads(d.pop("steps_json") or "[]")
    return d


def list_open_task_cards(limit: int = 50) -> list[dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT * FROM task_cards
            WHERE status IN ('open', 'doing')
            ORDER BY
              CASE priority_color WHEN 'red' THEN 0 WHEN 'yellow' THEN 1 ELSE 2 END,
              created_at ASC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["steps"] = json.loads(d.pop("steps_json") or "[]")
        out.append(d)
    return out


def complete_task_card(task_id: str) -> dict[str, Any]:
    now = _now()
    with get_conn() as conn:
        conn.execute(
            "UPDATE task_cards SET status=?, updated_at=? WHERE id=?",
            (D.CARD_DONE, now, task_id),
        )
        conn.commit()
    append_event(D.EVT_TASK_COMPLETED, "task", task_id, {})
    return get_task_card(task_id)


def create_machine_job(
    *,
    order_id: int,
    order_item_id: int,
    recipe_id: str,
    payload: dict[str, Any],
    priority: int = 100,
    idempotency_key: str,
) -> dict[str, Any]:
    jid = _uid("JOB")
    now = _now()
    with get_conn() as conn:
        try:
            conn.execute(
                """
                INSERT INTO machine_jobs
                (id, order_id, order_item_id, recipe_id, priority, payload_json,
                 status, idempotency_key, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    jid,
                    order_id,
                    order_item_id,
                    recipe_id,
                    priority,
                    json.dumps(payload, ensure_ascii=False),
                    D.JOB_QUEUED,
                    idempotency_key,
                    now,
                ),
            )
            conn.commit()
        except sqlite3.IntegrityError:
            row = conn.execute(
                "SELECT * FROM machine_jobs WHERE idempotency_key = ?",
                (idempotency_key,),
            ).fetchone()
            return _job_dict(row)
    return get_machine_job(jid)


def get_machine_job(job_id: str) -> dict[str, Any]:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM machine_jobs WHERE id = ?", (job_id,)
        ).fetchone()
    if not row:
        raise ValueError("找不到 job")
    return _job_dict(row)


def _job_dict(row: sqlite3.Row) -> dict[str, Any]:
    d = dict(row)
    d["payload"] = json.loads(d.pop("payload_json") or "{}")
    return d


def list_jobs(status: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
    with get_conn() as conn:
        if status:
            rows = conn.execute(
                "SELECT * FROM machine_jobs WHERE status=? ORDER BY priority ASC, created_at ASC LIMIT ?",
                (status, limit),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM machine_jobs ORDER BY created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
    return [_job_dict(r) for r in rows]


def update_job_status(
    job_id: str,
    status: str,
    error_code: str | None = None,
    vendor_code: str | None = None,
) -> dict[str, Any]:
    now = _now()
    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM machine_jobs WHERE id = ?", (job_id,)
        ).fetchone()
        if not row:
            raise ValueError("找不到 job")
        current = row["status"]
        if current == status:
            return _job_dict(row)
        if not D.can_transition_job(current, status):
            append_event(
                D.EVT_WF_TRANSITION,
                "job",
                job_id,
                {
                    "ignored": True,
                    "from": current,
                    "to": status,
                    "error_code": D.MW_ILLEGAL_TRANSITION,
                },
                conn=conn,
            )
            if conn:
                conn.commit()
            return _job_dict(row)
        started = row["started_at"]
        finished = row["finished_at"]
        if status == D.JOB_STARTED and not started:
            started = now
        if status in D.JOB_TERMINAL:
            finished = now
        conn.execute(
            """
            UPDATE machine_jobs
            SET status=?, error_code=?, vendor_code=?, started_at=?, finished_at=?, updated_at=?
            WHERE id=?
            """,
            (status, error_code, vendor_code, started, finished, now, job_id),
        )
        # line status
        if row["order_item_id"]:
            line_status = {
                D.JOB_STARTED: D.LINE_BREWING,
                D.JOB_IN_PROGRESS: D.LINE_BREWING,
                D.JOB_COMPLETED: D.LINE_DONE,
                D.JOB_ERROR: D.LINE_ERROR,
                D.JOB_CANCELLED: D.LINE_CANCELLED,
            }.get(status)
            if line_status:
                conn.execute(
                    "UPDATE customer_order_items SET line_status=? WHERE id=?",
                    (line_status, row["order_item_id"]),
                )
        conn.commit()
    evt = {
        D.JOB_STARTED: D.EVT_JOB_STARTED,
        D.JOB_COMPLETED: D.EVT_JOB_COMPLETED,
        D.JOB_ERROR: D.EVT_JOB_ERROR,
    }.get(status, D.EVT_WF_TRANSITION)
    append_event(evt, "job", job_id, {"status": status, "error_code": error_code})
    return get_machine_job(job_id)


def create_workflow_run(
    order_id: int,
    workflow_key: str,
    current_node: str,
    order_item_id: int | None = None,
    context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    rid = _uid("RUN")
    now = _now()
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO workflow_runs
            (id, order_id, order_item_id, workflow_key, current_node, status, context_json, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                rid,
                order_id,
                order_item_id,
                workflow_key,
                current_node,
                D.RUN_RUNNING,
                json.dumps(context or {}, ensure_ascii=False),
                now,
                now,
            ),
        )
        conn.commit()
    return get_workflow_run(rid)


def get_workflow_run(run_id: str) -> dict[str, Any]:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM workflow_runs WHERE id = ?", (run_id,)
        ).fetchone()
    if not row:
        raise ValueError("找不到 workflow run")
    d = dict(row)
    d["context"] = json.loads(d.pop("context_json") or "{}")
    return d


def update_workflow_run(
    run_id: str,
    *,
    current_node: str | None = None,
    status: str | None = None,
    context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    run = get_workflow_run(run_id)
    now = _now()
    node = current_node or run["current_node"]
    st = status or run["status"]
    ctx = context if context is not None else run["context"]
    with get_conn() as conn:
        conn.execute(
            """
            UPDATE workflow_runs
            SET current_node=?, status=?, context_json=?, updated_at=?
            WHERE id=?
            """,
            (node, st, json.dumps(ctx, ensure_ascii=False), now, run_id),
        )
        conn.commit()
    append_event(
        D.EVT_WF_TRANSITION,
        "workflow",
        run_id,
        {"node": node, "status": st},
    )
    return get_workflow_run(run_id)


def list_workflow_runs(order_id: int | None = None, limit: int = 30) -> list[dict[str, Any]]:
    with get_conn() as conn:
        if order_id is not None:
            rows = conn.execute(
                "SELECT * FROM workflow_runs WHERE order_id=? ORDER BY created_at DESC LIMIT ?",
                (order_id, limit),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM workflow_runs ORDER BY created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["context"] = json.loads(d.pop("context_json") or "{}")
        out.append(d)
    return out


def queue_is_held() -> bool:
    with get_conn() as conn:
        row = conn.execute("SELECT held, reason FROM queue_control WHERE id=1").fetchone()
    return bool(row and row["held"])


def queue_error_streak() -> int:
    with get_conn() as conn:
        row = conn.execute("SELECT error_streak FROM queue_control WHERE id=1").fetchone()
    if not row:
        return 0
    try:
        return int(row["error_streak"] or 0)
    except (KeyError, IndexError, TypeError):
        return 0


def bump_error_streak() -> int:
    n = queue_error_streak() + 1
    with get_conn() as conn:
        conn.execute("UPDATE queue_control SET error_streak=? WHERE id=1", (n,))
        conn.commit()
    return n


def reset_error_streak() -> None:
    with get_conn() as conn:
        conn.execute("UPDATE queue_control SET error_streak=0 WHERE id=1")
        conn.commit()


def count_inflight_jobs() -> int:
    with get_conn() as conn:
        row = conn.execute(
            """
            SELECT COUNT(*) AS n FROM machine_jobs
            WHERE status IN (?, ?)
            """,
            (D.JOB_STARTED, D.JOB_IN_PROGRESS),
        ).fetchone()
    return int(row["n"] or 0) if row else 0


def claim_next_queued_job() -> dict[str, Any] | None:
    """Atomic queued → started (CAS). Returns None if empty or lost race."""
    now = _now()
    with get_conn() as conn:
        row = conn.execute(
            """
            SELECT id FROM machine_jobs
            WHERE status=?
            ORDER BY priority ASC, created_at ASC
            LIMIT 1
            """,
            (D.JOB_QUEUED,),
        ).fetchone()
        if not row:
            return None
        jid = row["id"]
        cur = conn.execute(
            """
            UPDATE machine_jobs
            SET status=?, started_at=COALESCE(started_at, ?), updated_at=?
            WHERE id=? AND status=?
            """,
            (D.JOB_STARTED, now, now, jid, D.JOB_QUEUED),
        )
        conn.commit()
        if cur.rowcount != 1:
            return None
    return get_machine_job(jid)


def set_queue_hold(held: bool, reason: str = "") -> dict[str, Any]:
    now = _now()
    with get_conn() as conn:
        conn.execute(
            "UPDATE queue_control SET held=?, reason=?, updated_at=? WHERE id=1",
            (1 if held else 0, reason, now),
        )
        conn.commit()
    append_event(
        D.EVT_QUEUE_HOLD if held else D.EVT_QUEUE_RESUME,
        "queue",
        "1",
        {"held": held, "reason": reason},
    )
    return {"held": held, "reason": reason, "updated_at": now}


def list_event_log(limit: int = 50) -> list[dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM event_log ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["payload"] = json.loads(d.pop("payload_json") or "{}")
        out.append(d)
    return out
