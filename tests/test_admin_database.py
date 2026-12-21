import sqlite3
import tempfile
import unittest
from pathlib import Path

from guard_app.database import GuardDatabase


class AdminDatabaseTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db = GuardDatabase(Path(self.temp_dir.name) / "test.db")
        self.db.seed_demo_data()

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_v01_database_schema_is_upgraded_safely(self):
        legacy_path = Path(self.temp_dir.name) / "legacy.db"
        conn = sqlite3.connect(legacy_path)
        conn.executescript(
            """
            CREATE TABLE teams (team_id TEXT PRIMARY KEY, team_name TEXT NOT NULL UNIQUE);
            CREATE TABLE laptops (laptop_id TEXT PRIMARY KEY, laptop_name TEXT NOT NULL, team_id TEXT NOT NULL);
            CREATE TABLE members (member_id TEXT PRIMARY KEY, member_name TEXT NOT NULL, team_id TEXT NOT NULL);
            CREATE TABLE cards (card_uid TEXT PRIMARY KEY, member_id TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1);
            CREATE TABLE access_events (event_id INTEGER PRIMARY KEY AUTOINCREMENT, event_time TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, laptop_id TEXT NOT NULL, event_type TEXT NOT NULL, card_uid TEXT, result TEXT NOT NULL, message TEXT NOT NULL);
            INSERT INTO teams VALUES ('TEAM-X', 'Team X');
            INSERT INTO laptops VALUES ('LAPTOP-X', 'Laptop X', 'TEAM-X');
            INSERT INTO members VALUES ('X001', 'Member X1', 'TEAM-X');
            INSERT INTO cards VALUES ('AA11', 'X001', 1);
            INSERT INTO cards VALUES ('BB22', 'X001', 1);
            """
        )
        conn.commit()
        conn.close()

        upgraded = GuardDatabase(legacy_path)
        members = upgraded.list_members()
        self.assertEqual(len(members), 1)
        self.assertEqual(members[0]["card_uid"], "BB22")
        self.assertTrue(upgraded.is_authorized("BB22", "LAPTOP-X"))

    def test_add_team_and_laptop(self):
        self.db.add_team("TEAM-C", "Team C")
        self.db.add_laptop("LAPTOP-C", "Team C Laptop", "TEAM-C")
        laptop = next(row for row in self.db.list_laptops_detailed() if row["laptop_id"] == "LAPTOP-C")
        self.assertEqual(laptop["team_id"], "TEAM-C")

    def test_register_member_and_assign_card(self):
        self.db.add_team("TEAM-C", "Team C")
        self.db.save_member("C001", "Demo Member C1", "TEAM-C", "aa:bb:cc:dd")
        self.db.add_laptop("LAPTOP-C", "Team C Laptop", "TEAM-C")
        self.assertTrue(self.db.is_authorized("AA:BB:CC:DD", "LAPTOP-C"))
        self.assertFalse(self.db.is_authorized("AA:BB:CC:DD", "LAPTOP-A"))

    def test_member_deactivation_revokes_access(self):
        self.db.set_member_active("A001", False)
        self.assertFalse(self.db.is_authorized("04A1B2C3", "LAPTOP-A"))
        self.db.set_member_active("A001", True)
        self.assertTrue(self.db.is_authorized("04A1B2C3", "LAPTOP-A"))

    def test_card_uid_cannot_be_assigned_to_two_members(self):
        with self.assertRaises(ValueError):
            self.db.save_member("B002", "Another B Member", "TEAM-B", "04A1B2C3")

    def test_update_team_name(self):
        self.db.update_team("TEAM-A", "Research Team")
        names = {row["team_id"]: row["team_name"] for row in self.db.get_teams()}
        self.assertEqual(names["TEAM-A"], "Research Team")

    def test_team_cannot_be_deleted_while_in_use(self):
        with self.assertRaises(ValueError):
            self.db.delete_team("TEAM-A")

    def test_delete_member_and_laptop_then_team(self):
        self.db.delete_member("B001")
        self.db.delete_laptop("LAPTOP-B")
        self.db.delete_team("TEAM-B")
        self.assertNotIn("TEAM-B", [row["team_id"] for row in self.db.get_teams()])

    def test_update_member_team_changes_laptop_access(self):
        self.db.save_member("A001", "Demo Member A1", "TEAM-B", "04A1B2C3")
        self.assertFalse(self.db.is_authorized("04A1B2C3", "LAPTOP-A"))
        self.assertTrue(self.db.is_authorized("04A1B2C3", "LAPTOP-B"))


if __name__ == "__main__":
    unittest.main()
