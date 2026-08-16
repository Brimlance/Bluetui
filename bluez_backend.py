from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from dbus_fast import BusType, DBusError
from dbus_fast.aio import MessageBus
from dbus_fast.service import ServiceInterface, method

BLUEZ_SERVICE = "org.bluez"
AGENT_PATH = "/com/bluetui/agent"
# NoInputNoOutput tells BlueZ we have no screen/keyboard for PIN entry, so it
# should auto-accept "just works" pairing for most modern peripherals
# (headphones, keyboards, phones using SSP) instead of prompting us.
AGENT_CAPABILITY = "NoInputNoOutput"


@dataclass
class AdapterInfo:
    name: str
    address: str
    discoverable: bool
    pairable: bool


@dataclass
class Device:
    path: str
    address: str
    name: str
    paired: bool
    trusted: bool
    connected: bool
    rssi: Optional[int] = None

    @property
    def label(self) -> str:
        return self.name or self.address


class Agent(ServiceInterface):
    """Minimal BlueZ pairing agent (org.bluez.Agent1).

    Because we register with NoInputNoOutput capability, BlueZ handles most
    modern pairing flows itself without ever calling these methods. They
    exist so BlueZ has someone to call if a device does need a yes/no style
    confirmation - we just auto-accept by returning normally (raising an
    exception would mean "reject").
    """

    def __init__(self) -> None:
        super().__init__("org.bluez.Agent1")

    @method()
    def Release(self):
        pass

    @method()
    def RequestPinCode(self, device: "o") -> "s":
        return "0000"

    @method()
    def DisplayPinCode(self, device: "o", pincode: "s"):
        pass

    @method()
    def RequestPasskey(self, device: "o") -> "u":
        return 0

    @method()
    def DisplayPasskey(self, device: "o", passkey: "u", entered: "q"):
        pass

    @method()
    def RequestConfirmation(self, device: "o", passkey: "u"):
        pass  # returning normally == accept

    @method()
    def RequestAuthorization(self, device: "o"):
        pass  # accept

    @method()
    def AuthorizeService(self, device: "o", uuid: "s"):
        pass  # accept

    @method()
    def Cancel(self):
        pass


class BlueZManager:
    """Async wrapper around the slice of the BlueZ D-Bus API this app needs."""

    def __init__(self) -> None:
        self.bus: Optional[MessageBus] = None
        self.adapter_path: Optional[str] = None
        self._adapter_iface = None
        self._agent_registered = False

    async def connect(self) -> None:
        self.bus = await MessageBus(bus_type=BusType.SYSTEM).connect()
        await self._find_adapter()
        await self._register_agent()

    async def _root_object_manager(self):
        intro = await self.bus.introspect(BLUEZ_SERVICE, "/")
        root = self.bus.get_proxy_object(BLUEZ_SERVICE, "/", intro)
        return root.get_interface("org.freedesktop.DBus.ObjectManager")

    async def _find_adapter(self) -> None:
        om = await self._root_object_manager()
        objects = await om.call_get_managed_objects(unpack_variants=True)

        for path, interfaces in objects.items():
            if "org.bluez.Adapter1" in interfaces:
                self.adapter_path = path
                break
        if self.adapter_path is None:
            raise RuntimeError(
                "No Bluetooth adapter found. Is BlueZ (bluetoothd) running and "
                "is an adapter present (`hciconfig` / `bluetoothctl list`)?"
            )

        intro = await self.bus.introspect(BLUEZ_SERVICE, self.adapter_path)
        adapter_obj = self.bus.get_proxy_object(
            BLUEZ_SERVICE, self.adapter_path, intro
        )
        self._adapter_iface = adapter_obj.get_interface("org.bluez.Adapter1")
        # Deliberately NOT auto-powering the adapter on here: if the user
        # turned Bluetooth off, just opening bluetui shouldn't silently turn
        # it back on for them. Power is controlled explicitly via
        # get_powered()/set_powered() instead.

    async def _register_agent(self) -> None:
        if self._agent_registered:
            return
        agent = Agent()
        self.bus.export(AGENT_PATH, agent)

        intro = await self.bus.introspect(BLUEZ_SERVICE, "/org/bluez")
        am_obj = self.bus.get_proxy_object(BLUEZ_SERVICE, "/org/bluez", intro)
        am_iface = am_obj.get_interface("org.bluez.AgentManager1")
        try:
            await am_iface.call_register_agent(AGENT_PATH, AGENT_CAPABILITY)
        except DBusError as exc:
            if "AlreadyExists" not in str(exc):
                raise
        await am_iface.call_request_default_agent(AGENT_PATH)
        self._agent_registered = True

    async def get_powered(self) -> bool:
        return await self._adapter_iface.get_powered()

    async def set_powered(self, powered: bool) -> None:
        await self._adapter_iface.set_powered(powered)

    async def get_adapter_info(self) -> AdapterInfo:
        name = await self._adapter_iface.get_alias()
        address = await self._adapter_iface.get_address()
        discoverable = await self._adapter_iface.get_discoverable()
        pairable = await self._adapter_iface.get_pairable()
        return AdapterInfo(
            name=name,
            address=address,
            discoverable=discoverable,
            pairable=pairable,
        )

    async def get_devices(self) -> list[Device]:
        om = await self._root_object_manager()
        objects = await om.call_get_managed_objects(unpack_variants=True)

        devices: list[Device] = []
        for path, interfaces in objects.items():
            props = interfaces.get("org.bluez.Device1")
            if not props:
                continue
            devices.append(
                Device(
                    path=path,
                    address=props.get("Address", "??:??:??:??:??:??"),
                    name=props.get("Alias") or props.get("Name") or "Unknown device",
                    paired=bool(props.get("Paired", False)),
                    trusted=bool(props.get("Trusted", False)),
                    connected=bool(props.get("Connected", False)),
                    rssi=props.get("RSSI"),
                )
            )
        # Connected first, then paired, then alphabetical - mirrors how most
        # Bluetooth pickers group devices.
        devices.sort(key=lambda d: (not d.connected, not d.paired, d.label.lower()))
        return devices

    async def _device_iface(self, path: str):
        intro = await self.bus.introspect(BLUEZ_SERVICE, path)
        obj = self.bus.get_proxy_object(BLUEZ_SERVICE, path, intro)
        return obj.get_interface("org.bluez.Device1")

    async def start_discovery(self) -> None:
        await self._adapter_iface.call_start_discovery()

    async def stop_discovery(self) -> None:
        await self._adapter_iface.call_stop_discovery()

    async def is_discovering(self) -> bool:
        return await self._adapter_iface.get_discovering()

    async def pair(self, path: str) -> None:
        iface = await self._device_iface(path)
        await iface.call_pair()
        # Trust paired devices by default so they auto-reconnect later,
        # same behaviour `bluetoothctl` gives you after a successful pair.
        await iface.set_trusted(True)

    async def connect_device(self, path: str) -> None:
        iface = await self._device_iface(path)
        await iface.call_connect()

    async def disconnect_device(self, path: str) -> None:
        iface = await self._device_iface(path)
        await iface.call_disconnect()

    async def set_trusted(self, path: str, trusted: bool) -> None:
        iface = await self._device_iface(path)
        await iface.set_trusted(trusted)

    async def remove_device(self, path: str) -> None:
        # Removing is done through the adapter, not the device itself - it
        # un-pairs and forgets the device in one call.
        await self._adapter_iface.call_remove_device(path)
