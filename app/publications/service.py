"""Manual pick records, truthful Telegram copy, and daily result summaries."""
from __future__ import annotations

import sqlite3
import hashlib
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo


SPORT_EMOJI = {
    "football": "⚽", "basketball": "🏀", "tennis": "🎾", "hockey": "🏒",
    "baseball": "⚾", "american football": "🏈", "rugby": "🏉", "combat sports": "🥊",
}
SPORTS = set(SPORT_EMOJI)
NORMAL_OPENERS = (
    "🎯 Sélection du jour — on garde la tête froide et les yeux ouverts.",
    "🔥 Le programme est posé. La discipline avant le bruit.",
    "👀 Place à l'analyse : voici le choix enregistré pour aujourd'hui.",
    "⚡ Une ligne à suivre, sans promesse de résultat.",
)
VIP_OPENERS = (
    "👑 Fiche VIP — les détails de la sélection, tels qu'enregistrés.",
    "📊 Dossier du match — lecture factuelle, sans résultat garanti.",
    "🧠 Analyse VIP — les éléments fournis pour cette sélection.",
    "💎 Le détail de la position et de la mise prévue.",
)


def render_pick(pick: dict) -> tuple[str, str]:
    """Return NORMAL and VIP drafts using only the supplied pick fields."""
    sport = str(pick["sport"]).strip().lower()
    emoji = SPORT_EMOJI.get(sport, "🏅")
    variant = (int(pick["id"]) - 1) % len(NORMAL_OPENERS)
    event = str(pick["event"])
    selection = str(pick["selection"])
    market = str(pick["market"])
    odds = float(pick["decimal_odds"])
    normal = (
        f"{NORMAL_OPENERS[variant]}\n\n{emoji} {pick['sport'].title()} — {event}\n"
        f"Sélection : {selection}\nCote indicative (saisie manuelle) : {odds:.2f}\n\n"
        "Aucun résultat n'est acquis. Jouez de façon responsable."
    )
    rationale = str(pick.get("analysis") or "Aucun commentaire d'analyse n'a été fourni pour cette sélection.")
    vip = (
        f"{VIP_OPENERS[variant]}\n\n{emoji} {pick['sport'].title()} — {event}\n"
        f"Marché : {market}\nSélection : {selection}\n"
        f"Cote indicative (saisie manuelle) : {odds:.2f}\n"
        f"Mise prévue : {float(pick['stake_percent']):g} % de bankroll\n\n"
        f"Analyse fournie : {rationale}\n\nAucun résultat n'est garanti. Jouez de façon responsable."
    )
    return normal, vip


