"""Switch platform for VirtualBox Web Service integration."""
import logging
import time
import urllib.request
import xml.etree.ElementTree as ET
from datetime import timedelta

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_PORT, CONF_USERNAME, CONF_PASSWORD, CONF_NAME
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN, CONF_VM_NAME

_LOGGER = logging.getLogger(__name__)

SCAN_INTERVAL = timedelta(seconds=10)


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the VirtualBox Web Service switch from config entry."""
    host = config_entry.data[CONF_HOST]
    port = config_entry.data.get(CONF_PORT, 18083)
    username = config_entry.data.get(CONF_USERNAME, "")
    password = config_entry.data.get(CONF_PASSWORD, "")
    vm_name = config_entry.data[CONF_VM_NAME]
    name = config_entry.data.get(CONF_NAME, "VirtualBox VM")

    url = f"http://{host}:{port}/"

    async_add_entities(
        [VirtualBoxWSSwitch(name, url, username, password, vm_name, config_entry)], True
    )


class VirtualBoxWSSwitch(SwitchEntity):
    """Representation of a VirtualBox Web Service switch."""

    def __init__(self, name, url, username, password, vm_name, config_entry):
        """Initialize the VirtualBox Web Service switch."""
        self._attr_name = name
        self._url = url
        self._username = username
        self._password = password
        self._vm_name = vm_name
        self._attr_is_on = False
        self._attr_unique_id = f"vbox_{vm_name}"
        self._config_entry = config_entry
        self._last_command_time = 0  # timestamp of last on/off command
        self._command_cooldown = 30  # seconds to keep assumed state

    @property
    def device_info(self):
        """Return device information about this VM."""
        return {
            "identifiers": {(DOMAIN, self._vm_name)},
            "name": self._attr_name,
            "manufacturer": "Oracle",
            "model": "VirtualBox VM",
            "sw_version": "1.0",
            "configuration_url": self._url,
        }

    def _send_soap_request(self, body):
        """Send a SOAP request to the vboxwebsrv."""
        headers = {
            "Content-Type": "text/xml;charset=UTF-8",
            "SOAPAction": "",
        }
        req = urllib.request.Request(
            self._url, data=body.encode("utf-8"), headers=headers
        )
        try:
            response = urllib.request.urlopen(req, timeout=10)
            return response.read()
        except Exception as e:
            _LOGGER.error("VirtualBox SOAP request failed: %s", e)
            return None

    def _logon(self):
        """Logon to the VirtualBox Web Service."""
        body = f"""<?xml version="1.0" encoding="UTF-8"?>
<SOAP-ENV:Envelope xmlns:SOAP-ENV="http://schemas.xmlsoap.org/soap/envelope/" xmlns:vbox="http://www.virtualbox.org/">
  <SOAP-ENV:Body>
    <vbox:IWebsessionManager_logon>
      <username>{self._username}</username>
      <password>{self._password}</password>
    </vbox:IWebsessionManager_logon>
  </SOAP-ENV:Body>
</SOAP-ENV:Envelope>"""
        res = self._send_soap_request(body)
        if not res:
            return None
        try:
            root = ET.fromstring(res)
            auth_node = root.find(".//returnval")
            if auth_node is not None:
                return auth_node.text
            return None
        except Exception as e:
            _LOGGER.error("Failed to parse logon response: %s", e)
            return None

    def _logoff(self, session_id):
        """Logoff from the VirtualBox Web Service."""
        body = f"""<?xml version="1.0" encoding="UTF-8"?>
<SOAP-ENV:Envelope xmlns:SOAP-ENV="http://schemas.xmlsoap.org/soap/envelope/" xmlns:vbox="http://www.virtualbox.org/">
  <SOAP-ENV:Body>
    <vbox:IWebsessionManager_logoff>
      <refIVirtualBox>{session_id}</refIVirtualBox>
    </vbox:IWebsessionManager_logoff>
  </SOAP-ENV:Body>
