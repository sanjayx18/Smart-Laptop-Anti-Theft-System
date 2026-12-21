from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, ttk
from pathlib import Path

from guard_app.controller import GuardController
from guard_app.database import GuardDatabase
from guard_app.lock_service import WorkstationLocker
from guard_app.serial_reader import SerialReader
from guard_app.admin_window import AdminWindow


APP_DIR = Path(__file__).resolve().parent
DB_PATH = APP_DIR / "data" / "laptop_guard.db"


class LaptopGuardApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("Smart Laptop Anti-Theft Auto-Lock System — v0.3")
        self.root.geometry("980x700")
        self.root.minsize(860, 620)

        self.database = GuardDatabase(DB_PATH)
        self.database.seed_demo_data()
        self.serial_reader: SerialReader | None = None
        self.real_lock_enabled = False
        self.admin_window: AdminWindow | None = None

        laptop_options = self.database.get_laptops()
        self.laptop_map = {f"{name} ({laptop_id})": laptop_id for laptop_id, name in laptop_options}
        first_laptop = next(iter(self.laptop_map)) if self.laptop_map else "Laptop A (LAPTOP-A)"
        self.laptop_var = tk.StringVar(value=first_laptop)
        self.port_var = tk.StringVar(value="COM3")
        self.baud_var = tk.StringVar(value="115200")
        self.card_var = tk.StringVar(value="04A1B2C3")
        self.status_var = tk.StringVar(value="SIMULATION MODE — waiting for an event")
        self.detail_var = tk.StringVar(value="No authorized card detected")
        self.mode_var = tk.StringVar(value="Lock mode: SIMULATION (safe)")
        self.hardware_status_var = tk.StringVar(value="Hardware: DISCONNECTED")

        current_laptop_id = self.laptop_map.get(first_laptop, "LAPTOP-A")
        self.controller = GuardController(
            database=self.database,
            laptop_id=current_laptop_id,
            lock_callback=WorkstationLocker.lock,
            notify_callback=self._on_controller_update,
            real_lock_enabled=False,
        )

        self._build_ui()
        self._refresh_events()
        self._schedule_tick()
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

    def _build_ui(self) -> None:
        outer = ttk.Frame(self.root, padding=16)
        outer.pack(fill="both", expand=True)

        title = ttk.Label(outer, text="SMART LAPTOP GUARD", font=("Segoe UI", 20, "bold"))
        title.pack(anchor="w")
        subtitle = ttk.Label(
            outer,
            text="NFC-based team authorization  •  Proximity monitoring  •  Automatic lock",
            foreground="#555555",
        )
        subtitle.pack(anchor="w", pady=(2, 14))

        status_frame = ttk.LabelFrame(outer, text="System status", padding=12)
        status_frame.pack(fill="x", pady=(0, 12))
        ttk.Label(status_frame, textvariable=self.status_var, font=("Segoe UI", 12, "bold")).pack(anchor="w")
        ttk.Label(status_frame, textvariable=self.detail_var, wraplength=900).pack(anchor="w", pady=(5, 0))
        ttk.Label(status_frame, textvariable=self.mode_var, foreground="#555555").pack(anchor="w", pady=(8, 0))
        ttk.Label(status_frame, textvariable=self.hardware_status_var, foreground="#555555").pack(anchor="w", pady=(4, 0))

        settings = ttk.LabelFrame(outer, text="Laptop and hardware connection", padding=12)
        settings.pack(fill="x", pady=(0, 12))
        row1 = ttk.Frame(settings)
        row1.pack(fill="x")
        ttk.Label(row1, text="Protected laptop:").pack(side="left")
        self.laptop_box = ttk.Combobox(row1, textvariable=self.laptop_var, values=list(self.laptop_map), state="readonly", width=28)
        self.laptop_box.pack(side="left", padx=(8, 10))
        self.laptop_box.bind("<<ComboboxSelected>>", self._on_laptop_changed)
        ttk.Label(row1, text="Serial port:").pack(side="left")
        ttk.Entry(row1, textvariable=self.port_var, width=10).pack(side="left", padx=(8, 12))
        ttk.Label(row1, text="Baud:").pack(side="left")
        ttk.Entry(row1, textvariable=self.baud_var, width=9).pack(side="left", padx=(8, 12))
        self.connect_button = ttk.Button(row1, text="Connect ESP32", command=self._toggle_serial)
        self.connect_button.pack(side="left")
        ttk.Button(settings, text="Manage teams & members", command=self._open_admin).pack(anchor="w", pady=(9, 0))

        simulation = ttk.LabelFrame(outer, text="Software testing — simulate hardware events", padding=12)
        simulation.pack(fill="x", pady=(0, 12))
        card_row = ttk.Frame(simulation)
        card_row.pack(fill="x", pady=(0, 9))
        ttk.Label(card_row, text="NFC card UID:").pack(side="left")
        ttk.Entry(card_row, textvariable=self.card_var, width=22).pack(side="left", padx=8)
        ttk.Button(card_row, text="Scan entered card", command=self._simulate_entered_card).pack(side="left", padx=(0, 8))
        ttk.Button(card_row, text="Authorized card A1", command=lambda: self.controller.card_present("04A1B2C3")).pack(side="left", padx=(0, 8))
        ttk.Button(card_row, text="Unauthorized card B1", command=lambda: self.controller.card_present("04B1C2D3")).pack(side="left")

        event_row = ttk.Frame(simulation)
        event_row.pack(fill="x")
        ttk.Button(event_row, text="Simulate card removed", command=self.controller.card_removed).pack(side="left", padx=(0, 8))
        ttk.Button(event_row, text="Simulate motion", command=self.controller.motion_detected).pack(side="left", padx=(0, 8))
        ttk.Button(event_row, text="Enable real Windows lock…", command=self._enable_real_lock).pack(side="left", padx=(12, 8))
        ttk.Button(event_row, text="Return to simulation", command=self._disable_real_lock).pack(side="left")

        info = ttk.Label(
            outer,
            text=("Demo cards: 04A1B2C3 and 04A1B2C4 belong to Team A; 04B1C2D3 belongs to Team B. "
                  "These are sample UIDs only — replace them with the UIDs read from your own cards later."),
            wraplength=930,
            foreground="#555555",
        )
        info.pack(anchor="w", pady=(0, 12))

        events_frame = ttk.LabelFrame(outer, text="Recent security events", padding=10)
        events_frame.pack(fill="both", expand=True)
        columns = ("time", "laptop", "event", "card", "result", "message")
        self.events_tree = ttk.Treeview(events_frame, columns=columns, show="headings", height=11)
        headings = {
            "time": "Time", "laptop": "Laptop", "event": "Event",
            "card": "Card UID", "result": "Result", "message": "Details",
        }
        widths = {"time": 145, "laptop": 90, "event": 135, "card": 105, "result": 115, "message": 330}
        for col in columns:
            self.events_tree.heading(col, text=headings[col])
            self.events_tree.column(col, width=widths[col], minwidth=70, anchor="w")
        yscroll = ttk.Scrollbar(events_frame, orient="vertical", command=self.events_tree.yview)
        self.events_tree.configure(yscrollcommand=yscroll.set)
        self.events_tree.pack(side="left", fill="both", expand=True)
        yscroll.pack(side="right", fill="y")

        footer = ttk.Label(
            outer,
            text="Safety: real Windows locking is OFF by default. Hardware loss/heartbeat timeout clears authorization and requests a lock. The app never unlocks Windows.",
            foreground="#8a4b08",
        )
        footer.pack(anchor="w", pady=(10, 0))

    def _on_controller_update(self, status: str, detail: str) -> None:
        # Controller callbacks from serial input are marshalled onto Tk's UI thread.
        self.root.after(0, lambda: self._apply_status(status, detail))
        self.root.after(0, self._refresh_events)

    def _apply_status(self, status: str, detail: str) -> None:
        self.status_var.set(status)
        self.detail_var.set(detail)
        upper_status = status.upper()
        if upper_status.startswith("HARDWARE"):
            self.hardware_status_var.set("Hardware: " + status)

    def _simulate_entered_card(self) -> None:
        uid = self.card_var.get().strip()
        if not uid:
            messagebox.showwarning("Missing card UID", "Enter a card UID first.")
            return
        self.controller.card_present(uid)

    def _open_admin(self) -> None:
        if self.admin_window is not None and self.admin_window.window.winfo_exists():
            self.admin_window.window.lift()
            return
        self.admin_window = AdminWindow(self.root, self.database, self._refresh_laptop_options)

    def _refresh_laptop_options(self) -> None:
        previous_id = self.controller.laptop_id
        laptop_options = self.database.get_laptops()
        self.laptop_map = {f"{name} ({laptop_id})": laptop_id for laptop_id, name in laptop_options}
        self.laptop_box.configure(values=list(self.laptop_map))
        selected_label = next((label for label, laptop_id in self.laptop_map.items() if laptop_id == previous_id), None)
        if selected_label is None:
            selected_label = next(iter(self.laptop_map), "")
        self.laptop_var.set(selected_label)
        new_id = self.laptop_map.get(selected_label)
        if new_id:
            self.controller.set_laptop(new_id)
            self.controller.revalidate_authorized_card()
        self._refresh_events()

    def _on_laptop_changed(self, _event=None) -> None:
        laptop_id = self.laptop_map.get(self.laptop_var.get())
        if laptop_id:
            self.controller.set_laptop(laptop_id)

    def _enable_real_lock(self) -> None:
        if not messagebox.askyesno(
            "Enable real Windows locking?",
            "When enabled, a security event can lock your actual Windows session.\n\n"
            "Save your work first. You will need your normal Windows sign-in to return.\n\nEnable real locking?",
        ):
            return
        self.real_lock_enabled = True
        self.controller.set_real_lock(True)
        self.mode_var.set("Lock mode: REAL WINDOWS LOCK ENABLED")

    def _disable_real_lock(self) -> None:
        self.real_lock_enabled = False
        self.controller.set_real_lock(False)
        self.mode_var.set("Lock mode: SIMULATION (safe)")

    def _toggle_serial(self) -> None:
        if self.serial_reader is not None:
            self.controller.hardware_disconnected("ESP32 disconnected by user")
            self.serial_reader.stop()
            self.serial_reader = None
            self.connect_button.configure(text="Connect ESP32")
            self._apply_status("SIMULATION MODE", "ESP32 disconnected; authorization cleared")
            return

        try:
            baud = int(self.baud_var.get().strip())
            if baud <= 0:
                raise ValueError
            reader = SerialReader(
                port=self.port_var.get().strip(),
                baud_rate=baud,
                on_line=lambda line: self.root.after(0, lambda: self._handle_serial_line(line)),
                on_error=lambda error: self.root.after(0, lambda: self._serial_error(error)),
            )
            reader.start()
            self.serial_reader = reader
            self.controller.hardware_connected()
            self.connect_button.configure(text="Disconnect ESP32")
            self._apply_status("HARDWARE CONNECTING", f"Listening on {self.port_var.get().strip()} at {baud} baud; waiting for ESP32 heartbeat")
        except Exception as exc:
            messagebox.showerror("Serial connection failed", str(exc))

    def _handle_serial_line(self, line: str) -> None:
        """Supported protocol: CARD_PRESENT:<UID>, CARD_REMOVED, MOTION, HEARTBEAT."""
        normalized = line.strip()
        if not normalized:
            return
        upper = normalized.upper()
        if upper.startswith("CARD_PRESENT:"):
            self.controller.hardware_message_received()
            self.controller.card_present(normalized.split(":", 1)[1])
        elif upper.startswith("CARD_PRESENT,"):
            self.controller.hardware_message_received()
            self.controller.card_present(normalized.split(",", 1)[1])
        elif upper == "CARD_REMOVED":
            self.controller.hardware_message_received()
            self.controller.card_removed()
        elif upper == "MOTION":
            self.controller.hardware_message_received()
            self.controller.motion_detected()
        elif upper == "HEARTBEAT":
            self.controller.hardware_message_received()
        else:
            self.database.add_event(self.controller.laptop_id, "SERIAL_UNKNOWN", "INFO", f"Unrecognized hardware message: {normalized}")
            self._refresh_events()

    def _serial_error(self, error: str) -> None:
        if self.serial_reader is not None:
            self.controller.hardware_disconnected(f"Serial communication error: {error}")
            self.serial_reader.stop()
            self.serial_reader = None
            self.connect_button.configure(text="Connect ESP32")
        self._apply_status("SERIAL ERROR", error)
        messagebox.showerror("ESP32 communication error", error)

    def _refresh_events(self) -> None:
        for item in self.events_tree.get_children():
            self.events_tree.delete(item)
        for event in self.database.recent_events(80):
            self.events_tree.insert(
                "", "end",
                values=(event["event_time"], event["laptop_id"], event["event_type"],
                        event["card_uid"] or "—", event["result"], event["message"]),
            )

    def _schedule_tick(self) -> None:
        self.controller.tick()
        self.root.after(250, self._schedule_tick)

    def _on_close(self) -> None:
        if self.serial_reader is not None:
            self.controller.hardware_disconnected("Application closing; hardware monitoring stopped")
            self.serial_reader.stop()
            self.serial_reader = None
        self.root.destroy()


def main() -> None:
    root = tk.Tk()
    try:
        style = ttk.Style()
        if "vista" in style.theme_names():
            style.theme_use("vista")
    except Exception:
        pass
    LaptopGuardApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
