import tempfile
import unittest
from pathlib import Path

from guard_app.controller import GuardController
from guard_app.database import GuardDatabase


class FakeClock:
    def __init__(self):
        self.value = 100.0

    def __call__(self):
        return self.value

    def advance(self, seconds):
        self.value += seconds


class GuardControllerTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db = GuardDatabase(Path(self.temp_dir.name) / "test.db")
        self.db.seed_demo_data()
        self.clock = FakeClock()
        self.lock_calls = []
        self.updates = []
        self.controller = GuardController(
            database=self.db,
            laptop_id="LAPTOP-A",
            lock_callback=lambda: self.lock_calls.append("locked"),
            notify_callback=lambda status, detail: self.updates.append((status, detail)),
            removal_grace_seconds=2,
            presence_timeout_seconds=3,
            hardware_heartbeat_timeout_seconds=5,
            clock=self.clock,
        )

    def tearDown(self):
        self.temp_dir.cleanup()

    def event_types(self):
        return [row["event_type"] for row in self.db.recent_events(100)]

    def test_team_a_card_is_authorized_for_laptop_a(self):
        self.controller.card_present("04A1B2C3")
        self.assertEqual(self.controller.authorized_card_uid, "04A1B2C3")
        self.assertEqual(self.updates[-1][0], "AUTHORIZED")

    def test_team_b_card_is_denied_for_laptop_a(self):
        self.controller.card_present("04B1C2D3")
        self.assertIsNone(self.controller.authorized_card_uid)
        self.assertEqual(self.updates[-1][0], "LOCK REQUESTED")
        self.assertFalse(self.lock_calls)  # Safe simulation mode by default.

    def test_revoked_card_is_revalidated_and_requests_lock(self):
        self.controller.card_present("04A1B2C3")
        self.db.set_member_active("A001", False)
        self.controller.revalidate_authorized_card()
        self.assertIsNone(self.controller.authorized_card_uid)
        self.assertEqual(self.updates[-1][0], "LOCK REQUESTED")

    def test_motion_without_authorized_card_requests_lock(self):
        self.controller.motion_detected()
        self.assertEqual(self.updates[-1][0], "LOCK REQUESTED")

    def test_motion_with_authorized_card_does_not_request_lock(self):
        self.controller.card_present("04A1B2C3")
        previous_update_count = len(self.updates)
        self.controller.motion_detected()
        self.assertEqual(len(self.updates), previous_update_count + 1)
        self.assertEqual(self.updates[-1][0], "AUTHORIZED PRESENCE")

    def test_card_removal_locks_after_grace_period(self):
        self.controller.card_present("04A1B2C3")
        self.controller.card_removed()
        self.clock.advance(1)
        self.controller.tick()
        self.assertNotEqual(self.updates[-1][0], "LOCK REQUESTED")
        self.clock.advance(1.1)
        self.controller.tick()
        self.assertEqual(self.updates[-1][0], "LOCK REQUESTED")

    def test_authorized_card_return_cancels_pending_lock(self):
        self.controller.card_present("04A1B2C3")
        self.controller.card_removed()
        self.clock.advance(1)
        self.controller.card_present("04A1B2C3")
        self.clock.advance(2)
        self.controller.tick()
        self.assertEqual(self.updates[-1][0], "AUTHORIZED")

    def test_laptop_switch_clears_previous_authorization_and_requests_lock(self):
        self.controller.card_present("04A1B2C3")
        self.controller.set_laptop("LAPTOP-B")
        self.assertIsNone(self.controller.authorized_card_uid)
        self.assertEqual(self.updates[-1][0], "LOCK REQUESTED")
        self.assertIn("LAPTOP_CHANGED", self.event_types())

    def test_empty_uid_is_rejected(self):
        self.controller.card_present("---")
        self.assertIsNone(self.controller.authorized_card_uid)
        self.assertEqual(self.updates[-1][0], "INVALID CARD")

    def test_hardware_heartbeat_keeps_link_healthy(self):
        self.controller.hardware_connected()
        self.controller.hardware_message_received()
        self.clock.advance(4)
        self.controller.hardware_message_received()
        self.clock.advance(4)
        self.controller.tick()
        self.assertFalse(self.controller.hardware_fault_active)
        self.assertTrue(self.controller.hardware_link_connected)

    def test_hardware_heartbeat_timeout_fails_closed(self):
        self.controller.hardware_connected()
        self.controller.hardware_message_received()
        self.controller.card_present("04A1B2C3")
        self.clock.advance(5.1)
        self.controller.tick()
        self.assertTrue(self.controller.hardware_fault_active)
        self.assertIsNone(self.controller.authorized_card_uid)
        self.assertEqual(self.updates[-1][0], "LOCK REQUESTED")
        self.assertIn("HARDWARE_HEARTBEAT_TIMEOUT", self.event_types())

    def test_hardware_timeout_without_authorization_still_requests_fail_safe_lock(self):
        self.controller.hardware_connected()
        self.clock.advance(5.1)
        self.controller.tick()
        self.assertTrue(self.controller.hardware_fault_active)
        self.assertEqual(self.updates[-1][0], "LOCK REQUESTED")

    def test_hardware_recovery_requires_a_fresh_card_scan(self):
        self.controller.hardware_connected()
        self.clock.advance(5.1)
        self.controller.tick()
        self.controller.hardware_message_received()
        self.assertFalse(self.controller.hardware_fault_active)
        self.assertIsNone(self.controller.authorized_card_uid)
        self.controller.card_present("04A1B2C3")
        self.assertEqual(self.controller.authorized_card_uid, "04A1B2C3")

    def test_hardware_disconnect_clears_authorization_and_requests_lock(self):
        self.controller.hardware_connected()
        self.controller.hardware_message_received()
        self.controller.card_present("04A1B2C3")
        self.controller.hardware_disconnected("Test disconnect")
        self.assertFalse(self.controller.hardware_link_connected)
        self.assertIsNone(self.controller.authorized_card_uid)
        self.assertEqual(self.updates[-1][0], "LOCK REQUESTED")
        self.assertIn("HARDWARE_DISCONNECTED", self.event_types())

    def test_card_presence_timeout_uses_grace_period(self):
        self.controller.hardware_connected()
        self.controller.hardware_message_received()
        self.controller.card_present("04A1B2C3")
        self.clock.advance(3.1)
        self.controller.hardware_message_received()  # ESP32 heartbeat continues without a card.
        self.controller.tick()
        self.assertIsNone(self.controller.authorized_card_uid)
        self.assertIsNotNone(self.controller.pending_lock_at)
        self.clock.advance(1.5)
        self.controller.hardware_message_received()
        self.clock.advance(0.6)
        self.controller.tick()
        self.assertEqual(self.updates[-1][0], "LOCK REQUESTED")

    def test_simulation_mode_never_calls_real_lock_callback(self):
        self.controller.motion_detected()
        self.assertEqual(self.lock_calls, [])


if __name__ == "__main__":
    unittest.main()