</SOAP-ENV:Envelope>"""
        self._send_soap_request(body)

    def _get_machine_id(self, session_id):
        """Get the Machine ID for the configured VM name."""
        body = f"""<?xml version="1.0" encoding="UTF-8"?>
<SOAP-ENV:Envelope xmlns:SOAP-ENV="http://schemas.xmlsoap.org/soap/envelope/" xmlns:vbox="http://www.virtualbox.org/">
  <SOAP-ENV:Body>
    <vbox:IVirtualBox_findMachine>
      <_this>{session_id}</_this>
      <nameOrId>{self._vm_name}</nameOrId>
    </vbox:IVirtualBox_findMachine>
  </SOAP-ENV:Body>
</SOAP-ENV:Envelope>"""
        res = self._send_soap_request(body)
        if not res:
            return None
        try:
            root = ET.fromstring(res)
            node = root.find(".//returnval")
            if node is not None:
                return node.text
            return None
        except Exception as e:
            _LOGGER.error("Failed to parse findMachine response: %s", e)
            return None

    def _get_machine_state(self, machine_id):
        """Get the state of the machine."""
        body = f"""<?xml version="1.0" encoding="UTF-8"?>
<SOAP-ENV:Envelope xmlns:SOAP-ENV="http://schemas.xmlsoap.org/soap/envelope/" xmlns:vbox="http://www.virtualbox.org/">
  <SOAP-ENV:Body>
    <vbox:IMachine_getState>
      <_this>{machine_id}</_this>
    </vbox:IMachine_getState>
  </SOAP-ENV:Body>
</SOAP-ENV:Envelope>"""
        res = self._send_soap_request(body)
        if not res:
            return None
        try:
            root = ET.fromstring(res)
            node = root.find(".//returnval")
            if node is not None:
                return node.text
            return None
        except Exception as e:
            _LOGGER.error("Failed to parse getState response: %s", e)
            return None

    def _get_session_object(self, session_id):
        """Get a session object to perform actions on the VM."""
        body = f"""<?xml version="1.0" encoding="UTF-8"?>
<SOAP-ENV:Envelope xmlns:SOAP-ENV="http://schemas.xmlsoap.org/soap/envelope/" xmlns:vbox="http://www.virtualbox.org/">
  <SOAP-ENV:Body>
    <vbox:IWebsessionManager_getSessionObject>
      <refIVirtualBox>{session_id}</refIVirtualBox>
    </vbox:IWebsessionManager_getSessionObject>
  </SOAP-ENV:Body>
</SOAP-ENV:Envelope>"""
        res = self._send_soap_request(body)
        if not res:
            return None
        try:
            root = ET.fromstring(res)
            node = root.find(".//returnval")
            if node is not None:
                return node.text
            return None
        except Exception as e:
            _LOGGER.error("Failed to parse getSessionObject response: %s", e)
            return None

    def update(self):
        """Fetch new state data for this switch."""
        # Keep assumed state for a cooldown period after a command
        if time.time() - self._last_command_time < self._command_cooldown:
            return

        session_id = self._logon()
        if not session_id:
            self._attr_is_on = False
            return

        machine_id = self._get_machine_id(session_id)
        if not machine_id:
            self._attr_is_on = False
            self._logoff(session_id)
            return

        state = self._get_machine_state(machine_id)

        if state in ("Running", "Starting", "Restoring", "LiveSnapshotting", "Saving"):
            self._attr_is_on = True
        else:
            self._attr_is_on = False

        self._logoff(session_id)

    def turn_on(self, **kwargs):
        """Turn the device on (start the VM)."""
        session_id = self._logon()
        if not session_id:
            return

        machine_id = self._get_machine_id(session_id)
        if not machine_id:
            self._logoff(session_id)
            return

        vbox_session_id = self._get_session_object(session_id)
        if not vbox_session_id:
            self._logoff(session_id)
            return

        body = f"""<?xml version="1.0" encoding="UTF-8"?>
