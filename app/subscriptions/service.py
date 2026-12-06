"""Manual subscription lifecycle for LE WALLET VIP (no payment processing)."""
from __future__ import annotations

import sqlite3
import re
from datetime import datetime, timedelta, timezone
from enum import StrEnum
from pathlib import Path
from typing import Callable


class SubscriptionStatus(StrEnum):
    PENDING_PAYMENT = "pending_payment"
    PENDING_REVIEW = "pending_review"
    ACTIVE = "active"
    EXPIRED = "expired"
    CANCELLED = "cancelled"
    REFUNDED = "refunded"


PAYMENT_METHODS = {"card", "crypto"}


def _iso(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat(timespec="seconds")


class SubscriptionService:
    def __init__(self, database_path: str | Path, clock: Callable[[], datetime] | None = None):
        self.database_path = str(database_path)
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        Path(self.database_path).parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as con:
            con.executescript("""
                CREATE TABLE IF NOT EXISTS vip_subscriptions (
                    telegram_user_id INTEGER PRIMARY KEY,
                    username TEXT,
                    status TEXT NOT NULL CHECK(status IN
                      ('pending_payment','pending_review','active','expired','cancelled','refunded')),
                    starts_at TEXT,
                    expires_at TEXT,
                    access_revoked_at TEXT,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS vip_payments (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    telegram_user_id INTEGER NOT NULL REFERENCES vip_subscriptions(telegram_user_id),
                    method TEXT NOT NULL CHECK(method IN ('card','crypto')),
                    reference TEXT NOT NULL,
                    status TEXT NOT NULL CHECK(status IN ('pending_review','approved','rejected','refunded')),
                    recorded_by INTEGER NOT NULL,
                    reviewed_by INTEGER,
                    created_at TEXT NOT NULL,
                    reviewed_at TEXT,
                    UNIQUE(method, reference)
                );
                CREATE TABLE IF NOT EXISTS vip_audit (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    telegram_user_id INTEGER NOT NULL,
                    actor_id INTEGER,
                    action TEXT NOT NULL,
                    details TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_vip_subscriptions_expiry
                  ON vip_subscriptions(status, expires_at);
                CREATE INDEX IF NOT EXISTS idx_vip_payments_user
                  ON vip_payments(telegram_user_id, status);
            """)
            columns = {row["name"] for row in con.execute("PRAGMA table_info(vip_subscriptions)")}
            if "access_revoked_at" not in columns:
                con.execute("ALTER TABLE vip_subscriptions ADD COLUMN access_revoked_at TEXT")

    def connect(self) -> sqlite3.Connection:
        con = sqlite3.connect(self.database_path)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA foreign_keys = ON")
        return con

    def _audit(self, con, user_id, actor_id, action, details=""):
        con.execute("INSERT INTO vip_audit(telegram_user_id,actor_id,action,details,created_at) VALUES(?,?,?,?,?)",
                    (user_id, actor_id, action, details, _iso(self.clock())))

    def ensure_member(self, user_id: int, username: str | None = None) -> str:
        now = _iso(self.clock())
        with self.connect() as con:
            row = con.execute("SELECT status FROM vip_subscriptions WHERE telegram_user_id=?", (user_id,)).fetchone()
            if row:
                if username:
                    con.execute("UPDATE vip_subscriptions SET username=?,updated_at=? WHERE telegram_user_id=?",
                                (username, now, user_id))
                return row["status"]
            con.execute("INSERT INTO vip_subscriptions(telegram_user_id,username,status,updated_at) VALUES(?,?,?,?)",
                        (user_id, username, SubscriptionStatus.PENDING_PAYMENT, now))
            self._audit(con, user_id, None, "subscription_created", "pending_payment")
            return SubscriptionStatus.PENDING_PAYMENT

    def record_payment(self, user_id: int, method: str, reference: str, admin_id: int) -> None:
        method, reference = method.lower().strip(), reference.strip()
        if method not in PAYMENT_METHODS:
            raise ValueError("method must be card or crypto")
        if not reference or len(reference) > 160 or any(ord(c) < 32 for c in reference):
            raise ValueError("reference must contain 1–160 printable characters")
        if re.search(r"(?i)private\s*key|seed\s*phrase|recovery\s*phrase|secret\s*key", reference):
            raise ValueError("sensitive card or wallet credentials are not accepted")
        if re.fullmatch(r"\d{12,19}", reference) or re.fullmatch(r"[0-9a-fA-F]{64}", reference):
            raise ValueError("provide a receipt or transaction reference, never a card number or raw key")
        self.ensure_member(user_id)
        now = _iso(self.clock())
        with self.connect() as con:
            pending = con.execute("SELECT 1 FROM vip_payments WHERE telegram_user_id=? AND status='pending_review' LIMIT 1", (user_id,)).fetchone()
            if pending:
                raise ValueError("a payment is already awaiting review for this Telegram user")
            con.execute("INSERT INTO vip_payments(telegram_user_id,method,reference,status,recorded_by,created_at) VALUES(?,?,?,?,?,?)",
                        (user_id, method, reference, "pending_review", admin_id, now))
            member = con.execute("SELECT status,expires_at FROM vip_subscriptions WHERE telegram_user_id=?", (user_id,)).fetchone()
            if not (member["status"] == "active" and member["expires_at"] and datetime.fromisoformat(member["expires_at"]) > self.clock()):
                con.execute("UPDATE vip_subscriptions SET status='pending_review',updated_at=? WHERE telegram_user_id=?",
                            (now, user_id))
            self._audit(con, user_id, admin_id, "payment_recorded_for_manual_review", f"{method}:{reference}")

    def approve_payment(self, user_id: int, admin_id: int) -> datetime:
        now_dt = self.clock()
        now = _iso(now_dt)
        with self.connect() as con:
            payment = con.execute("SELECT id,method,reference FROM vip_payments WHERE telegram_user_id=? AND status='pending_review' ORDER BY id DESC LIMIT 1",
                                  (user_id,)).fetchone()
            if not payment:
                raise ValueError("no payment awaiting review for this Telegram user")
            current = con.execute("SELECT status,expires_at FROM vip_subscriptions WHERE telegram_user_id=?", (user_id,)).fetchone()
            base = now_dt
            if current and current["expires_at"]:
                expiry = datetime.fromisoformat(current["expires_at"])
                if expiry > now_dt:
                    base = expiry
            end_dt = base + timedelta(days=30)
            con.execute("UPDATE vip_payments SET status='approved',reviewed_by=?,reviewed_at=? WHERE id=?",
                        (admin_id, now, payment["id"]))
            con.execute("UPDATE vip_payments SET status='rejected',reviewed_by=?,reviewed_at=? WHERE telegram_user_id=? AND status='pending_review' AND id<>?",
                        (admin_id, now, user_id, payment["id"]))
            con.execute("UPDATE vip_subscriptions SET status='active',starts_at=COALESCE(starts_at,?),expires_at=?,access_revoked_at=NULL,updated_at=? WHERE telegram_user_id=?",
                        (now, _iso(end_dt), now, user_id))
            self._audit(con, user_id, admin_id, "payment_manually_approved", f"{payment['method']}:{payment['reference']}; expires={_iso(end_dt)}")
            return end_dt

    def request_renewal(self, user_id: int) -> str:
        now = _iso(self.clock())
        with self.connect() as con:
            row = con.execute("SELECT status FROM vip_subscriptions WHERE telegram_user_id=?", (user_id,)).fetchone()
            if not row:
                con.execute("INSERT INTO vip_subscriptions(telegram_user_id,status,updated_at) VALUES(?,?,?)",
                            (user_id, "pending_payment", now))
            elif row["status"] != "active":
                con.execute("UPDATE vip_subscriptions SET status='pending_payment',updated_at=? WHERE telegram_user_id=?",
                            (now, user_id))
            self._audit(con, user_id, user_id, "renewal_requested")
            return self.get_subscription(user_id)["status"]

    def end_subscription(self, user_id: int, admin_id: int, status: str) -> None:
        if status not in {"cancelled", "refunded"}:
            raise ValueError("status must be cancelled or refunded")
        now = _iso(self.clock())
        with self.connect() as con:
            row = con.execute("SELECT telegram_user_id FROM vip_subscriptions WHERE telegram_user_id=?", (user_id,)).fetchone()
            if not row:
                raise ValueError("unknown Telegram user")
            con.execute("UPDATE vip_subscriptions SET status=?,updated_at=? WHERE telegram_user_id=?", (status, now, user_id))
            con.execute("UPDATE vip_payments SET status='rejected',reviewed_by=?,reviewed_at=? WHERE telegram_user_id=? AND status='pending_review'",
                        (admin_id, now, user_id))
            if status == "refunded":
                con.execute("UPDATE vip_payments SET status='refunded',reviewed_by=?,reviewed_at=? WHERE telegram_user_id=? AND status='approved'",
                            (admin_id, now, user_id))
            self._audit(con, user_id, admin_id, f"subscription_{status}")

    def get_subscription(self, user_id: int):
        with self.connect() as con:
            row = con.execute("SELECT * FROM vip_subscriptions WHERE telegram_user_id=?", (user_id,)).fetchone()
            return dict(row) if row else None

    def is_active(self, user_id: int) -> bool:
        row = self.get_subscription(user_id)
        return bool(row and row["status"] == "active" and row["expires_at"] and
                    datetime.fromisoformat(row["expires_at"]) > self.clock())

    def expire_due(self) -> list[int]:
        now = _iso(self.clock())
        with self.connect() as con:
            rows = con.execute("SELECT telegram_user_id FROM vip_subscriptions WHERE status='active' AND expires_at<=?", (now,)).fetchall()
            ids = [row["telegram_user_id"] for row in rows]
            for user_id in ids:
                con.execute("UPDATE vip_subscriptions SET status='expired',updated_at=? WHERE telegram_user_id=?", (now, user_id))
                self._audit(con, user_id, None, "subscription_expired")
            return ids

    def pending_revocations(self) -> list[int]:
        with self.connect() as con:
            rows = con.execute("SELECT telegram_user_id FROM vip_subscriptions WHERE status IN ('expired','cancelled','refunded') AND access_revoked_at IS NULL").fetchall()
            return [row["telegram_user_id"] for row in rows]

    def mark_access_revoked(self, user_id: int) -> None:
        with self.connect() as con:
            con.execute("UPDATE vip_subscriptions SET access_revoked_at=? WHERE telegram_user_id=?",
                        (_iso(self.clock()), user_id))
            self._audit(con, user_id, None, "telegram_access_revoked")

    def due_reminders(self, within_days: int = 3) -> list[dict]:
        now = self.clock()
        limit = _iso(now + timedelta(days=within_days))
        with self.connect() as con:
            rows = con.execute("""SELECT s.telegram_user_id,s.expires_at FROM vip_subscriptions s
                WHERE s.status='active' AND s.expires_at>? AND s.expires_at<=?
                AND NOT EXISTS (SELECT 1 FROM vip_audit a WHERE a.telegram_user_id=s.telegram_user_id
                    AND a.action='renewal_reminder_sent' AND a.details=? ) ORDER BY s.expires_at""",
                               (_iso(now), limit, now.date().isoformat())).fetchall()
            return [dict(row) for row in rows]

    def mark_reminder_sent(self, user_id: int) -> None:
        now = self.clock()
        with self.connect() as con:
            self._audit(con, user_id, None, "renewal_reminder_sent", now.date().isoformat())

    def audit_action(self, user_id: int, action: str, details: str = "") -> None:
        with self.connect() as con:
            self._audit(con, user_id, None, action, details)

    def audit_log(self, user_id: int) -> list[dict]:
        with self.connect() as con:
            return [dict(row) for row in con.execute("SELECT * FROM vip_audit WHERE telegram_user_id=? ORDER BY id", (user_id,))]
