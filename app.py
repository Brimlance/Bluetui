"""
bluetui - an nmtui-style terminal UI for managing Bluetooth devices.

Talks directly to BlueZ over D-Bus via bluez_backend.py - no `bluetoothctl`
subprocess involved. Run with:

    python3 app.py
"""
from __future__ import annotations

from textual import work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal
from textual.coordinate import Coordinate
from textual.widgets import Button, DataTable, Footer, Static

from bluez_backend import BlueZManager, Device

REFRESH_INTERVAL = 2.0  # seconds, polls BlueZ for connection/RSSI changes


def status_marks(device: Device) -> str:
    connected_mark = "●" if device.connected else "○"
    paired_mark = "★" if device.paired else " "
    return f"{connected_mark} {paired_mark}"


class BluetuiApp(App):
    TITLE = "BLUETUI V1.3\n\nMade by Brimlance."

    CSS = """
    Screen {
        layout: vertical;
    }

    #devices {
        height: 1fr;
        min-height: 6;
        border: round $primary;
    }

    #adapter-info {
        height: auto;
        margin: 1 1 0 1;
        padding: 0 1;
        border: round $primary;
        color: $text-muted;
    }

    #status {
        height: auto;
        padding: 0 1;
        color: $text-muted;
    }

    #topbar {
        height: 3;
        background: $panel;
        padding: 0 1;
    }

    #title {
        width: 1fr;
        content-align: left middle;
        text-style: bold;
    }

    #power {
        width: auto;
        min-width: 14;
        content-align: center middle;
    }

    #buttons {
        height: auto;
        padding: 1;
        align: center middle;
    }

    #buttons Button {
        margin: 0 1;
    }
    """

    BINDINGS = [
        Binding("q", "quit", "Quit"),
        Binding("b", "toggle_power", "Power"),
        Binding("s", "toggle_scan", "Scan"),
        Binding("p", "pair_selected", "Pair"),
        Binding("c", "connect_selected", "Connect"),
        Binding("d", "disconnect_selected", "Disconnect"),
        Binding("t", "trust_selected", "Trust"),
        Binding("x", "remove_selected", "Remove"),
        Binding("r", "manual_refresh", "Refresh"),
    ]

    def __init__(self) -> None:
        super().__init__()
        self.manager = BlueZManager()
        self.scanning = False
        self.ready = False
        self.powered = False

    def compose(self) -> ComposeResult:
        with Horizontal(id="topbar"):
            yield Static(self.TITLE, id="title")
            yield Button("Power: Off", id="power", variant="error")
        table = DataTable(id="devices", cursor_type="row", zebra_stripes=True)
        yield table
        adapter_info = Static("Connecting to BlueZ...", id="adapter-info")
        adapter_info.border_title = "Adapter"
        yield adapter_info
        yield Static("Connecting to BlueZ...", id="status")
        with Horizontal(id="buttons"):
            yield Button("Scan", id="scan", variant="primary")
            yield Button("Pair", id="pair")
            yield Button("Connect", id="connect", variant="success")
            yield Button("Disconnect", id="disconnect")
            yield Button("Trust", id="trust")
            yield Button("Remove", id="remove", variant="error")
        yield Footer()

    def on_mount(self) -> None:
        table = self.query_one(DataTable)
        table.add_columns("Status", "MAC Address", "Name")
        self.run_worker(self.startup(), exclusive=True)

    async def startup(self) -> None:
        try:
            await self.manager.connect()
        except Exception as exc:
            self.set_status(f"Failed to connect to BlueZ: {exc}")
            return
        self.ready = True
        await self.refresh_power()
        await self.refresh_adapter_info()
        if self.powered:
            self.set_status("Connected to BlueZ. Press Scan to discover devices.")
        else:
            self.set_status("Bluetooth is off. Press the Power button to turn it on.")
        await self.refresh_devices()
        self.set_interval(REFRESH_INTERVAL, self.refresh_devices)
        self.set_interval(REFRESH_INTERVAL, self.refresh_power)
        self.set_interval(REFRESH_INTERVAL, self.refresh_adapter_info)

    def set_status(self, message: str) -> None:
        self.query_one("#status", Static).update(message)

    async def refresh_power(self) -> None:
        if not self.ready:
            return
        try:
            self.powered = await self.manager.get_powered()
        except Exception:
            return
        power_button = self.query_one("#power", Button)
        power_button.label = f"Power: {'On' if self.powered else 'Off'}"
        power_button.variant = "success" if self.powered else "error"

    async def refresh_adapter_info(self) -> None:
        if not self.ready:
            return
        try:
            info = await self.manager.get_adapter_info()
        except Exception as exc:
            self.query_one("#adapter-info", Static).update(
                f"Could not read adapter info: {exc}"
            )
            return
        lines = (
            f"Name:         {info.name}\n"
            f"Address:      {info.address}\n"
            f"Discoverable: {'Yes' if info.discoverable else 'No'}\n"
            f"Pairable:     {'Yes' if info.pairable else 'No'}"
        )
        self.query_one("#adapter-info", Static).update(lines)

    def selected_path(self) -> str | None:
        table = self.query_one(DataTable)
        if table.row_count == 0:
            return None
        row_key, _ = table.coordinate_to_cell_key(table.cursor_coordinate)
        return row_key.value if row_key is not None else None

    async def refresh_devices(self) -> None:
        if not self.ready:
            return
        table = self.query_one(DataTable)
        current_key = self.selected_path()

        try:
            devices = await self.manager.get_devices()
        except Exception as exc:
            self.set_status(f"Error fetching devices: {exc}")
            return

        table.clear()
        restore_row = 0
        for index, device in enumerate(devices):
            table.add_row(
                status_marks(device),
                device.address,
                device.label,
                key=device.path,
            )
            if device.path == current_key:
                restore_row = index

        if table.row_count:
            table.cursor_coordinate = Coordinate(restore_row, 0)

    # --- key binding actions (mirror the buttons) ---

    def action_toggle_scan(self) -> None:
        self.toggle_scan()

    def action_pair_selected(self) -> None:
        self.pair_selected()

    def action_connect_selected(self) -> None:
        self.connect_selected()

    def action_disconnect_selected(self) -> None:
        self.disconnect_selected()

    def action_trust_selected(self) -> None:
        self.trust_selected()

    def action_remove_selected(self) -> None:
        self.remove_selected()

    def action_toggle_power(self) -> None:
        self.toggle_power()

    def action_manual_refresh(self) -> None:
        self.run_worker(self.refresh_devices())
        self.run_worker(self.refresh_power())
        self.run_worker(self.refresh_adapter_info())

    def on_button_pressed(self, event: Button.Pressed) -> None:
        handlers = {
            "power": self.toggle_power,
            "scan": self.toggle_scan,
            "pair": self.pair_selected,
            "connect": self.connect_selected,
            "disconnect": self.disconnect_selected,
            "trust": self.trust_selected,
            "remove": self.remove_selected,
        }
        handler = handlers.get(event.button.id)
        if handler:
            handler()

    # --- workers: each runs in the background so the UI never blocks ---

    @work(exclusive=True)
    async def toggle_power(self) -> None:
        if not self.ready:
            return
        try:
            new_state = not self.powered
            await self.manager.set_powered(new_state)
            self.powered = new_state
            self.set_status(f"Bluetooth turned {'on' if new_state else 'off'}.")
            if not new_state:
                # Discovery can't run with the radio off; reflect that in
                # the Scan button so it doesn't look like Scan is still active.
                self.scanning = False
                self.query_one("#scan", Button).label = "Scan"
        except Exception as exc:
            self.set_status(f"Could not toggle power: {exc}")
        await self.refresh_power()
        await self.refresh_devices()

    @work(exclusive=True)
    async def toggle_scan(self) -> None:
        if not self.ready:
            return
        if not self.powered:
            self.set_status("Bluetooth is off. Turn it on first.")
            return
        scan_button = self.query_one("#scan", Button)
        if self.scanning:
            await self.manager.stop_discovery()
            self.scanning = False
            scan_button.label = "Scan"
            self.set_status("Scan stopped.")
        else:
            try:
                await self.manager.start_discovery()
            except Exception as exc:
                self.set_status(f"Could not start scan: {exc}")
                return
            self.scanning = True
            scan_button.label = "Stop Scan"
            self.set_status("Scanning for devices...")
        await self.refresh_devices()

    @work(exclusive=False)
    async def pair_selected(self) -> None:
        if not self.powered:
            self.set_status("Bluetooth is off. Turn it on first.")
            return
        path = self.selected_path()
        if not path:
            self.set_status("No device selected.")
            return
        self.set_status("Pairing...")
        try:
            await self.manager.pair(path)
            self.set_status("Paired successfully.")
        except Exception as exc:
            self.set_status(f"Pairing failed: {exc}")
        await self.refresh_devices()

    @work(exclusive=False)
    async def connect_selected(self) -> None:
        if not self.powered:
            self.set_status("Bluetooth is off. Turn it on first.")
            return
        path = self.selected_path()
        if not path:
            self.set_status("No device selected.")
            return
        self.set_status("Connecting...")
        try:
            await self.manager.connect_device(path)
            self.set_status("Connected.")
        except Exception as exc:
            self.set_status(f"Connect failed: {exc}")
        await self.refresh_devices()

    @work(exclusive=False)
    async def disconnect_selected(self) -> None:
        path = self.selected_path()
        if not path:
            self.set_status("No device selected.")
            return
        try:
            await self.manager.disconnect_device(path)
            self.set_status("Disconnected.")
        except Exception as exc:
            self.set_status(f"Disconnect failed: {exc}")
        await self.refresh_devices()

    @work(exclusive=False)
    async def trust_selected(self) -> None:
        path = self.selected_path()
        if not path:
            self.set_status("No device selected.")
            return
        try:
            await self.manager.set_trusted(path, True)
            self.set_status("Device marked as trusted.")
        except Exception as exc:
            self.set_status(f"Could not set trust: {exc}")
        await self.refresh_devices()

    @work(exclusive=False)
    async def remove_selected(self) -> None:
        path = self.selected_path()
        if not path:
            self.set_status("No device selected.")
            return
        try:
            await self.manager.remove_device(path)
            self.set_status("Device removed.")
        except Exception as exc:
            self.set_status(f"Remove failed: {exc}")
        await self.refresh_devices()


def main() -> None:
    BluetuiApp().run()


if __name__ == "__main__":
    main()
