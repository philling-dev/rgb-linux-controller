# Installation Guide

## Requirements

- Debian-based distribution on x86_64: Ubuntu 22.04+, Debian 12+, Linux Mint 21+, Pop!_OS 22.04+
- `sudo` access and an internet connection (to download OpenRGB)
- For the desktop app: a graphical session (GNOME, KDE, Cinnamon, XFCE...). On GNOME the tray icon
  needs the AppIndicator extension, enabled by default on Ubuntu.

## Install

```bash
git clone https://github.com/philling-dev/rgb-linux-controller.git
cd rgb-linux-controller
sudo ./install.sh
```

Reboot once if the installer says so (only when it had to add the SMBus kernel option).

Running the installer again upgrades everything in place. Version 2.x installs are migrated: the old
`openrgb-server.service`, desktop entry and udev rule are removed.

## What the installer does

| Step | Details |
|------|---------|
| OpenRGB | Installs the latest official release from [Codeberg](https://codeberg.org/OpenRGB/OpenRGB/releases) (`bookworm` or `trixie` build, chosen by glibc version) plus its `hidapi-hotplug` libraries, unless OpenRGB 1.x is already installed |
| SDK server | Enables `openrgb.service` (shipped by OpenRGB, runs as root so it can reach SMBus memory), listening on `127.0.0.1:6742` |
| I²C | Loads `i2c-dev` and the chipset driver (`i2c-piix4` on AMD, `i2c-i801` on Intel) now and at boot (`/etc/modules-load.d/rgb-i2c.conf`) |
| SMBus/ACPI | Only if `dmesg` shows an ACPI conflict on the SMBus: adds `acpi_enforce_resources=lax` in `/etc/default/grub.d/99-rgb-linux-controller.cfg` and runs `update-grub` |
| App | Creates a virtualenv in `/opt/rgb-linux-controller` (with system site packages, for GTK), installs the package and links `rgb-controller` and `rgb-controller-tray` into `/usr/local/bin` |
| Desktop | Installs the icon, the **RGB Controller** app menu entry and an autostart entry for the tray app |

System packages installed: `python3-venv`, `python3-gi`, `python3-gi-cairo`, `gir1.2-gtk-3.0`,
`gir1.2-webkit2-4.1`, `gir1.2-ayatanaappindicator3-0.1`, `i2c-tools`, `curl`.

## Verify

```bash
systemctl status openrgb            # active (running)
rgb-controller --list               # your devices, modes and zones
rgb-controller blue                 # everything blue
./test_installation.sh              # full check
```

Then open **RGB Controller** from the app menu.

## Manual installation

If you prefer to install OpenRGB yourself (e.g. from Flathub or your distribution):

1. Install OpenRGB 1.x and run its SDK server (`openrgb --server`, or enable `openrgb.service`).
2. For RGB memory: `sudo modprobe i2c-dev` and, if `dmesg` shows an SMBus conflict with ACPI, add
   `acpi_enforce_resources=lax` to the kernel command line and reboot.
3. Install this package:

   ```bash
   sudo apt install python3-venv python3-gi python3-gi-cairo gir1.2-gtk-3.0 \
       gir1.2-webkit2-4.1 gir1.2-ayatanaappindicator3-0.1
   python3 -m venv --system-site-packages ~/.local/share/rgb-linux-controller
   ~/.local/share/rgb-linux-controller/bin/pip install .
   ~/.local/share/rgb-linux-controller/bin/rgb-controller-tray --open
   ```

## Uninstall

```bash
sudo ./install.sh --uninstall       # removes the app, keeps OpenRGB
sudo apt remove openrgb             # optional: remove OpenRGB too
```

If the installer added the SMBus kernel option, remove it with:

```bash
sudo rm /etc/default/grub.d/99-rgb-linux-controller.cfg && sudo update-grub
```

Your saved lighting is in `~/.config/rgb-linux-controller/` — delete it to start fresh.

## Troubleshooting

**`rgb-controller` says no backend is available** — start the server: `sudo systemctl start openrgb`.

**Memory not detected** — check `grep acpi_enforce_resources=lax /proc/cmdline` (reboot if the
installer added it) and `sudo i2cdetect -l` (an `SMBus PIIX4` or `SMBus I801` adapter must be listed).

**Motherboard ARGB fans dark** — set the header size on the app's Devices page or with
`rgb-controller --leds N --zone Z --kind motherboard` (see the README section on fans and hubs).

**Tray icon missing** — install/enable `gnome-shell-extension-appindicator` on GNOME, then run
`rgb-controller-tray` from a terminal to see any error.
