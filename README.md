# bluetui

An `nmtui`-style terminal UI for Bluetooth, built with [Textual](https://textual.textualize.io/)
and talking directly to [BlueZ](http://www.bluez.org/) over D-Bus (no
`bluetoothctl` subprocess involved).

```bash
pip install -r requirements.txt
```

## Run

```bash
python3 app.py
```

## Controls

| Key | Action              |
|-----|------------------------|
| ↑/↓ | Move selection         |
| b   | Power Bluetooth on/off |
| s   | Start/stop scanning    |
| p   | Pair selected device   |
| c   | Connect                |
| d   | Disconnect             |
| t   | Trust device           |
| x   | Remove (forget) device |
| r   | Manual refresh         |
| q   | Quit                   |

## Notes / limitations

- Pairing with devices that require a numeric passkey confirmation on
  *your* screen (rather than "just works" pairing) will auto-accept since
  the agent capability is `NoInputNoOutput`. This matches how most
  headphones, keyboards, and phones behave today, but a device that
  strictly requires you to type a code somewhere isn't supported by this
  minimal agent.