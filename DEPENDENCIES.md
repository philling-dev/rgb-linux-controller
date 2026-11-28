# Dependencies

## Runtime

| Dependency | Version | Used for | Installed by |
|------------|---------|----------|--------------|
| [OpenRGB](https://openrgb.org/) | 1.x | Device detection and control; SDK server (`openrgb.service`) | `install.sh` (official Codeberg `.deb`) |
| hidapi-hotplug | 0.15+ | Required by the OpenRGB 1.x packages | `install.sh` (Codeberg) |
| Python | 3.8+ | The app and CLI | system |
| [openrgb-python](https://pypi.org/project/openrgb-python/) | 0.3+ | OpenRGB SDK client | `pip` (package dependency) |
| PyGObject (`python3-gi`, `python3-gi-cairo`) | system | GTK bindings for the tray app and window | apt |
| GTK 3 (`gir1.2-gtk-3.0`) | 3.24 | Window and tray menu | apt |
| WebKitGTK (`gir1.2-webkit2-4.1`) | 2.40+ | Renders the app interface | apt |
| AyatanaAppIndicator (`gir1.2-ayatanaappindicator3-0.1`) | 0.5+ | Tray icon | apt |
| i2c-tools | any | SMBus diagnostics (`i2cdetect`) | apt |

The CLI only needs Python, openrgb-python and OpenRGB; the GTK/WebKit packages are only needed for
`rgb-controller-tray`.

## Kernel

- `i2c-dev` plus `i2c-piix4` (AMD) or `i2c-i801` (Intel) for RGB memory over SMBus.
- `acpi_enforce_resources=lax` on boards whose ACPI tables reserve the SMBus (the installer adds it
  only when `dmesg` reports the conflict).

## Development

```bash
python3 -m venv --system-site-packages .venv
.venv/bin/pip install -e ".[dev]"     # pytest, black, flake8
```

## Tested combinations

| Distribution | Kernel | OpenRGB | Hardware |
|--------------|--------|---------|----------|
| Ubuntu 26.04 LTS | 7.0 | 1.1 | Gigabyte B550M AORUS ELITE, 2× Corsair Vengeance RGB Pro DDR4, 9× AIGO ARGB fans |
| Linux Mint 21 | 6.x | 0.9 (v2.x of this project) | Same hardware |
