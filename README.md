# Thermal Gateway

Thermal Gateway is a local-first smart-home temperature monitoring prototype
developed for the bachelor’s thesis *Edge Computing for Real-Time Smart Home
Service* at Vilnius University Šiauliai Academy.

A Python gateway processes simulated temperature readings for a living room,
kitchen, and bedroom. The browser dashboard shows each room’s latest reading,
sensor status, active incidents, and simulated cooling state. SQLite stores
readings, events, and evaluation runs locally.

## How it works

- **Temperature alerts.** With the default settings, a reading at or above
  30 °C opens an incident. A fresh reading at or below 28 °C closes it.
  The gap between thresholds keeps one incident open as temperatures fluctuate.
- **Sensor silence.** After 12 seconds without a reading, the gateway marks the
  room’s current temperature as unknown and keeps any active incident open.
- **Simulated cooling.** Automatic mode requests cooling when an incident
  opens. Device confirmation and temperature recovery are recorded as
  separate events.
- **Repeatable evaluation.** The simulator replays scripted scenarios.
  The dashboard displays expected and observed incident counts and exports
  evaluation results as CSV.

## Run locally

The prototype was tested on Windows 11 Pro with Python 3.13.2 and Microsoft
Edge (Chromium). The gateway uses Python’s standard library.

From the folder containing `gateway.py`, run:

```powershell
python gateway.py
```

Open the dashboard at <http://localhost:8766/> and the simulator at
<http://localhost:8766/sim>. On Windows, you can also launch the project
with `Start-Windows.bat`.

To try the prototype, select **Living room** in the simulator, run
**Heat and recovery**, then open the dashboard’s **Evaluation** tab.

## Evaluation results

The thesis evaluation ran six scripted scenarios across three rooms on one
local host. All six produced their expected incident count.

| Measure | Observed range |
|---|---:|
| Gateway decision time | 2.12–12.02 ms |
| Simulated cooling confirmation | 630.42–746.29 ms |

Gateway decision time covers part of the server-side sample handler.
Confirmation time includes the simulated device delay. The evaluation used
simulated sensors and cooling devices. Physical-device performance, browser
display latency, and operation during an internet outage remain unmeasured.

## Project files

| File | Purpose |
|---|---|
| `gateway.py` | Local HTTP server, incident logic, simulator scheduling, and SQLite storage |
| `index.html` | Browser dashboard and simulator interface |
| `Start-Windows.bat` | Windows launcher |
