<div align="center">

# RGB Linux Controller

**Control the RGB lighting of your whole PC on Linux — memory, motherboard, ARGB fans and more.**

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Release](https://img.shields.io/github/v/release/philling-dev/rgb-linux-controller)](https://github.com/philling-dev/rgb-linux-controller/releases/latest)
[![Platform](https://img.shields.io/badge/Platform-Linux-blue.svg)](https://www.kernel.org/)
[![Built on OpenRGB](https://img.shields.io/badge/Built%20on-OpenRGB%201.x-purple.svg)](https://openrgb.org/)

</div>

RGB Linux Controller is a desktop app and command-line tool built on [OpenRGB](https://openrgb.org/).
It applies one color or effect to every RGB device in the system, renders smooth animated effects
on ARGB fans that only support "whole color" hardware modes, and restores your lighting at every
login.

## Contents

- [Features](#features)
- [Supported hardware](#supported-hardware)
- [Installation](#installation)
- [Desktop app](#desktop-app)
- [Command line](#command-line)
- [ARGB fans and hubs](#argb-fans-and-hubs)
- [How it works](#how-it-works)
- [Troubleshooting](#troubleshooting)
- [Development](#development)
- [Changelog](#changelog)
- [License](#license)

![RGB Controller — dark theme](docs/images/lighting-dark.png)

## Features

**Desktop app**
- Minimal interface that follows the system light/dark theme; light is the only color on screen
- Live preview built from what OpenRGB detects: memory sticks, fans (line-art, lit ring), onboard
  LEDs and LED strips, animated with the current effect
- **20 effects** in six groups — Essentials (Solid color, Gradient, Breathing, Flashing), Motion
  (Wave, Comet, Marquee, Scanner, Rain), Colors (Rainbow, Color cycle, Color breathing), Ambient
  (Fire, Candle, Aurora, Ocean, Twinkle), Rhythm (Heartbeat, Strobe) and Smart (**CPU temperature**)
- Color editor: primary and secondary colors, saturation/value field, hue bar, HEX and R/G/B
  input, favorites and suggested color pairs
- Speed and brightness for every effect; apply to everything or to one category
- Devices page: LEDs per fan and fans per ARGB header, plus **Identify connections**, which lights
  each header in its own color for 10 seconds
- Tray icon with quick effects and colors; starts at login and restores your lighting

**Lighting engine**
- Generic effects mapped to each vendor's own modes (Corsair *Color Pulse*, Gigabyte *Breathing*...)
- Software effects rendered LED by LED for ARGB headers and for devices missing an effect
- Colors written where each mode reads them (per-LED colors or the mode's color list)
- Hardware speed/brightness used only when the mode's flags say it is supported
- Automatic reconnection when the OpenRGB server drops a connection

**Command line**
- `rgb-controller blue`, `rgb-controller red --mode breathing --kind memory`, `--list`, `--restore`
- Works with the OpenRGB SDK server or, as a fallback, the `openrgb` binary

## Supported hardware

Anything [OpenRGB supports](https://openrgb.org/devices.html): memory (Corsair, G.Skill, Kingston,
TeamGroup...), motherboards (Gigabyte, ASUS, MSI, ASRock), GPUs, keyboards, mice and LED controllers.

**Tested by the maintainer** on Ubuntu 26.04 LTS with OpenRGB 1.1:

| Device | Connection | Notes |
|--------|------------|-------|
| Corsair Vengeance RGB Pro DDR4 (×2) | SMBus | Hardware effects, 10 LEDs per stick |
| Gigabyte B550M AORUS ELITE | USB (ITE IT5702) | ARGB headers D_LED1/D_LED2, 12 V headers |
| 9 × AIGO ARGB fans on a hub | Motherboard D_LED1 | 12 LEDs per fan, software effects |

## Installation

Ubuntu 22.04+, Debian 12+, Linux Mint 21+ and other Debian-based distributions (x86_64):

```bash
git clone https://github.com/philling-dev/rgb-linux-controller.git
cd rgb-linux-controller
sudo ./install.sh
```

The installer:

- installs the official **OpenRGB 1.x** packages from Codeberg (matching your glibc) and enables
  the `openrgb.service` SDK server shipped with them
- loads the I²C modules RGB memory needs and, only if the kernel reports an ACPI/SMBus conflict,
  adds `acpi_enforce_resources=lax` through a GRUB drop-in
- installs the `rgb-controller` and `rgb-controller-tray` commands into `/opt/rgb-linux-controller`
- adds **RGB Controller** to the app menu and starts the tray app at login

If the installer changed the kernel options, **reboot once** so RGB memory can be detected.

To remove it: `sudo ./install.sh --uninstall` (OpenRGB is kept).

## Desktop app

Open **RGB Controller** from the app menu, or click the tray icon → *Open RGB Controller*.

| Lighting | Color editor | Devices |
|---|---|---|
| ![Lighting](docs/images/lighting-light.png) | ![Color editor](docs/images/color-editor.png) | ![Devices](docs/images/devices.png) |

1. **Apply to** everything or one category (memory, motherboard & fans, ...).
2. Pick an **effect**; adjust **speed** and **brightness**.
3. **Edit** the color. Add a **secondary** color for gradients and two-color effects (the editor
   tells you when the current effect doesn't use it). Close the editor with *Done* or `Esc`.
4. On **Devices**, set the LEDs of one fan and how many fans each ARGB header has; use
   **Identify connections** to see which header is which.

Closing the window keeps the app in the tray: animated effects on ARGB headers and the CPU
temperature effect are generated by the app, so it must keep running. *Quit* in the tray menu stops them.

## Command line

```bash
rgb-controller --list                            # devices, modes and zones
rgb-controller blue                              # static color on everything
rgb-controller "#FF6600" --kind memory           # only memory
rgb-controller red --mode breathing              # generic effect, mapped per device
rgb-controller cyan --mode "Color Wave"          # or a device's own mode name
rgb-controller off                               # lights off
rgb-controller --leds 12 --zone 0 --kind motherboard   # ARGB header size
rgb-controller --restore                         # re-apply the saved lighting
```

Generic effects: `static`, `gradient`, `breathing`, `flashing`, `wave`, `comet`, `marquee`,
`scanner`, `rain`, `rainbow`, `spectrum`, `rainbow_breathing`, `fire`, `candle`, `aurora`, `ocean`,
`twinkle`, `heartbeat`, `strobe`, `temperature`, `off`. Colors: named (`red`, `green`, `blue`, `white`, `purple`, `yellow`, `cyan`,
`orange`, `pink`, `off`) or hex (`#RRGGBB`).

Every change is saved to `~/.config/rgb-linux-controller/state.json` (use `--no-save` to skip). If
the tray app is running it picks up CLI changes immediately. Animated effects on ARGB headers need
the tray app; from the CLI alone those devices get the closest hardware mode.

Exit codes: `0` success, `1` no/failed devices, `2` invalid color.

## ARGB fans and hubs

ARGB headers (Gigabyte `D_LED`, ASUS `ADD_GEN2`, MSI `JRAINBOW`...) do not report how many LEDs are
attached, so OpenRGB starts them at **0 LEDs** and they stay dark. The app gives empty headers a
default of 60 LEDs; set the real number on the **Devices** page or with `--leds`.

Most fan hubs send the **same signal to every fan in parallel**: each fan shows LEDs 1..N of the
header. Enter the LEDs of **one fan** (12 for AIGO fans), not the total, and every fan shows the full
effect in sync. The fan count on the Devices page is only used to draw your setup.

Not sure which header your fans use? Open OpenRGB (`openrgb`), select the motherboard, pick
*Direct* mode and color each zone differently: the color your fans show tells you the header. To
count the LEDs of one fan, paint the header in blocks of four LEDs (red, blue, green, white...)
and see which blocks appear on a single fan.

## How it works

```
rgb-controller-tray ── LightingManager ──┬── RGBController ── SdkBackend ── OpenRGB server ── hardware
   (GTK + WebKit UI)                     │     (hardware modes, sizes)       (openrgb.service)
                                         └── EffectEngine (30 fps, per-LED frames for ARGB headers)
rgb-controller (CLI) ── RGBController ── SdkBackend / CliBackend
```

- `effects.py` maps generic effects to vendor modes.
- `engine.py` renders software effects; the web UI uses the same math for its previews.
- `sensors.py` reads the CPU temperature (hwmon: k10temp, zenpower, coretemp).
- `state.py` persists lighting, ARGB sizes and fan counts per user.
- `ui/` is a local HTML/CSS/Canvas interface in a WebKitGTK view (no network access).

## Troubleshooting

**No devices / memory missing**

```bash
systemctl status openrgb                         # is the SDK server running?
grep acpi_enforce_resources=lax /proc/cmdline    # empty after install? reboot once
sudo dmesg | grep -i 'conflicts with OpRegion'   # ACPI blocking the SMBus
```

**Fans dark** — the ARGB header has 0 LEDs: set the size on the Devices page.

**Fans change color all at once instead of a wave** — the fans are on a 12 V RGB header (only one
color possible) or the effect is a hardware mode; check that the header is a 3-pin 5 V ARGB one.

**No tray icon on GNOME** — enable the AppIndicator extension (`gnome-shell-extension-appindicator`).

**Lighting not restored after login** — make sure the tray app starts (Settings → Apps → Startup)
or run `rgb-controller --restore`.

More in [`docs/INSTALLATION.md`](docs/INSTALLATION.md) and [`docs/HARDWARE_GUIDE.md`](docs/HARDWARE_GUIDE.md).

## Development

```bash
python3 -m venv --system-site-packages .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/pytest                                 # hardware fully mocked
.venv/bin/python tools/ui_snapshot.py ui.png [lighting|color|devices] [W H]
                                                 # render the UI with your devices, report JS errors
RGB_CONTROLLER_THEME=dark ...                    # force the light/dark theme
```

See [`CONTRIBUTING.md`](CONTRIBUTING.md).

## Changelog

### v3.0.0

- **Desktop app** with a minimal interface that follows the system theme: live preview of your
  devices, grouped effect list, color editor (primary/secondary, HEX/RGB, favorites, suggested
  pairs), speed and brightness, and a Devices page with **Identify connections**.
- **20 effects**, including Marquee, Scanner, Rain, Twinkle, Heartbeat, Strobe, Color breathing,
  Fire, Candle, Aurora, Ocean, Gradient and **CPU temperature** (blue → green → yellow → red).
- **Tray app** that restores lighting at login and follows CLI changes.
- **Software effect engine** for ARGB headers and devices missing an effect, LED by LED.
- **Generic effects** mapped to each vendor's modes; colors sent inside hardware modes that need
  them (previously Breathing on Gigabyte boards ignored the color).
- Brightness on per-LED modes scales colors (Gigabyte Direct ignores hardware brightness);
  hardware speed/brightness only when the mode's flags support them.
- Automatic reconnection to the OpenRGB server; persisted state (`--restore`, `--no-save`);
  empty ARGB headers auto-sized.
- **OpenRGB 1.x**: the installer uses the official Codeberg packages and the packaged
  `openrgb.service`; legacy `openrgb-server.service` and udev rules from 2.x are removed.

### v2.1.0

- Device categories from the OpenRGB device type; mode validation; `--leds` for ARGB zones;
  hardened installer.

### v2.0.0

- Rewrite around the OpenRGB SDK with CLI fallback, category targeting and a pytest suite.

### v1.0.0

- Initial release: Corsair Vengeance RGB Pro, AIGO fans, Gigabyte B550M AORUS ELITE.

## License

MIT — see [LICENSE](LICENSE).

## Acknowledgments

- [OpenRGB](https://openrgb.org/) — the foundation this project builds on.
- [openrgb-python](https://github.com/jath03/openrgb-python) — the SDK client.
