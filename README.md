# Wood Stove Monitor

A Raspberry Pi–powered IoT monitoring system for a residential wood stove. It measures stove surface temperature in real time, records historical readings, and sends configurable phone alerts when the stove cools below a selected threshold.

The project was developed to solve a practical problem: knowing when a wood-burning stove needs more fuel before the house becomes cold. It is designed as a **monitoring and notification system**, not a combustion controller.

**Hardware:** Raspberry Pi 3 Model B · MAX31855 · K-type thermocouple  
**Software:** Python · SQLite · HTML/CSS/JavaScript · ntfy · systemd

## Features

- Real-time stove surface temperature and temperature trend in Fahrenheit.
- Local, responsive web dashboard with no external frontend dependencies.
- Configurable warning and critical temperature thresholds, alert delay, pause/resume, and acknowledgment.
- Historical graphs with 5-minute, 1-hour, 24-hour, 7-day, and 30-day time ranges.
- Historical minimum, maximum, average, and valid reading counts.
- Persistent SQLite storage for temperature history and settings.
- ntfy push notifications for low temperature, critical temperature, recovery, and sensor failure.
- Individual notification preferences and a dashboard test notification button.
- Raspberry Pi health monitoring: CPU temperature, CPU utilization, RAM and disk usage, service uptime, Wi-Fi signal, and sensor connectivity.
- Automatic startup and restart after a service failure using systemd.
- Local monitoring continues without an internet connection; remote push notifications require connectivity to ntfy.

<!-- Optional: add screenshots after capturing them from your own dashboard.
Create docs/images/ and add sanitized dashboard and history screenshots:
![Dashboard](docs/images/dashboard.png)
![Temperature history](docs/images/history.png)
-->

## System architecture

```mermaid
flowchart LR
    T["K-type surface thermocouple"] --> A["MAX31855 amplifier"]
    A -->|"SPI"| S["Python monitoring service"]
    R["Pi system metrics"] --> S
    S -->|"Read and write"| DB[("SQLite database")]
    S -->|"Local HTTP / JSON API"| W["Web dashboard"]
    S -->|"HTTPS event notifications"| N["ntfy.sh"]
    N --> P["Phone notifications"]
    D["systemd"] -->|"Starts and supervises"| S
```

The MAX31855 digitizes the thermocouple signal over SPI. A Python backend samples the sensor, calculates the temperature trend, evaluates alert conditions, and records readings in SQLite. The web interface consumes JSON endpoints rather than reading hardware directly.

Separate background threads handle sensor sampling, Raspberry Pi resource metrics, and outgoing notifications. Network delays in the notification service do not block normal sensor polling.

## Hardware

| Component | Purpose |
|---|---|
| Raspberry Pi 3 Model B V1.2 | Hosts the monitoring service and web dashboard |
| MAX31855 K-type thermocouple breakout | Thermocouple conversion and cold-junction compensation |
| Ungrounded K-type surface thermocouple | Measures the stove exterior |
| Solderless breadboard and jumper wires | Prototype connections |
| microSD card and suitable Raspberry Pi power supply | OS, persistent storage, and power |

The prototype uses a washer-style stainless steel thermocouple with a long cable, allowing the Raspberry Pi to remain away from the stove.

### MAX31855 wiring

The following connections use the Raspberry Pi's **physical header pin numbers** and BCM GPIO names.

| MAX31855 pin | Raspberry Pi physical pin | BCM / function |
|---|---:|---|
| GND | 6 | Ground |
| VCC | 1 | 3.3 V |
| DO | 21 | GPIO 9 / SPI0 MISO |
| CS | 24 | GPIO 8 / SPI0 CE0 |
| CLK | 23 | GPIO 11 / SPI0 SCLK |

Connect the ungrounded K-type thermocouple to the amplifier's positive and negative thermocouple terminals, following the sensor's polarity markings. This project uses SPI bus 0, device 0, mode 0, and a 100 kHz clock.

Disconnect power before wiring or changing connections. Verify your individual breakout's 3.3 V compatibility and use the printed pin labels; do not connect 5 V signals to Raspberry Pi GPIO. Test the probe at room temperature before installing it.

## Technology stack

| Layer | Technology |
|---|---|
| Embedded hardware | Raspberry Pi OS, SPI, MAX31855 |
| Backend | Python 3, standard-library HTTP server, threading, spidev |
| Database | SQLite |
| Frontend | HTML5, CSS3, vanilla JavaScript, Canvas charts |
| Notifications | ntfy over HTTPS |
| Deployment | Linux, systemd, SSH |
| Network | Local HTTP on port 8000 |

