#!/bin/bash
# RGB Linux Controller - installer
#
# Installs OpenRGB (official release from Codeberg), configures SMBus access
# for RGB memory, and installs the rgb-controller CLI and tray app.
#
# Usage:
#   sudo ./install.sh              install or upgrade
#   sudo ./install.sh --uninstall  remove rgb-linux-controller (keeps OpenRGB)
set -euo pipefail

VERSION="3.0.0"
REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
INSTALL_DIR="/opt/rgb-linux-controller"
OPENRGB_API="https://codeberg.org/api/v1/repos/OpenRGB/OpenRGB/releases/latest"
HIDAPI_API="https://codeberg.org/api/v1/repos/OpenRGB/hidapi-hotplug/releases/latest"
GRUB_DROPIN="/etc/default/grub.d/99-rgb-linux-controller.cfg"
REBOOT_NEEDED=0

info()  { echo -e "\033[0;34m==>\033[0m $*"; }
ok()    { echo -e "\033[0;32m  ok\033[0m $*"; }
warn()  { echo -e "\033[1;33m  !!\033[0m $*"; }
fail()  { echo -e "\033[0;31merror:\033[0m $*" >&2; exit 1; }

require_root() {
    [[ $EUID -eq 0 ]] || fail "run with sudo: sudo $0 $*"
    command -v apt-get >/dev/null || fail "only Debian/Ubuntu based systems (apt) are supported"
    [[ "$(uname -m)" == "x86_64" ]] || fail "only x86_64 is supported"
}

# ------------------------------------------------------------------ OpenRGB

openrgb_major() {
    command -v openrgb >/dev/null || { echo 0; return; }
    openrgb --version 2>/dev/null | sed -n 's/.*OpenRGB \([0-9]\+\)\..*/\1/p' | head -1 | grep . || echo 0
}

openrgb_version() {
    openrgb --version 2>/dev/null | sed -n 's/.*Version:[[:space:]]*//p' | head -1
}

# Pick the Debian build matching the system glibc (trixie needs >= 2.38).
debian_flavor() {
    local glibc
    glibc="$(ldd --version | head -1 | grep -oE '[0-9]+\.[0-9]+$')"
    if [[ "$(printf '%s\n2.38\n' "$glibc" | sort -V | head -1)" == "2.38" ]]; then
        echo trixie
    else
        echo bookworm
    fi
}

asset_url() {  # $1 = API url, $2 = regex
    curl -fsSL "$1" | python3 -c '
import json, re, sys
pattern = re.compile(sys.argv[1])
for asset in json.load(sys.stdin)["assets"]:
    if pattern.search(asset["name"]):
        print(asset["browser_download_url"]); break
' "$2"
}

