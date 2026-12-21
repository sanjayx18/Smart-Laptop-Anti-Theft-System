from __future__ import annotations

import ctypes
import platform


class WorkstationLocker:
    """Locks the current Windows session. Never unlocks the workstation."""

    @staticmethod
    def lock() -> None:
        if platform.system() != "Windows":
            raise RuntimeError("Real workstation locking is currently supported on Windows only.")

        user32 = ctypes.WinDLL("user32", use_last_error=True)
        lock_workstation = user32.LockWorkStation
        lock_workstation.argtypes = []
        lock_workstation.restype = ctypes.c_bool
        if not lock_workstation():
            error_code = ctypes.get_last_error()
            raise OSError(error_code, "Windows LockWorkStation call failed")
