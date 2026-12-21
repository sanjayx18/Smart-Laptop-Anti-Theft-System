# Smart Laptop Anti-Theft Auto-Lock System

## Project Overview
The Smart Laptop Anti-Theft Auto-Lock System is a team-based laptop security solution designed to protect confidential project information during company competitions and collaborative environments.

The system uses NFC-based authentication to verify authorized team members and automatically requests a laptop lock when unauthorized access or suspicious activity is detected.

## Key Features
- Team-based NFC authentication.
- Authorized and unauthorized card detection.
- Automatic lock requests.
- Motion detection using a PIR sensor.
- Security alerts using LEDs and a buzzer.
- Event logging using SQLite.
- ESP32 and Python communication.

## Technologies Used
- **Hardware:** ESP32, PN532 NFC Reader, PIR Sensor, LEDs, Buzzer.
- **Programming:** Python, Arduino IDE.
- **Database:** SQLite.
- **Libraries:** PySerial, Tkinter.

## System Architecture
1. NFC reader scans the member's card.
2. ESP32 sends the card information to the Python application.
3. Python verifies the card against the registered team database.
4. The system checks authorization and sensor events.
5. If unauthorized activity is detected, the application requests a laptop lock and records the event.

## Project Status
**Software Prototype:** Developed.

**Hardware Integration:** In progress.

## Future Enhancements
- Stronger cryptographic NFC authentication.
- Improved real-time security monitoring.
- Additional security notifications.
- Enhanced hardware integration.

## Disclaimer
This project is a prototype for educational purposes. NFC card UID verification is not equivalent to high-security cryptographic authentication.

## Author
Developed as a student cybersecurity project.