<SOAP-ENV:Envelope xmlns:SOAP-ENV="http://schemas.xmlsoap.org/soap/envelope/" xmlns:vbox="http://www.virtualbox.org/">
  <SOAP-ENV:Body>
    <vbox:IMachine_launchVMProcess>
      <_this>{machine_id}</_this>
      <session>{vbox_session_id}</session>
      <name>headless</name>
    </vbox:IMachine_launchVMProcess>
  </SOAP-ENV:Body>
</SOAP-ENV:Envelope>"""
        self._send_soap_request(body)
        self._logoff(session_id)
        self._attr_is_on = True
        self._last_command_time = time.time()

    def turn_off(self, **kwargs):
        """Turn the device off (save VM state / hibernate)."""
        session_id = self._logon()
        if not session_id:
            return

        machine_id = self._get_machine_id(session_id)
        if not machine_id:
            self._logoff(session_id)
            return

        vbox_session_id = self._get_session_object(session_id)
        if not vbox_session_id:
            self._logoff(session_id)
            return

        # Lock the machine to the session
        body_lock = f"""<?xml version="1.0" encoding="UTF-8"?>
<SOAP-ENV:Envelope xmlns:SOAP-ENV="http://schemas.xmlsoap.org/soap/envelope/" xmlns:vbox="http://www.virtualbox.org/">
  <SOAP-ENV:Body>
    <vbox:IMachine_lockMachine>
      <_this>{machine_id}</_this>
      <session>{vbox_session_id}</session>
      <lockType>Shared</lockType>
    </vbox:IMachine_lockMachine>
  </SOAP-ENV:Body>
</SOAP-ENV:Envelope>"""
        self._send_soap_request(body_lock)

        # Get mutable machine reference from the locked session
        body_session_machine = f"""<?xml version="1.0" encoding="UTF-8"?>
<SOAP-ENV:Envelope xmlns:SOAP-ENV="http://schemas.xmlsoap.org/soap/envelope/" xmlns:vbox="http://www.virtualbox.org/">
  <SOAP-ENV:Body>
    <vbox:ISession_getMachine>
      <_this>{vbox_session_id}</_this>
    </vbox:ISession_getMachine>
  </SOAP-ENV:Body>
</SOAP-ENV:Envelope>"""
        res = self._send_soap_request(body_session_machine)
        session_machine_id = None
        if res:
            root = ET.fromstring(res)
            node = root.find(".//returnval")
            if node is not None:
                session_machine_id = node.text

        if session_machine_id:
            # Save State via the mutable machine reference
            body_savestate = f"""<?xml version="1.0" encoding="UTF-8"?>
<SOAP-ENV:Envelope xmlns:SOAP-ENV="http://schemas.xmlsoap.org/soap/envelope/" xmlns:vbox="http://www.virtualbox.org/">
  <SOAP-ENV:Body>
    <vbox:IMachine_saveState>
      <_this>{session_machine_id}</_this>
    </vbox:IMachine_saveState>
  </SOAP-ENV:Body>
</SOAP-ENV:Envelope>"""
            self._send_soap_request(body_savestate)

        # Unlock machine
        body_unlock = f"""<?xml version="1.0" encoding="UTF-8"?>
<SOAP-ENV:Envelope xmlns:SOAP-ENV="http://schemas.xmlsoap.org/soap/envelope/" xmlns:vbox="http://www.virtualbox.org/">
  <SOAP-ENV:Body>
    <vbox:ISession_unlockMachine>
      <_this>{vbox_session_id}</_this>
    </vbox:ISession_unlockMachine>
  </SOAP-ENV:Body>
</SOAP-ENV:Envelope>"""
        self._send_soap_request(body_unlock)

        self._logoff(session_id)
        self._attr_is_on = False
        self._last_command_time = time.time()