## Getting started

### 1. Prepare the Raspberry Pi

Install Raspberry Pi OS (32-bit was used for the prototype), connect to the home network, and enable SSH if desired. Run the following commands on the Pi:

```bash
sudo apt update
sudo apt install -y git python3 python3-spidev sqlite3
sudo raspi-config nonint do_spi 0
```

If needed, reboot and check that the SPI device is available:

```bash
ls /dev/spidev*
```

The monitoring service uses `/dev/spidev0.0`. Ensure the service user has permission to access it.

### 2. Clone the repository

```bash
cd ~
git clone https://github.com/lmcgraw1/WoodStoveMonitor.git WoodStoveMonitor
cd WoodStoveMonitor
```

Use a new directory if an existing installation is already present. If the repository is private, authenticate using your own GitHub credentials; do not place tokens in command URLs.

### 3. Verify the temperature sensor

After verifying the wiring, run the included sensor test if available:

```bash
python3 test_sensor.py
```

Confirm that readings are plausible at room temperature and respond to gently warming the sensor. Stop the test with Ctrl+C before starting the server so that the SPI device is not used by both processes.

### 4. Run the dashboard

```bash
python3 dev_server.py
```

Find the Raspberry Pi's network address:

```bash
hostname -I
```

On another device connected to the same trusted network, open:

```text
http://<raspberry-pi-ip>:8000/
```

If the Pi's hostname is configured as `woodstove` and local hostname resolution is available, use `http://woodstove.local:8000/`.

The SQLite database is created automatically alongside the backend. Stop the manual server with Ctrl+C before configuring automatic startup.

## Phone notifications

