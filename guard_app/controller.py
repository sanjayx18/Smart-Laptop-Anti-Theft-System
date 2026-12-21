from __future__ import annotations

import time
from typing import Callable, Optional

from .database import GuardDatabase


class GuardController:
    """Security decision engine, independent of Tkinter and physical hardware."""

    def __init__(
        self,
        database: GuardDatabase,
        laptop_id: str,
        lock_callback: Callable[[], None],
        notify_callback: Callable[[str, str], None],
        real_lock_enabled: bool = False,
        removal_grace_seconds: float = 2.0,
        presence_timeout_seconds: float = 3.0,
        hardware_heartbeat_timeout_seconds: float = 5.0,
        clock: Callable[[], float] = time.monotonic,
    ):
        if removal_grace_seconds < 0:
            raise ValueError("Removal grace period cannot be negative.")
        if presence_timeout_seconds <= 0:
            raise ValueError("Card presence timeout must be greater than zero.")
        if hardware_heartbeat_timeout_seconds <= 0:
            raise ValueError("Hardware heartbeat timeout must be greater than zero.")

        self.database = database
        self.laptop_id = laptop_id
        self.lock_callback = lock_callback
        self.notify_callback = notify_callback
        self.real_lock_enabled = real_lock_enabled
        self.removal_grace_seconds = removal_grace_seconds
        self.presence_timeout_seconds = presence_timeout_seconds
        self.hardware_heartbeat_timeout_seconds = hardware_heartbeat_timeout_seconds
        self.clock = clock

        self.authorized_card_uid: Optional[str] = None
        self.last_card_seen_at: Optional[float] = None
        self.pending_lock_at: Optional[float] = None
        self.hardware_presence_timeout_enabled = False
        self.hardware_link_connected = False
        self.hardware_connected_at: Optional[float] = None
        self.last_hardware_message_at: Optional[float] = None
        self.hardware_fault_active = False
        self._hardware_ready_reported = False
        self._last_lock_at: Optional[float] = None
        self._last_denied_uid: Optional[str] = None

    # ---------- Device selection and administrator changes ----------

    def set_laptop(self, laptop_id: str) -> None:
        if laptop_id == self.laptop_id:
            return

        previous_laptop = self.laptop_id
        previous_uid = self.authorized_card_uid
        had_session = previous_uid is not None or self.pending_lock_at is not None
        self.laptop_id = laptop_id
        self.authorized_card_uid = None
        self.last_card_seen_at = None
        self.pending_lock_at = None
        self._record("LAPTOP_CHANGED", "INFO", f"Monitoring switched from {previous_laptop} to {laptop_id}", previous_uid)
        self.notify_callback("NO AUTHORIZED CARD", f"Now monitoring {laptop_id}")
        if had_session:
            self._request_lock("Protected laptop selection changed; previous authorization cleared", previous_uid)

    def revalidate_authorized_card(self) -> None:
        """Re-check the current card after an administrator changes permissions."""
        uid = self.authorized_card_uid
        if uid is None:
            return
        if not self.database.is_authorized(uid, self.laptop_id):
            self.authorized_card_uid = None
            self.last_card_seen_at = None
            self.pending_lock_at = None
            self._record(
                "AUTHORIZATION_REVOKED", "DENIED",
                f"Card {uid} is no longer authorized for {self.laptop_id}", uid,
            )
            self._request_lock("Current card authorization was revoked", uid)

    # ---------- Hardware link health ----------

    def hardware_connected(self) -> None:
        """Mark the serial link open; a heartbeat/message must arrive before timeout."""
        if self.hardware_link_connected:
            return
        now = self.clock()
        self.hardware_link_connected = True
        self.hardware_connected_at = now
        self.last_hardware_message_at = None
        self.hardware_fault_active = False
        self._hardware_ready_reported = False
        self.hardware_presence_timeout_enabled = True
        self._record("HARDWARE_CONNECTED", "INFO", "Serial connection opened; waiting for ESP32 heartbeat")
        self.notify_callback("HARDWARE CONNECTING", "Serial port opened; waiting for ESP32 data")

    def hardware_message_received(self) -> None:
        """Refresh the watchdog for any valid message received from the ESP32."""
        if not self.hardware_link_connected:
            return
        self.last_hardware_message_at = self.clock()
        if self.hardware_fault_active:
            self.hardware_fault_active = False
            self._record("HARDWARE_RECOVERED", "INFO", "ESP32 communication resumed; scan an authorized card again")
            self.notify_callback("HARDWARE READY", "ESP32 communication resumed; previous authorization remains cleared")
        elif self.last_hardware_message_at is not None and self.hardware_connected_at is not None:
            # Only log/notify the initial transition once.
            if not self._hardware_ready_reported:
                self._hardware_ready_reported = True
                self._record("HARDWARE_READY", "INFO", "ESP32 heartbeat/data received")
                self.notify_callback("HARDWARE READY", "ESP32 is communicating")

    def hardware_disconnected(self, reason: str = "ESP32 disconnected") -> None:
        """Fail closed when the serial link is intentionally or unexpectedly lost."""
        if not self.hardware_link_connected:
            return
        uid = self.authorized_card_uid
        self.hardware_link_connected = False
        self.hardware_connected_at = None
        self.last_hardware_message_at = None
        self.hardware_presence_timeout_enabled = False
        self.hardware_fault_active = False
        self.authorized_card_uid = None
        self.last_card_seen_at = None
        self.pending_lock_at = None
        self._hardware_ready_reported = False
        self._record("HARDWARE_DISCONNECTED", "DENIED", reason, uid)
        self.notify_callback("HARDWARE DISCONNECTED", reason + "; authorization cleared")
        self._request_lock("Hardware communication lost; failing closed", uid)

    def _check_hardware_watchdog(self) -> None:
        if not self.hardware_link_connected or self.hardware_fault_active:
            return
        reference_time = self.last_hardware_message_at
        if reference_time is None:
            reference_time = self.hardware_connected_at
        if reference_time is None:
            return
        if self.clock() - reference_time >= self.hardware_heartbeat_timeout_seconds:
            uid = self.authorized_card_uid
            self.hardware_fault_active = True
            self.authorized_card_uid = None
            self.last_card_seen_at = None
            self.pending_lock_at = None
            self._record(
                "HARDWARE_HEARTBEAT_TIMEOUT", "DENIED",
                f"No ESP32 data received for {self.hardware_heartbeat_timeout_seconds:.1f} seconds; authorization cleared",
                uid,
            )
            self.notify_callback("HARDWARE FAULT", "ESP32 communication timeout; authorization cleared")
            self._request_lock("ESP32 communication timeout; failing closed", uid)

    # ---------- NFC and proximity events ----------

    def set_real_lock(self, enabled: bool) -> None:
        self.real_lock_enabled = enabled
        mode = "REAL WINDOWS LOCK ENABLED" if enabled else "SIMULATION MODE"
        self._record("LOCK_MODE", "INFO", mode)
        self.notify_callback(mode, "Lock actions will " + ("lock Windows." if enabled else "be simulated."))

    def card_present(self, card_uid: str) -> None:
        uid = self._normalize_uid(card_uid)
        if not uid:
            self._record("INVALID_CARD_EVENT", "DENIED", "Empty or invalid card UID received")
            self.notify_callback("INVALID CARD", "No usable NFC card UID was received")
            return

        if not self.database.is_authorized(uid, self.laptop_id):
            self.authorized_card_uid = None
            self.last_card_seen_at = None
            self.pending_lock_at = None
            if self._last_denied_uid != uid:
                self._record("UNAUTHORIZED_CARD", "DENIED", f"Card {uid} is not authorized for {self.laptop_id}", uid)
                self._last_denied_uid = uid
            self.notify_callback("UNAUTHORIZED CARD", f"Card {uid} is not permitted for {self.laptop_id}")
            self._request_lock("Unauthorized NFC card detected", uid)
            return

        is_new_presence = self.authorized_card_uid != uid or self.pending_lock_at is not None
        self.authorized_card_uid = uid
        self.last_card_seen_at = self.clock()
        self.pending_lock_at = None
        self._last_denied_uid = None
        # A new authorized session should be eligible for a new lock request.
        if is_new_presence:
            self._last_lock_at = None
            self._record("AUTHORIZED_CARD", "ALLOWED", f"Authorized card {uid} detected", uid)
            self.notify_callback("AUTHORIZED", f"Card {uid} is authorized for {self.laptop_id}")

    def card_removed(self) -> None:
        if self.authorized_card_uid is None:
            self._record("CARD_REMOVED", "INFO", "No authorized card was present")
            self.notify_callback("NO AUTHORIZED CARD", "Waiting for an authorized identity card")
            return

        uid = self.authorized_card_uid
        self.authorized_card_uid = None
        self.last_card_seen_at = None
        self.pending_lock_at = self.clock() + self.removal_grace_seconds
        self._record("CARD_REMOVED", "PENDING", f"Card {uid} removed; lock scheduled after grace period", uid)
        self.notify_callback(
            "CARD REMOVED",
            f"Laptop will lock in {self.removal_grace_seconds:.0f} seconds unless an authorized card returns",
        )

    def motion_detected(self) -> None:
        if self._has_authorized_presence():
            self._record("MOTION", "ALLOWED", "Movement detected while an authorized card is present", self.authorized_card_uid)
            self.notify_callback("AUTHORIZED PRESENCE", "Movement detected; authorized card is present")
        else:
            self._record("MOTION", "DENIED", "Movement detected without an authorized card")
            self.notify_callback("UNAUTHORIZED PRESENCE", "Movement detected with no authorized card")
            self._request_lock("Motion detected without an authorized card", None)

    # ---------- Timers ----------

    def check_presence_timeout(self) -> None:
        """Fallback for readers that repeat CARD_PRESENT while a card remains in range."""
        if not self.hardware_presence_timeout_enabled or self.authorized_card_uid is None:
            return
        if self.last_card_seen_at is None:
            return
        if self.clock() - self.last_card_seen_at >= self.presence_timeout_seconds:
            self.card_removed()

    def tick(self) -> None:
        """Call periodically from the UI event loop (e.g. every 200–300 ms)."""
        self._check_hardware_watchdog()
        self.check_presence_timeout()
        if self.pending_lock_at is not None and self.clock() >= self.pending_lock_at:
            self.pending_lock_at = None
            self._request_lock("Authorized card was removed", None)

    # ---------- Internal helpers ----------

    def _has_authorized_presence(self) -> bool:
        return self.authorized_card_uid is not None and self.pending_lock_at is None and not self.hardware_fault_active

    @staticmethod
    def _normalize_uid(card_uid: str) -> str:
        return "".join(ch for ch in (card_uid or "").upper().strip() if ch.isalnum())

    def _request_lock(self, reason: str, card_uid: Optional[str]) -> None:
        now = self.clock()
        if self._last_lock_at is not None and now - self._last_lock_at < 2.0:
            return
        self._last_lock_at = now
        if self.real_lock_enabled:
            try:
                self.lock_callback()
                result = "LOCK_SENT"
                message = reason + " — Windows lock command sent"
            except Exception as exc:  # Keep the UI alive if OS locking fails.
                result = "LOCK_ERROR"
                message = reason + f" — lock failed: {exc}"
        else:
            result = "SIMULATED_LOCK"
            message = reason + " — simulation only; Windows was not locked"
        self._record("LOCK_REQUEST", result, message, card_uid)
        self.notify_callback("LOCK REQUESTED", message)

    def _record(self, event_type: str, result: str, message: str, card_uid: Optional[str] = None) -> None:
        self.database.add_event(self.laptop_id, event_type, result, message, card_uid)
