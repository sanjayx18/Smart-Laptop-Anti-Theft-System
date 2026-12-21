# Smart Laptop Guard — v0.3

A Windows desktop prototype for team-based laptop access control using NFC identity cards, proximity-event monitoring, and automatic lock requests.

## What's new in v0.3

The security monitoring engine now includes hardware-link health checks and fail-safe handling:

- The app expects ESP32 heartbeat/data messages while the serial connection is open.
- If no valid message arrives within 5 seconds, the controller records a hardware heartbeat timeout, clears authorization, and requests a lock.
- If the serial link disconnects or the user disconnects it, authorization is cleared and a lock is requested.
- When communication resumes after a timeout, the app requires a fresh NFC scan; it does not restore the old authorization automatically.
- Switching the protected-laptop profile while a card is authorized clears the previous authorization and requests a lock.
- The dashboard displays hardware connection/health status.

## Retained features from v0.2

The administration window lets an administrator:

- Create teams and update team names.
- Delete a team only when no laptops or members are assigned to it.
- Add laptops and assign/reassign them to teams.
- Delete a laptop.
- Register members and assign NFC card UIDs.
- Edit a member's name, team, and card UID by selecting their row.
- Activate or deactivate a member's NFC card access.
- Delete a member and their card assignment.
- Refresh the protected-laptop selector when laptop assignments change.

The simulation mode, SQLite event history, Windows lock integration, and optional ESP32 serial listener are retained.

## Requirements

- Windows 10/11 recommended (the actual workstation lock feature is Windows-only).
- Python 3.10 or newer.
- Tkinter (normally included with the standard Windows Python installer).
- PySerial (installed from `requirements.txt`).

## Run the application

Open Command Prompt in this folder and run:

```bat
py -m venv .venv
.venv\Scripts\activate
python -m pip install -r requirements.txt
python main.py
```

You can also double-click `run_windows.bat` after Python is installed.

The application creates `data/laptop_guard.db` automatically and inserts demonstration teams/cards on the first run if the database has no teams.

## Upgrade from v0.2 without losing your data

1. Close the v0.2 application.
2. Make a backup copy of `v0.2\data\laptop_guard.db`.
3. Extract v0.3 into its own folder.
4. Copy the backed-up `laptop_guard.db` into `v0.3\data\` (create the `data` folder if it does not exist).
5. Run v0.3. It uses the same SQLite schema as v0.2, so your teams, members, cards, laptops and event history remain compatible.

Do not delete the old database until you have confirmed v0.3 opens and your records are present.

## Demonstration NFC UIDs

These are sample values for software testing only, not the UIDs of your physical cards.

| Card UID | Member | Team | LAPTOP-A | LAPTOP-B |
|---|---|---|---|---|
| `04A1B2C3` | Demo Member A1 | Team A | Allowed | Denied |
| `04A1B2C4` | Demo Member A2 | Team A | Allowed | Denied |
| `04B1C2D3` | Demo Member B1 | Team B | Denied | Allowed |

Use **Manage teams & members** to add your own records. Selecting a member in the list loads their details into the form. Save changes using **Add / Save member**.

An empty NFC UID removes that member's previous card assignment. Deactivating a card revokes its access without deleting the member record.

## Hardware simulation

The app starts in safe simulation mode. It can simulate:

- Authorized and unauthorized NFC card scans.
- Card removal and the configured grace period.
- Motion detection.

A simulated lock request is recorded but does not lock Windows. Keep simulation mode enabled while developing and testing.

## Optional real Windows lock

Save your work first. Click **Enable real Windows lock…** and confirm. After that, a lock-triggering event calls the Windows `LockWorkStation` API. You must use your normal Windows sign-in to return. Click **Return to simulation** to disable real locking.

The app never unlocks Windows or bypasses the Windows password. Do not enable real locking until all simulation scenarios work as expected.

## ESP32 serial protocol

Set the correct COM port (for example `COM3`) and baud rate (`115200`), then click **Connect ESP32**.

The ESP32 firmware should send newline-terminated UTF-8 messages:

```text
CARD_PRESENT:04A1B2C3
CARD_REMOVED
MOTION
HEARTBEAT
```

- Send `HEARTBEAT` periodically even when no card is present (recommended every 1 second). The app expects at least one valid ESP32 message within 5 seconds of connection and throughout monitoring.
- Send `CARD_PRESENT:<UID>` repeatedly while the card remains in the reader's field (roughly every 500–1000 ms).
- Send `CARD_REMOVED` after the card has not been read for a short debounce period.
- Send `MOTION` when the PIR sensor detects movement; send on a rising edge or with controlled repetition, not continuously.
- The app uses repeated card-present messages and a separate 3-second timeout to detect when the card disappears while hardware is connected. A 2-second grace period is then applied before the lock request.
- If the hardware stops communicating, the app fails closed: it clears card authorization and requests a lock. Once communication returns, a fresh authorized card scan is required.
- Disconnecting the hardware or closing the application while the serial link is active also clears authorization and requests a lock.

Confirm the UID format using the actual NFC reader/card combination before replacing the demo values.

## Run automated tests

From this folder:

```bat
python -m unittest discover -s tests -v
```

The tests cover authorization decisions, card-removal behavior, hardware heartbeat/disconnection handling, team/laptop/member database management, and card deactivation.

## Important security and prototype limitations

- A passive NFC card proves only that a compatible card is within reader range; it does not prove that the card owner is physically beside the laptop.
- A PIR sensor detects movement, not identity. This prototype locks when motion is detected without an authorized card presence.
- Basic NFC UID allowlisting is suitable for a classroom prototype, not high-security corporate authentication. Some card UIDs can be copied or emulated. A production design should use cryptographic smart-card authentication.
- Place the reader where the authorized member can keep their card in range while working. If the card is left beside the laptop after its owner walks away, this version cannot detect that the owner has left.
- Real workstation locking is Windows-only. The application does not automatically unlock the session.
- The current project protects the Windows session where the application is running. Selecting a different laptop in the dashboard is a test/profile selection; it does not remotely lock another physical computer.

## Project structure

```text
smart_laptop_guard/
  main.py                  # Tkinter main dashboard (v0.3)
  guard_app/
    admin_window.py        # Team, laptop, member and card management UI
    controller.py          # Security decision engine + hardware watchdog
    database.py            # SQLite database and management operations
    lock_service.py        # Windows workstation lock integration
    serial_reader.py       # ESP32 serial input listener
  data/                    # Local SQLite database is created here
  tests/
    test_admin_database.py
    test_controller.py
  requirements.txt
  run_windows.bat
```