This project sends push notifications using [ntfy](https://ntfy.sh/). The dashboard remains on the local network; only notification requests are sent to the external service.

1. Install the ntfy app on your iOS or Android device.
2. Generate a random topic on the Raspberry Pi:

   ```bash
   python3 -c "import secrets; print('woodstove-' + secrets.token_hex(16))"
   ```

3. Subscribe to that topic in the ntfy app using the `ntfy.sh` server.
4. Create a protected environment file:

   ```bash
   sudo touch /etc/woodstove.env
   sudo chmod 600 /etc/woodstove.env
   sudo nano /etc/woodstove.env
   ```

   For a fresh installation, enter:

   ```ini
   NTFY_TOPIC=YOUR_RANDOM_TOPIC
   ```

   If the file already exists, preserve any other settings and update only the topic as needed.

The systemd service below loads this file. After starting the service, use the dashboard's **Send test notification** button to verify delivery on your phone.

For a quick manual test, replace the placeholder locally:

```bash
curl -H "Title: Wood Stove Monitor" \
     -d "Notification test" \
     https://ntfy.sh/YOUR_RANDOM_TOPIC
```

A random public topic reduces the likelihood of discovery, but is not authentication. Do not share or commit the topic. Hosted ntfy receives the notification contents; authenticated topics would be a future security improvement.

## Automatic startup with systemd

Create the service:

```bash
sudo nano /etc/systemd/system/woodstove.service
```

Example configuration for the original prototype. Replace `woodstove` and the paths with your own Linux username and installation path as necessary.

```ini
[Unit]
Description=Wood Stove Temperature Monitor
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=woodstove
WorkingDirectory=/home/woodstove/WoodStoveMonitor
ExecStart=/usr/bin/python3 /home/woodstove/WoodStoveMonitor/dev_server.py
EnvironmentFile=-/etc/woodstove.env
Restart=always
RestartSec=5
Environment=PYTHONUNBUFFERED=1

[Install]
WantedBy=multi-user.target
```

Enable and start the service:

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now woodstove
sudo systemctl status woodstove --no-pager
```

Useful commands:

```bash
sudo systemctl restart woodstove
sudo systemctl stop woodstove
sudo journalctl -u woodstove -n 50 --no-pager
```

Use systemd to manage the server instead of starting additional copies manually. This avoids competing access to SPI and conflicts on port 8000.

## Dashboard and alert logic

| State | Meaning |
|---|---|
| NORMAL | Temperature is at or above the configured warning threshold |
| WARNING | Temperature is below the warning threshold, including the critical delay period |
| CRITICAL | Temperature has remained below the critical threshold for the configured delay |
| ACKNOWLEDGED | A critical alert has been acknowledged |
| PAUSED | Monitoring alerts have been paused |
| ERROR | Sensor data is unavailable or invalid |

Notification types can be enabled independently. A short debounce suppresses transient state changes; failed notification attempts are retried while the corresponding event remains active. The ntfy test button reports request acceptance, which is not proof that a phone received the notification.

**Default software settings (illustrative only):** warning 300°F, critical 250°F, critical delay 300 seconds. Configure these for the actual stove and sensor location. The current alert logic does not automatically distinguish an intentionally cold stove from a stove that needs fuel; pause monitoring when the stove is not in use.

## Data storage and system health

| Metric | Collection behavior |
|---|---|
| Stove temperature | Approximately every second |
| Historical sample | Approximately every 30 seconds |
| History retention | 30 days |
| Dashboard refresh | Every 2 seconds |
| Raspberry Pi hardware metrics | Every 2 seconds |

The database stores Unix timestamps and temperatures in the `history` table and persistent configuration in the `settings` table. The long-range history charts aggregate samples into intervals, showing averages and min/max marks while using the available valid samples for summary statistics.

Raspberry Pi resource statistics are live-only and are not recorded in the stove history. The CPU temperature, CPU activity, available RAM, and filesystem capacity are obtained from Linux system files and filesystem statistics.

## API reference

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/api/status` | Live temperatures, alert state, diagnostics, and hardware metrics |
| GET | `/api/temperature` | Alias for live status |
| GET | `/api/history?range=24h` | Historical graph data and statistics |
| GET | `/api/settings` | Current configuration |
| POST | `/api/settings` | Update temperature and monitoring settings |
| POST | `/api/notification-settings` | Update individual notification preferences |
| POST | `/api/test-notification` | Send a test notification |
| POST | `/api/acknowledge` | Acknowledge a critical alert |
| POST | `/api/pause` | Pause automatic monitoring alerts |
| POST | `/api/resume` | Resume automatic monitoring alerts |

Supported history ranges: `5m`, `1h`, `24h`, `7d`, and `30d`. The backend expects JSON request bodies for POST endpoints.

## Project structure

```text
WoodStoveMonitor/
├── README.md
├── .gitignore
├── dev_server.py          # Python monitoring service and REST-style API
├── test_sensor.py         # Standalone SPI sensor diagnostic
└── data/
    ├── index.html         # Main dashboard
    ├── script.js          # Dashboard controls and live updates
    ├── style.css          # Shared responsive styling
    ├── history.html       # Dedicated temperature history page
    └── history.js         # Historical charts and statistics
```

`temperatures.sqlite3` is generated at runtime and should not be committed. The systemd service and ntfy environment file are installed separately in `/etc/`.

## Troubleshooting

| Symptom | Check |
|---|---|
| Sensor returns 32°F or all-zero/all-one raw SPI frames | Verify SPI, power, breadboard orientation, and each signal wire |
| Dashboard not accessible from another device | Confirm the Pi's LAN IP, service status, network permissions, and port 8000 |
| Address already in use | Stop the manually launched server before starting systemd |
| Notification settings return 404 | Ensure matching frontend and backend versions are installed, then restart the service |
| No ntfy notifications | Verify the configured topic, phone subscription, internet connection, and service logs |
| Settings or hardware fields missing | Restart after uploading the updated backend; refresh the browser |

Useful diagnostics:

```bash
sudo ss -ltnp | grep :8000
curl -s http://localhost:8000/api/status | python3 -m json.tool
vcgencmd measure_temp
sqlite3 temperatures.sqlite3 ".tables"
```

## Security and safety

- Keep the dashboard on a trusted local network. It currently has no authentication or HTTPS listener, and must not be directly exposed to the internet.
- Keep Git credentials, notification topics, private configuration, and local database files out of version control.
- Restrict the ntfy environment file to authorized users. Do not publish private alert contents.
- Keep the Raspberry Pi, breadboard, cables, and power supply outside the stove's required clearances. Only appropriately rated probe materials should reach the stove, following its manufacturer's guidance.
- This is an experimental convenience monitor, not certified safety equipment, not a thermostat that controls combustion, and not a replacement for independent smoke and carbon monoxide alarms. A failed sensor, power outage, or unavailable notification service can prevent alerts.

## Future improvements

- Add physical LED status indicators and optional buzzer.
- Add an independent ambient room temperature and humidity sensor.
- Implement automatic alert arming and disarming for fire cycles.
- Improve authentication and authorized notification delivery.
- Build a permanent enclosure and replace prototype breadboard wiring with secure connections.
- Add automated integration tests and longer-term sensor calibration.

## About the project

Developed by **Luke McGraw**, Computer Science student with a Cyber Security focus at Salisbury University.

This project brings together embedded sensor integration, SPI communication, Linux service administration, backend development, SQL databases, asynchronous processing, local networking, and frontend development to solve a real household monitoring problem.