class PublicationService:
    def __init__(self, database_path: str | Path):
        self.database_path = str(database_path)
        Path(self.database_path).parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as con:
            con.executescript("""
                CREATE TABLE IF NOT EXISTS manual_picks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    created_by INTEGER NOT NULL,
                    sport TEXT NOT NULL,
                    event TEXT NOT NULL,
                    market TEXT NOT NULL,
                    selection TEXT NOT NULL,
                    decimal_odds REAL NOT NULL CHECK(decimal_odds > 1),
                    stake_percent REAL NOT NULL CHECK(stake_percent > 0 AND stake_percent <= 100),
                    analysis TEXT NOT NULL DEFAULT '',
                    normal_text TEXT NOT NULL DEFAULT '',
                    vip_text TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL CHECK(status IN ('draft','published','won','lost','void')) DEFAULT 'draft',
                    created_at TEXT NOT NULL,
                    published_normal_at TEXT,
                    published_vip_at TEXT,
                    settled_at TEXT,
                    result_note TEXT NOT NULL DEFAULT ''
                );
                CREATE TABLE IF NOT EXISTS publication_audit (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    pick_id INTEGER NOT NULL REFERENCES manual_picks(id),
                    actor_id INTEGER,
                    action TEXT NOT NULL,
                    details TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS publication_reviews (
                    pick_id INTEGER NOT NULL REFERENCES manual_picks(id),
                    admin_id INTEGER NOT NULL,
                    content_hash TEXT NOT NULL,
                    reviewed_at TEXT NOT NULL,
                    PRIMARY KEY(pick_id, admin_id)
                );
                CREATE INDEX IF NOT EXISTS idx_manual_picks_status_date ON manual_picks(status, created_at);
                CREATE INDEX IF NOT EXISTS idx_publication_audit_pick ON publication_audit(pick_id, id);
            """)

    def connect(self) -> sqlite3.Connection:
        con = sqlite3.connect(self.database_path)
        con.row_factory = sqlite3.Row
        return con

    @staticmethod
    def _now() -> str:
        return datetime.now(timezone.utc).isoformat(timespec="seconds")

    def _audit(self, con, pick_id: int, actor_id: int | None, action: str, details: str = "") -> None:
        con.execute("INSERT INTO publication_audit(pick_id,actor_id,action,details,created_at) VALUES(?,?,?,?,?)",
                    (pick_id, actor_id, action, details, self._now()))

    def create_pick(self, *, created_by: int, sport: str, event: str, market: str,
                    selection: str, decimal_odds: float, stake_percent: float,
                    analysis: str = "") -> int:
        sport = sport.strip().lower()
        if sport not in SPORTS:
            raise ValueError("sport must be one of the supported sports")
        fields = {"event": event.strip(), "market": market.strip(), "selection": selection.strip(), "analysis": analysis.strip()}
        if not fields["event"] or len(fields["event"]) > 160:
            raise ValueError("event must contain 1–160 characters")
        for field in ("market", "selection"):
            if not fields[field] or len(fields[field]) > 120 or "|" in fields[field]:
                raise ValueError(f"{field} must contain 1–120 characters and no vertical bar")
        if len(fields["analysis"]) > 1200:
            raise ValueError("analysis must be at most 1200 characters")
        try:
            odds, stake = float(decimal_odds), float(stake_percent)
        except (TypeError, ValueError):
            raise ValueError("odds and stake must be numbers") from None
        if not 1 < odds <= 1000:
            raise ValueError("decimal odds must be greater than 1 and at most 1000")
        if not 0 < stake <= 100:
            raise ValueError("stake must be greater than 0 and at most 100 percent")
        with self.connect() as con:
            cursor = con.execute("""INSERT INTO manual_picks
                (created_by,sport,event,market,selection,decimal_odds,stake_percent,analysis,created_at)
                VALUES(?,?,?,?,?,?,?,?,?)""",
                (created_by, sport, fields["event"], fields["market"], fields["selection"], odds, stake, fields["analysis"], self._now()))
            pick_id = cursor.lastrowid
            pick = {"id": pick_id, "sport": sport, **fields, "decimal_odds": odds, "stake_percent": stake}
            normal_text, vip_text = render_pick(pick)
            con.execute("UPDATE manual_picks SET normal_text=?,vip_text=? WHERE id=?", (normal_text, vip_text, pick_id))
            self._audit(con, pick_id, created_by, "draft_created", "manual data")
            return int(pick_id)

    def get_pick(self, pick_id: int) -> dict | None:
        with self.connect() as con:
            row = con.execute("SELECT * FROM manual_picks WHERE id=?", (pick_id,)).fetchone()
            return dict(row) if row else None

    @staticmethod
    def _content_hash(row) -> str:
        value = f"{row['normal_text']}\0{row['vip_text']}".encode("utf-8")
        return hashlib.sha256(value).hexdigest()

    def record_preview(self, pick_id: int, admin_id: int) -> None:
        with self.connect() as con:
            row = con.execute("SELECT * FROM manual_picks WHERE id=?", (pick_id,)).fetchone()
            if not row or row["status"] != "draft":
                raise ValueError("only an unpublished draft can be previewed")
            con.execute("INSERT INTO publication_reviews(pick_id,admin_id,content_hash,reviewed_at) VALUES(?,?,?,?) "
                        "ON CONFLICT(pick_id,admin_id) DO UPDATE SET content_hash=excluded.content_hash,reviewed_at=excluded.reviewed_at",
                        (pick_id, admin_id, self._content_hash(row), self._now()))
            self._audit(con, pick_id, admin_id, "draft_previewed")

    def has_previewed(self, pick_id: int, admin_id: int) -> bool:
        with self.connect() as con:
            row = con.execute("SELECT * FROM manual_picks WHERE id=? AND status='draft'", (pick_id,)).fetchone()
            if not row:
                return False
            review = con.execute("SELECT content_hash FROM publication_reviews WHERE pick_id=? AND admin_id=?",
                                 (pick_id, admin_id)).fetchone()
            return bool(review and review["content_hash"] == self._content_hash(row))

    def mark_channel_published(self, pick_id: int, channel: str, actor_id: int) -> bool:
        column = {"normal": "published_normal_at", "vip": "published_vip_at"}.get(channel)
        if not column:
            raise ValueError("channel must be normal or vip")
        now = self._now()
        with self.connect() as con:
            row = con.execute("SELECT * FROM manual_picks WHERE id=?", (pick_id,)).fetchone()
            if not row:
                raise ValueError("unknown pick")
            if row["status"] != "draft":
                raise ValueError("only an unpublished draft can be sent")
            review = con.execute("SELECT content_hash FROM publication_reviews WHERE pick_id=? AND admin_id=?",
                                 (pick_id, actor_id)).fetchone()
            if not review or review["content_hash"] != self._content_hash(row):
                raise ValueError("this administrator must preview the exact draft before publishing")
            if row[column]:
                return False
            con.execute(f"UPDATE manual_picks SET {column}=? WHERE id=?", (now, pick_id))
            updated = con.execute("SELECT published_normal_at,published_vip_at FROM manual_picks WHERE id=?", (pick_id,)).fetchone()
            if updated["published_normal_at"] and updated["published_vip_at"]:
                con.execute("UPDATE manual_picks SET status='published' WHERE id=?", (pick_id,))
            self._audit(con, pick_id, actor_id, "channel_posted", channel)
            return True

    def settle(self, pick_id: int, outcome: str, actor_id: int, note: str = "") -> None:
        if outcome not in {"won", "lost", "void"}:
            raise ValueError("outcome must be won, lost, or void")
        if len(note) > 240:
            raise ValueError("result note must be at most 240 characters")
        with self.connect() as con:
            row = con.execute("SELECT status FROM manual_picks WHERE id=?", (pick_id,)).fetchone()
            if not row:
                raise ValueError("unknown pick")
            if row["status"] != "published":
                raise ValueError("only a pick published to both channels can be settled")
            con.execute("UPDATE manual_picks SET status=?,settled_at=?,result_note=? WHERE id=?",
                        (outcome, self._now(), note.strip(), pick_id))
            self._audit(con, pick_id, actor_id, "result_recorded_manually", outcome + (f": {note.strip()}" if note.strip() else ""))

    def daily_summary(self, local_day: date | None = None, timezone_name: str = "Europe/Brussels") -> str:
        zone = ZoneInfo(timezone_name)
        local_day = local_day or datetime.now(zone).date()
        start = datetime.combine(local_day, time.min, tzinfo=zone).astimezone(timezone.utc).isoformat(timespec="seconds")
        end = datetime.combine(local_day + timedelta(days=1), time.min, tzinfo=zone).astimezone(timezone.utc).isoformat(timespec="seconds")
        with self.connect() as con:
            rows = con.execute("SELECT status FROM manual_picks WHERE settled_at>=? AND settled_at<? ORDER BY id", (start, end)).fetchall()
            pending = con.execute("SELECT COUNT(*) AS n FROM manual_picks WHERE status='published' AND published_normal_at>=? AND published_normal_at<?", (start, end)).fetchone()["n"]
        outcomes = [row["status"] for row in rows]
        wins, losses, voids = outcomes.count("won"), outcomes.count("lost"), outcomes.count("void")
        settled = wins + losses + voids
        if not settled:
            headline = "📊 Pas encore de résultat enregistré aujourd'hui. Le bilan attend des résultats vérifiés."
        elif wins and not losses:
            headline = "🔥 Bilan positif parmi les paris clôturés. On reste lucides : aucun résultat futur n'est garanti."
        elif losses and not wins:
            headline = "🧊 Bilan difficile parmi les paris clôturés. On reste transparents et on garde la tête froide."
        else:
            headline = "⚖️ Bilan partagé parmi les paris clôturés. Voici les chiffres enregistrés, sans enjoliver."
        return (f"{headline}\n\nParis clôturés : {settled} — gagnés : {wins}, perdus : {losses}, annulés : {voids}.\n"
                f"Publications sans résultat saisi : {pending}. Elles ne sont pas comptées comme gagnées ni perdues.")

    def audit_log(self, pick_id: int) -> list[dict]:
        with self.connect() as con:
            return [dict(row) for row in con.execute("SELECT * FROM publication_audit WHERE pick_id=? ORDER BY id", (pick_id,))]
