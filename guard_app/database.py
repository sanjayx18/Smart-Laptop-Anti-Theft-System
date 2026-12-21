from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator, Optional


class GuardDatabase:
    """SQLite data layer for teams, laptops, members, cards and security events."""

    def __init__(self, db_path: str | Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.initialize()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        conn = self._connect()
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    @staticmethod
    def normalize_uid(card_uid: str) -> str:
        return "".join(ch for ch in (card_uid or "").upper().strip() if ch.isalnum())

    def initialize(self) -> None:
        with self._connection() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS teams (
                    team_id TEXT PRIMARY KEY,
                    team_name TEXT NOT NULL UNIQUE
                );
                CREATE TABLE IF NOT EXISTS laptops (
                    laptop_id TEXT PRIMARY KEY,
                    laptop_name TEXT NOT NULL,
                    team_id TEXT NOT NULL,
                    FOREIGN KEY(team_id) REFERENCES teams(team_id)
                );
                CREATE TABLE IF NOT EXISTS members (
                    member_id TEXT PRIMARY KEY,
                    member_name TEXT NOT NULL,
                    team_id TEXT NOT NULL,
                    FOREIGN KEY(team_id) REFERENCES teams(team_id)
                );
                CREATE TABLE IF NOT EXISTS cards (
                    card_uid TEXT PRIMARY KEY,
                    member_id TEXT NOT NULL UNIQUE,
                    active INTEGER NOT NULL DEFAULT 1,
                    FOREIGN KEY(member_id) REFERENCES members(member_id)
                );
                CREATE TABLE IF NOT EXISTS access_events (
                    event_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_time TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now', 'localtime')),
                    laptop_id TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    card_uid TEXT,
                    result TEXT NOT NULL,
                    message TEXT NOT NULL
                );
                """
            )
            # Upgrade databases created by v0.1: enforce one card per member
            # through application logic. A unique index is safe after cleanup.
            conn.execute(
                "DELETE FROM cards WHERE rowid NOT IN "
                "(SELECT MAX(rowid) FROM cards GROUP BY member_id)"
            )
            conn.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_cards_member_unique ON cards(member_id)"
            )

    def seed_demo_data(self) -> None:
        """Add sample teams/cards only when the database has no teams."""
        with self._connection() as conn:
            existing = conn.execute("SELECT COUNT(*) FROM teams").fetchone()[0]
            if existing:
                return
            conn.executemany(
                "INSERT INTO teams(team_id, team_name) VALUES (?, ?)",
                [("TEAM-A", "Team A"), ("TEAM-B", "Team B")],
            )
            conn.executemany(
                "INSERT INTO laptops(laptop_id, laptop_name, team_id) VALUES (?, ?, ?)",
                [("LAPTOP-A", "Team A Laptop", "TEAM-A"),
                 ("LAPTOP-B", "Team B Laptop", "TEAM-B")],
            )
            conn.executemany(
                "INSERT INTO members(member_id, member_name, team_id) VALUES (?, ?, ?)",
                [("A001", "Demo Member A1", "TEAM-A"),
                 ("A002", "Demo Member A2", "TEAM-A"),
                 ("B001", "Demo Member B1", "TEAM-B")],
            )
            conn.executemany(
                "INSERT INTO cards(card_uid, member_id, active) VALUES (?, ?, 1)",
                [("04A1B2C3", "A001"), ("04A1B2C4", "A002"),
                 ("04B1C2D3", "B001")],
            )

    # ---------- Read operations ----------

    def is_authorized(self, card_uid: str, laptop_id: str) -> bool:
        """Return True only when an active card belongs to the laptop's team."""
        uid = self.normalize_uid(card_uid)
        query = """
            SELECT 1
            FROM cards c
            JOIN members m ON m.member_id = c.member_id
            JOIN laptops l ON l.team_id = m.team_id
            WHERE UPPER(c.card_uid) = UPPER(?)
              AND l.laptop_id = ?
              AND c.active = 1
            LIMIT 1
        """
        with self._connection() as conn:
            return conn.execute(query, (uid, laptop_id)).fetchone() is not None

    def get_teams(self) -> list[sqlite3.Row]:
        with self._connection() as conn:
            return conn.execute(
                "SELECT team_id, team_name FROM teams ORDER BY team_name"
            ).fetchall()

    def get_laptops(self) -> list[tuple[str, str]]:
        with self._connection() as conn:
            rows = conn.execute(
                "SELECT laptop_id, laptop_name FROM laptops ORDER BY laptop_id"
            ).fetchall()
        return [(row["laptop_id"], row["laptop_name"]) for row in rows]

    def list_team_summaries(self) -> list[sqlite3.Row]:
        with self._connection() as conn:
            return conn.execute(
                """SELECT t.team_id, t.team_name,
                          (SELECT COUNT(*) FROM members m WHERE m.team_id = t.team_id) AS member_count,
                          (SELECT COUNT(*) FROM laptops l WHERE l.team_id = t.team_id) AS laptop_count
                   FROM teams t ORDER BY t.team_name"""
            ).fetchall()

    def list_laptops_detailed(self) -> list[sqlite3.Row]:
        with self._connection() as conn:
            return conn.execute(
                """SELECT l.laptop_id, l.laptop_name, l.team_id, t.team_name
                   FROM laptops l JOIN teams t ON t.team_id = l.team_id
                   ORDER BY l.laptop_id"""
            ).fetchall()

    def list_members(self) -> list[sqlite3.Row]:
        with self._connection() as conn:
            return conn.execute(
                """SELECT m.member_id, m.member_name, m.team_id, t.team_name,
                          c.card_uid, COALESCE(c.active, 0) AS active
                   FROM members m
                   JOIN teams t ON t.team_id = m.team_id
                   LEFT JOIN cards c ON c.member_id = m.member_id
                   ORDER BY m.member_id"""
            ).fetchall()

    def recent_events(self, limit: int = 100) -> list[sqlite3.Row]:
        with self._connection() as conn:
            return conn.execute(
                """SELECT event_time, laptop_id, event_type, card_uid, result, message
                   FROM access_events ORDER BY event_id DESC LIMIT ?""",
                (limit,),
            ).fetchall()

    # ---------- Team operations ----------

    def add_team(self, team_id: str, team_name: str) -> None:
        team_id = (team_id or "").strip().upper()
        team_name = (team_name or "").strip()
        if not team_id or not team_name:
            raise ValueError("Enter both a team ID and a team name.")
        try:
            with self._connection() as conn:
                conn.execute(
                    "INSERT INTO teams(team_id, team_name) VALUES (?, ?)",
                    (team_id, team_name),
                )
        except sqlite3.IntegrityError as exc:
            raise ValueError("That team ID or team name already exists.") from exc

    def update_team(self, team_id: str, team_name: str) -> None:
        team_name = (team_name or "").strip()
        if not team_name:
            raise ValueError("Enter a team name.")
        try:
            with self._connection() as conn:
                cur = conn.execute(
                    "UPDATE teams SET team_name = ? WHERE team_id = ?",
                    (team_name, team_id),
                )
                if cur.rowcount == 0:
                    raise ValueError("The selected team no longer exists.")
        except sqlite3.IntegrityError as exc:
            raise ValueError("That team name is already in use.") from exc

    def delete_team(self, team_id: str) -> None:
        with self._connection() as conn:
            counts = conn.execute(
                """SELECT
                     (SELECT COUNT(*) FROM laptops WHERE team_id = ?) AS laptop_count,
                     (SELECT COUNT(*) FROM members WHERE team_id = ?) AS member_count""",
                (team_id, team_id),
            ).fetchone()
            if counts["laptop_count"] or counts["member_count"]:
                raise ValueError("This team still has laptops or members. Reassign or remove them first.")
            cur = conn.execute("DELETE FROM teams WHERE team_id = ?", (team_id,))
            if cur.rowcount == 0:
                raise ValueError("The selected team no longer exists.")

    # ---------- Laptop operations ----------

    def add_laptop(self, laptop_id: str, laptop_name: str, team_id: str) -> None:
        laptop_id = (laptop_id or "").strip().upper()
        laptop_name = (laptop_name or "").strip()
        if not laptop_id or not laptop_name or not team_id:
            raise ValueError("Enter a laptop ID, laptop name and assigned team.")
        try:
            with self._connection() as conn:
                conn.execute(
                    "INSERT INTO laptops(laptop_id, laptop_name, team_id) VALUES (?, ?, ?)",
                    (laptop_id, laptop_name, team_id),
                )
        except sqlite3.IntegrityError as exc:
            raise ValueError("That laptop ID already exists, or the selected team is invalid.") from exc

    def assign_laptop(self, laptop_id: str, team_id: str) -> None:
        with self._connection() as conn:
            cur = conn.execute(
                "UPDATE laptops SET team_id = ? WHERE laptop_id = ?",
                (team_id, laptop_id),
            )
            if cur.rowcount == 0:
                raise ValueError("The selected laptop no longer exists.")

    def delete_laptop(self, laptop_id: str) -> None:
        with self._connection() as conn:
            cur = conn.execute("DELETE FROM laptops WHERE laptop_id = ?", (laptop_id,))
            if cur.rowcount == 0:
                raise ValueError("The selected laptop no longer exists.")

    # ---------- Member and card operations ----------

    def save_member(self, member_id: str, member_name: str, team_id: str, card_uid: str = "") -> None:
        member_id = (member_id or "").strip().upper()
        member_name = (member_name or "").strip()
        uid = self.normalize_uid(card_uid)
        if not member_id or not member_name or not team_id:
            raise ValueError("Enter a member ID, member name and team.")

        try:
            with self._connection() as conn:
                team_exists = conn.execute(
                    "SELECT 1 FROM teams WHERE team_id = ?", (team_id,)
                ).fetchone()
                if not team_exists:
                    raise ValueError("The selected team does not exist.")

                existing = conn.execute(
                    "SELECT 1 FROM members WHERE member_id = ?", (member_id,)
                ).fetchone()
                if existing:
                    conn.execute(
                        "UPDATE members SET member_name = ?, team_id = ? WHERE member_id = ?",
                        (member_name, team_id, member_id),
                    )
                else:
                    conn.execute(
                        "INSERT INTO members(member_id, member_name, team_id) VALUES (?, ?, ?)",
                        (member_id, member_name, team_id),
                    )

                if uid:
                    owner = conn.execute(
                        "SELECT member_id FROM cards WHERE UPPER(card_uid) = UPPER(?)", (uid,)
                    ).fetchone()
                    if owner and owner["member_id"] != member_id:
                        raise ValueError("That NFC card UID is already assigned to another member.")
                    conn.execute("DELETE FROM cards WHERE member_id = ?", (member_id,))
                    conn.execute(
                        "INSERT INTO cards(card_uid, member_id, active) VALUES (?, ?, 1)",
                        (uid, member_id),
                    )
                else:
                    # An empty UID explicitly clears the member's previous card assignment.
                    conn.execute("DELETE FROM cards WHERE member_id = ?", (member_id,))
        except sqlite3.IntegrityError as exc:
            raise ValueError("Member ID, card UID or team assignment conflicts with an existing record.") from exc

    def set_member_active(self, member_id: str, active: bool) -> None:
        with self._connection() as conn:
            cur = conn.execute(
                "UPDATE cards SET active = ? WHERE member_id = ?",
                (1 if active else 0, member_id),
            )
            if cur.rowcount == 0:
                raise ValueError("This member has no assigned NFC card to activate or deactivate.")

    def delete_member(self, member_id: str) -> None:
        with self._connection() as conn:
            conn.execute("DELETE FROM cards WHERE member_id = ?", (member_id,))
            cur = conn.execute("DELETE FROM members WHERE member_id = ?", (member_id,))
            if cur.rowcount == 0:
                raise ValueError("The selected member no longer exists.")

    # ---------- Event logging ----------

    def add_event(
        self,
        laptop_id: str,
        event_type: str,
        result: str,
        message: str,
        card_uid: Optional[str] = None,
    ) -> None:
        with self._connection() as conn:
            conn.execute(
                """INSERT INTO access_events
                   (laptop_id, event_type, card_uid, result, message)
                   VALUES (?, ?, ?, ?, ?)""",
                (laptop_id, event_type, card_uid, result, message),
            )
