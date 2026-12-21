from __future__ import annotations

import threading
from typing import Callable, Optional


class SerialReader:
    """Background serial reader. Requires pyserial; callbacks run on its worker thread."""

    def __init__(
        self,
        port: str,
        baud_rate: int,
        on_line: Callable[[str], None],
        on_error: Callable[[str], None],
    ):
        self.port = port
        self.baud_rate = baud_rate
        self.on_line = on_line
        self.on_error = on_error
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._serial = None

    def start(self) -> None:
        try:
            import serial  # type: ignore
        except ImportError as exc:
            raise RuntimeError("PySerial is not installed. Run: pip install -r requirements.txt") from exc

        self._serial = serial.Serial(self.port, self.baud_rate, timeout=1)
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._read_loop, name="NFC-Serial-Reader", daemon=True)
        self._thread.start()

    def _read_loop(self) -> None:
        try:
            while not self._stop_event.is_set() and self._serial is not None:
                raw = self._serial.readline()
                if raw:
                    line = raw.decode("utf-8", errors="replace").strip()
                    if line:
                        self.on_line(line)
        except Exception as exc:
            if not self._stop_event.is_set():
                self.on_error(str(exc))

    def stop(self) -> None:
        self._stop_event.set()
        if self._serial is not None:
            try:
                self._serial.close()
            except Exception:
                pass
            self._serial = None
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.5)
