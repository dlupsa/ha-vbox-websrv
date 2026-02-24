"""Sensor platform for VirtualBox Web Service integration."""
import logging
import time
import urllib.request
import xml.etree.ElementTree as ET
from datetime import timedelta

from homeassistant.components.sensor import (
    SensorEntity,
    SensorDeviceClass,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    CONF_HOST,
    CONF_PORT,
    CONF_USERNAME,
    CONF_PASSWORD,
    CONF_NAME,
    PERCENTAGE,
    UnitOfInformation,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN, CONF_VM_NAME

_LOGGER = logging.getLogger(__name__)

SCAN_INTERVAL = timedelta(seconds=10)


class VBoxDataCoordinator:
    """Coordinates data fetching for all VBox sensors - single API session."""

    def __init__(self, url, username, password, vm_name):
        """Initialize coordinator."""
        self._url = url
        self._username = username
        self._password = password
        self._vm_name = vm_name
        self._metrics_initialized = False
        self.state = None
        self.cpu_percent = None
        self.ram_used_mb = None
        self.ram_total_mb = None
        self._last_update = 0

    def _send_soap(self, body):
        """Send SOAP request."""
        headers = {"Content-Type": "text/xml;charset=UTF-8", "SOAPAction": ""}
        req = urllib.request.Request(
            self._url, data=body.encode("utf-8"), headers=headers
        )
        try:
            response = urllib.request.urlopen(req, timeout=10)
            return response.read()
        except Exception as e:
            _LOGGER.error("VirtualBox SOAP request failed: %s", e)
            return None

    def _find_val(self, data):
        """Find first returnval."""
        if not data:
            return None
        try:
            root = ET.fromstring(data)
            node = root.find(".//returnval")
            return node.text if node is not None else None
        except Exception:
            return None

    def update(self):
        """Fetch all data in a single session."""
        # Prevent multiple updates within same second
        now = time.time()
        if now - self._last_update < 5:
            return
        self._last_update = now

        # Logon
        res = self._send_soap(f"""<?xml version="1.0" encoding="UTF-8"?>
<SOAP-ENV:Envelope xmlns:SOAP-ENV="http://schemas.xmlsoap.org/soap/envelope/" xmlns:vbox="http://www.virtualbox.org/">
  <SOAP-ENV:Body>
    <vbox:IWebsessionManager_logon>
      <username>{self._username}</username>
      <password>{self._password}</password>
    </vbox:IWebsessionManager_logon>
  </SOAP-ENV:Body>
</SOAP-ENV:Envelope>""")
        session_id = self._find_val(res)
        if not session_id:
            self.state = "Unavailable"
            self.cpu_percent = None
            self.ram_used_mb = None
            return

        # Find machine
        res = self._send_soap(f"""<?xml version="1.0" encoding="UTF-8"?>
<SOAP-ENV:Envelope xmlns:SOAP-ENV="http://schemas.xmlsoap.org/soap/envelope/" xmlns:vbox="http://www.virtualbox.org/">
  <SOAP-ENV:Body>
    <vbox:IVirtualBox_findMachine>
      <_this>{session_id}</_this>
      <nameOrId>{self._vm_name}</nameOrId>
    </vbox:IVirtualBox_findMachine>
  </SOAP-ENV:Body>
</SOAP-ENV:Envelope>""")
        machine_id = self._find_val(res)
        if not machine_id:
            self.state = "Not Found"
            self.cpu_percent = None
            self.ram_used_mb = None
            self._logoff(session_id)
            return

        # Get state
        res = self._send_soap(f"""<?xml version="1.0" encoding="UTF-8"?>
<SOAP-ENV:Envelope xmlns:SOAP-ENV="http://schemas.xmlsoap.org/soap/envelope/" xmlns:vbox="http://www.virtualbox.org/">
  <SOAP-ENV:Body>
    <vbox:IMachine_getState>
      <_this>{machine_id}</_this>
    </vbox:IMachine_getState>
  </SOAP-ENV:Body>
</SOAP-ENV:Envelope>""")
        self.state = self._find_val(res) or "Unknown"

        # Only fetch metrics if running
        if self.state == "Running":
            self._fetch_metrics(session_id, machine_id)
        else:
            self.cpu_percent = None
            self.ram_used_mb = None
            self.ram_total_mb = None

        self._logoff(session_id)

    def _fetch_metrics(self, session_id, machine_id):
        """Fetch CPU and RAM metrics."""
        # Get performance collector
        res = self._send_soap(f"""<?xml version="1.0" encoding="UTF-8"?>
<SOAP-ENV:Envelope xmlns:SOAP-ENV="http://schemas.xmlsoap.org/soap/envelope/" xmlns:vbox="http://www.virtualbox.org/">
  <SOAP-ENV:Body>
    <vbox:IVirtualBox_getPerformanceCollector>
      <_this>{session_id}</_this>
    </vbox:IVirtualBox_getPerformanceCollector>
  </SOAP-ENV:Body>
</SOAP-ENV:Envelope>""")
        perf_id = self._find_val(res)
        if not perf_id:
            return

        # Setup metrics (only on first call, or after VM restart)
        if not self._metrics_initialized:
            self._send_soap(f"""<?xml version="1.0" encoding="UTF-8"?>
<SOAP-ENV:Envelope xmlns:SOAP-ENV="http://schemas.xmlsoap.org/soap/envelope/" xmlns:vbox="http://www.virtualbox.org/">
  <SOAP-ENV:Body>
    <vbox:IPerformanceCollector_setupMetrics>
      <_this>{perf_id}</_this>
      <metricNames>*</metricNames>
      <objects>{machine_id}</objects>
      <period>10</period>
      <count>1</count>
    </vbox:IPerformanceCollector_setupMetrics>
  </SOAP-ENV:Body>
</SOAP-ENV:Envelope>""")
            self._metrics_initialized = True
            _LOGGER.debug("VirtualBox metrics setup initialized")
            # Don't query yet on first setup - data not available yet
            return

        # Query metrics
        res = self._send_soap(f"""<?xml version="1.0" encoding="UTF-8"?>
<SOAP-ENV:Envelope xmlns:SOAP-ENV="http://schemas.xmlsoap.org/soap/envelope/" xmlns:vbox="http://www.virtualbox.org/">
  <SOAP-ENV:Body>
    <vbox:IPerformanceCollector_queryMetricsData>
      <_this>{perf_id}</_this>
      <metricNames>*</metricNames>
      <objects>{machine_id}</objects>
    </vbox:IPerformanceCollector_queryMetricsData>
  </SOAP-ENV:Body>
</SOAP-ENV:Envelope>""")
        if not res:
            return

        metrics = self._parse_metrics(res)
        _LOGGER.debug("VirtualBox metrics parsed: %s", metrics)

        # CPU: Guest/CPU/Load/User + Guest/CPU/Load/Kernel (scale 1000)
        cpu_user = metrics.get("Guest/CPU/Load/User", 0) or 0
        cpu_kernel = metrics.get("Guest/CPU/Load/Kernel", 0) or 0
        self.cpu_percent = round(cpu_user + cpu_kernel, 1)

        # RAM: Guest/RAM/Usage/Total - Guest/RAM/Usage/Free (kB)
        total_kb = metrics.get("Guest/RAM/Usage/Total", 0) or 0
        free_kb = metrics.get("Guest/RAM/Usage/Free", 0) or 0
        if total_kb > 0:
            self.ram_total_mb = round(total_kb / 1024, 0)
            self.ram_used_mb = round((total_kb - free_kb) / 1024, 0)
        else:
            # Fallback to RAM/Usage/Used (kB, hypervisor level)
            used_kb = metrics.get("RAM/Usage/Used", 0) or 0
            if used_kb > 0:
                self.ram_used_mb = round(used_kb / 1024, 0)

    def _parse_metrics(self, res):
        """Parse SOAP metrics response into dict."""
        try:
            root = ET.fromstring(res)
            body_el = root.find(
                ".//{http://schemas.xmlsoap.org/soap/envelope/}Body"
            )
            if body_el is None:
                return {}
            resp = list(body_el)[0]

            metric_names = [n.text for n in resp.findall("returnMetricNames")]
            scales = [n.text for n in resp.findall("returnScales")]
            data_lengths = [
                int(n.text) for n in resp.findall("returnDataLengths")
            ]
            values = [n.text for n in resp.findall("returnval")]

            if not metric_names:
                return {}

            metrics = {}
            val_idx = 0
            for i, name in enumerate(metric_names):
                length = data_lengths[i] if i < len(data_lengths) else 1
                scale = int(scales[i]) if i < len(scales) else 1

                if val_idx < len(values) and length > 0:
                    try:
                        raw = int(values[val_idx])
                        metrics[name] = raw / scale if scale > 1 else raw
                    except (ValueError, TypeError):
                        metrics[name] = None
                val_idx += length

            return metrics
        except Exception as e:
            _LOGGER.error("Failed to parse metrics: %s", e)
            return {}

    def _logoff(self, session_id):
        """Logoff."""
        self._send_soap(f"""<?xml version="1.0" encoding="UTF-8"?>
<SOAP-ENV:Envelope xmlns:SOAP-ENV="http://schemas.xmlsoap.org/soap/envelope/" xmlns:vbox="http://www.virtualbox.org/">
  <SOAP-ENV:Body>
    <vbox:IWebsessionManager_logoff>
      <refIVirtualBox>{session_id}</refIVirtualBox>
    </vbox:IWebsessionManager_logoff>
  </SOAP-ENV:Body>
</SOAP-ENV:Envelope>""")

    def reset_metrics(self):
        """Reset metrics flag (call when VM state changes)."""
        self._metrics_initialized = False


# Store coordinators per entry
_coordinators: dict[str, VBoxDataCoordinator] = {}


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the VirtualBox Web Service sensors from config entry."""
    host = config_entry.data[CONF_HOST]
    port = config_entry.data.get(CONF_PORT, 18083)
    username = config_entry.data.get(CONF_USERNAME, "")
    password = config_entry.data.get(CONF_PASSWORD, "")
    vm_name = config_entry.data[CONF_VM_NAME]
    name = config_entry.data.get(CONF_NAME, "VirtualBox VM")

    url = f"http://{host}:{port}/"

    coordinator = VBoxDataCoordinator(url, username, password, vm_name)
    _coordinators[config_entry.entry_id] = coordinator

    async_add_entities(
        [
            VBoxStateSensor(name, vm_name, coordinator),
            VBoxCPUSensor(name, vm_name, coordinator),
            VBoxRAMSensor(name, vm_name, coordinator),
        ],
        True,
    )


class VBoxStateSensor(SensorEntity):
    """Sensor showing the detailed VM state."""

    def __init__(self, name, vm_name, coordinator):
        self._coordinator = coordinator
        self._vm_name = vm_name
        self._attr_name = f"{name} State"
        self._attr_unique_id = f"vbox_{vm_name}_state"
        self._attr_icon = "mdi:state-machine"
        self._attr_native_value = None

    @property
    def device_info(self):
        return {
            "identifiers": {(DOMAIN, self._vm_name)},
            "name": self._attr_name.replace(" State", ""),
            "manufacturer": "Oracle",
            "model": "VirtualBox VM",
        }

    def update(self):
        self._coordinator.update()
        self._attr_native_value = self._coordinator.state


class VBoxCPUSensor(SensorEntity):
    """Sensor showing VM CPU usage."""

    def __init__(self, name, vm_name, coordinator):
        self._coordinator = coordinator
        self._vm_name = vm_name
        self._attr_name = f"{name} CPU"
        self._attr_unique_id = f"vbox_{vm_name}_cpu"
        self._attr_icon = "mdi:cpu-64-bit"
        self._attr_native_unit_of_measurement = PERCENTAGE
        self._attr_state_class = SensorStateClass.MEASUREMENT
        self._attr_native_value = None

    @property
    def device_info(self):
        return {
            "identifiers": {(DOMAIN, self._vm_name)},
            "name": self._attr_name.replace(" CPU", ""),
            "manufacturer": "Oracle",
            "model": "VirtualBox VM",
        }

    def update(self):
        self._coordinator.update()
        self._attr_native_value = self._coordinator.cpu_percent


class VBoxRAMSensor(SensorEntity):
    """Sensor showing VM RAM usage in MB."""

    def __init__(self, name, vm_name, coordinator):
        self._coordinator = coordinator
        self._vm_name = vm_name
        self._attr_name = f"{name} RAM Used"
        self._attr_unique_id = f"vbox_{vm_name}_ram"
        self._attr_icon = "mdi:memory"
        self._attr_native_unit_of_measurement = UnitOfInformation.MEGABYTES
        self._attr_device_class = SensorDeviceClass.DATA_SIZE
        self._attr_state_class = SensorStateClass.MEASUREMENT
        self._attr_native_value = None

    @property
    def device_info(self):
        return {
            "identifiers": {(DOMAIN, self._vm_name)},
            "name": self._attr_name.replace(" RAM Used", ""),
            "manufacturer": "Oracle",
            "model": "VirtualBox VM",
        }

    def update(self):
        self._coordinator.update()
        self._attr_native_value = self._coordinator.ram_used_mb