install_openrgb() {
    info "OpenRGB"
    if [[ "$(openrgb_major)" -ge 1 ]]; then
        ok "OpenRGB $(openrgb_version) already installed"
    else
        local flavor tmp urls=()
        flavor="$(debian_flavor)"
        tmp="$(mktemp -d)"
        urls+=("$(asset_url "$HIDAPI_API" "^libhidapi-hotplug-hidraw0_.*_${flavor}_amd64\.deb$")")
        urls+=("$(asset_url "$HIDAPI_API" "^libhidapi-hotplug-libusb0_.*_${flavor}_amd64\.deb$")")
        urls+=("$(asset_url "$OPENRGB_API" "^openrgb_.*_amd64_${flavor}_.*\.deb$")")
        for url in "${urls[@]}"; do
            [[ -n "$url" ]] || fail "could not find the OpenRGB packages for Debian $flavor on Codeberg"
            curl -fsSL "$url" -o "$tmp/$(basename "$url")"
        done
        chmod 0644 "$tmp"/*.deb
        apt-get install -y "$tmp"/*.deb
        rm -rf "$tmp"
        ok "OpenRGB $(openrgb_version) installed ($flavor build)"
    fi

    # Version 2.x of this project shipped its own server unit; OpenRGB 1.x
    # ships openrgb.service, which runs as root so it can reach SMBus memory.
    if [[ -f /etc/systemd/system/openrgb-server.service ]]; then
        systemctl disable --now openrgb-server.service 2>/dev/null || true
        rm -f /etc/systemd/system/openrgb-server.service
        ok "removed legacy openrgb-server.service"
    fi
    systemctl daemon-reload
    systemctl enable --now openrgb.service >/dev/null 2>&1 \
        && ok "openrgb.service enabled (SDK server on 127.0.0.1:6742)" \
        || warn "could not start openrgb.service now; it will start on boot"
}

# ------------------------------------------------------------- SMBus / I2C

setup_smbus() {
    info "SMBus access for RGB memory"
    local module=""
    case "$(grep -m1 vendor_id /proc/cpuinfo | awk '{print $NF}')" in
        *AMD*)   module="i2c-piix4" ;;
        *Intel*) module="i2c-i801" ;;
    esac
    { echo "i2c-dev"; [[ -n "$module" ]] && echo "$module"; } > /etc/modules-load.d/rgb-i2c.conf
    modprobe i2c-dev 2>/dev/null || true
    [[ -n "$module" ]] && modprobe "$module" 2>/dev/null || true
    ok "i2c-dev${module:+ and $module} load on boot"

    # Many boards reserve the SMBus in ACPI; the kernel then refuses access and
    # RGB memory is not detected. acpi_enforce_resources=lax lifts that.
    if grep -q acpi_enforce_resources=lax /proc/cmdline; then
        ok "acpi_enforce_resources=lax already active"
    elif grep -qs acpi_enforce_resources=lax /etc/default/grub "$GRUB_DROPIN"; then
        ok "acpi_enforce_resources=lax configured; active after reboot"
        REBOOT_NEEDED=1
    elif dmesg 2>/dev/null | grep -qiE 'conflicts with OpRegion.*SMB'; then
        mkdir -p /etc/default/grub.d
        cat > "$GRUB_DROPIN" <<'EOF'
# Added by rgb-linux-controller: let OpenRGB access RGB memory over SMBus.
GRUB_CMDLINE_LINUX_DEFAULT="$GRUB_CMDLINE_LINUX_DEFAULT acpi_enforce_resources=lax"
EOF
        if command -v update-grub >/dev/null; then
            update-grub >/dev/null 2>&1
        elif command -v grub2-mkconfig >/dev/null; then
            grub2-mkconfig -o /boot/grub2/grub.cfg >/dev/null 2>&1
        fi
        ok "added acpi_enforce_resources=lax ($GRUB_DROPIN)"
        REBOOT_NEEDED=1
    else
        ok "no SMBus/ACPI conflict detected"
    fi
}

# ------------------------------------------------------- rgb-linux-controller

install_controller() {
    info "rgb-linux-controller $VERSION"
    apt-get install -y -qq python3-venv python3-gi python3-gi-cairo gir1.2-gtk-3.0 gir1.2-webkit2-4.1 \
        gir1.2-ayatanaappindicator3-0.1 i2c-tools curl >/dev/null

    # System site packages give the tray app access to GTK (python3-gi).
    rm -rf "$INSTALL_DIR/venv"
    python3 -m venv --system-site-packages "$INSTALL_DIR/venv"
    "$INSTALL_DIR/venv/bin/pip" install --quiet --disable-pip-version-check "$REPO_DIR"
    ln -sf "$INSTALL_DIR/venv/bin/rgb-controller" /usr/local/bin/rgb-controller
    ln -sf "$INSTALL_DIR/venv/bin/rgb-controller-tray" /usr/local/bin/rgb-controller-tray
    ok "commands: rgb-controller, rgb-controller-tray"

    install -Dm0644 "$REPO_DIR/data/rgb-linux-controller.svg" \
        /usr/share/icons/hicolor/scalable/apps/rgb-linux-controller.svg
    install -Dm0644 "$REPO_DIR/data/rgb-linux-controller-symbolic.svg" \
        /usr/share/icons/hicolor/symbolic/apps/rgb-linux-controller-symbolic.svg
    gtk-update-icon-cache -q /usr/share/icons/hicolor 2>/dev/null || true
    install -Dm0644 "$REPO_DIR/data/rgb-linux-controller.desktop" \
        /usr/share/applications/rgb-linux-controller.desktop
    install -Dm0644 "$REPO_DIR/data/rgb-linux-controller-autostart.desktop" \
        /etc/xdg/autostart/rgb-linux-controller.desktop
    # Desktop entry and udev rule from version 2.x are no longer needed.
    rm -f /usr/share/applications/rgb-controller.desktop /etc/udev/rules.d/99-rgb-permissions.rules
    ok "tray app in the app menu and started at login"
}

uninstall() {
    info "Removing rgb-linux-controller"
    rm -f /usr/local/bin/rgb-controller /usr/local/bin/rgb-controller-tray \
        /usr/share/applications/rgb-linux-controller.desktop \
        /etc/xdg/autostart/rgb-linux-controller.desktop \
        /usr/share/icons/hicolor/scalable/apps/rgb-linux-controller.svg \
        /usr/share/icons/hicolor/symbolic/apps/rgb-linux-controller-symbolic.svg
    rm -rf "$INSTALL_DIR"
    ok "removed. OpenRGB was kept: sudo apt remove openrgb to remove it."
    if [[ -f "$GRUB_DROPIN" ]]; then
        warn "the SMBus kernel option is still set; to remove it:"
        warn "  sudo rm $GRUB_DROPIN && sudo update-grub"
    fi
}

main() {
    require_root "$@"
    if [[ "${1:-}" == "--uninstall" ]]; then
        uninstall
        return
    fi
    echo "RGB Linux Controller $VERSION installer"
    install_openrgb
    setup_smbus
    install_controller

    echo
    if [[ $REBOOT_NEEDED -eq 1 ]]; then
        warn "Reboot once so RGB memory can be detected."
    fi
    echo "Done. Open \"RGB Controller\" from the app menu, or run: rgb-controller --list"
}

main "$@"
