# VirtualBox Web Service Integration for Home Assistant

[![hacs_badge](https://img.shields.io/badge/HACS-Custom-orange.svg)](https://github.com/hacs/integration)

Control your VirtualBox virtual machines directly from Home Assistant via the VirtualBox Web Service (vboxwebsrv) SOAP API.

## Features

- **Start / Stop VM** – Switch entity to start (resume from saved state) and stop (save state / hibernate) your VM
- **VM State Sensor** – Detailed state: Running, PoweredOff, Saved, Paused, Starting, etc.
- **CPU Usage Sensor** – Real-time CPU usage (%) when VM is running (requires Guest Additions)
- **RAM Usage Sensor** – Real-time RAM usage (MB) when VM is running (requires Guest Additions)
- **Device per VM** – Each VM appears as a separate device in Home Assistant
- **Config Flow** – Easy UI-based setup via Settings → Devices & Services

## Prerequisites

1. **VirtualBox** installed on the host machine
2. **VirtualBox Web Service** (`vboxwebsrv`) running and accessible:
   ```
   VBoxManage setproperty websrvauthlibrary null
   vboxwebsrv -H 0.0.0.0 -p 18083
   ```
3. **VirtualBox Guest Additions** installed in the VM (required for CPU & RAM metrics)

## Installation

### HACS (Recommended)

1. Open HACS in Home Assistant
2. Click the 3 dots in the top right corner → **Custom repositories**
3. Add `https://github.com/dlupsa/ha-vbox-websrv` with category **Integration**
4. Search for "VirtualBox Web Service" and install
5. Restart Home Assistant

### Manual

1. Copy the `custom_components/vbox_websrv` folder to your Home Assistant `config/custom_components/` directory
2. Restart Home Assistant

## Configuration

1. Go to **Settings → Devices & Services**
2. Click **+ Add Integration**
3. Search for **VirtualBox Web Service**
4. Enter your connection details:
   - **Name**: Display name (e.g., "Windows 11 VM")
   - **Host**: IP address of the VirtualBox host
   - **VM Name**: Exact name of the VM in VirtualBox
   - **Port**: Web service port (default: 18083)
   - **Username/Password**: Leave empty if authentication is disabled

## Multiple VMs

To add multiple VMs, simply add the integration again for each VM. Each VM will appear as a separate device with its own switch and sensors.

## How it Works

- **Turn ON**: Starts the VM in headless mode. If the VM was previously saved, it resumes from the saved state.
- **Turn OFF**: Saves the VM state (hibernate), so it resumes instantly next time.
- **Polling**: State is checked every 10 seconds.
- **Metrics**: CPU and RAM usage are fetched via VirtualBox Performance Collector API.

## Troubleshooting

| Issue | Solution |
|---|---|
| Integration not found | Restart HA after installation |
| Cannot connect | Check if `vboxwebsrv` is running and reachable |
| CPU/RAM show "Unknown" | Install Guest Additions in the VM, wait 10-20 seconds |
| VM won't start | Check vboxwebsrv logs on the host |

## License

MIT
