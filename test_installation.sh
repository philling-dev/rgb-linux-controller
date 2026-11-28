#!/bin/bash
# RGB Linux Controller - installation check (no root needed).
# Usage: ./test_installation.sh

PASS=0
FAIL=0
pass() { echo -e "\033[0;32m  ok\033[0m  $*"; PASS=$((PASS + 1)); }
fail() { echo -e "\033[0;31mfail\033[0m  $*"; FAIL=$((FAIL + 1)); }
warn() { echo -e "\033[1;33mwarn\033[0m  $*"; }

echo "RGB Linux Controller - installation check"
echo

# OpenRGB
if command -v openrgb >/dev/null; then
    version="$(openrgb --version 2>/dev/null | sed -n 's/.*Version:[[:space:]]*//p' | head -1)"
    case "$version" in
        1.*|[2-9].*) pass "OpenRGB $version" ;;
        *) fail "OpenRGB $version is too old (1.x required): sudo ./install.sh" ;;
    esac
else
    fail "OpenRGB not installed: sudo ./install.sh"
fi

if systemctl is-active --quiet openrgb.service; then
    pass "openrgb.service is running"
else
    fail "openrgb.service is not running: sudo systemctl enable --now openrgb"
fi

if timeout 2 bash -c '</dev/tcp/127.0.0.1/6742' 2>/dev/null; then
    pass "SDK server reachable on 127.0.0.1:6742"
else
    fail "SDK server not reachable on 127.0.0.1:6742"
fi

# SMBus (RGB memory)
if [[ -e /dev/i2c-0 ]] || lsmod | grep -q '^i2c_dev'; then
    pass "i2c-dev available"
else
    warn "i2c-dev not loaded (needed for RGB memory): sudo modprobe i2c-dev"
fi
if command -v i2cdetect >/dev/null && i2cdetect -l 2>/dev/null | grep -qiE 'smbus (piix4|i801)'; then
    pass "SMBus adapter present"
elif dmesg 2>/dev/null | grep -qiE 'conflicts with OpRegion.*SMB'; then
    warn "SMBus blocked by ACPI; reboot after install so acpi_enforce_resources=lax applies"
else
    warn "No SMBus adapter listed (fine if you have no RGB memory)"
fi

# rgb-linux-controller
for cmd in rgb-controller rgb-controller-tray; do
    if command -v "$cmd" >/dev/null; then pass "$cmd installed"; else fail "$cmd missing: sudo ./install.sh"; fi
done

python3 - <<'EOF' && pass "GTK, WebKitGTK and AppIndicator bindings" || fail "Missing GUI bindings (python3-gi, gir1.2-webkit2-4.1, gir1.2-ayatanaappindicator3-0.1)"
import gi
gi.require_version("Gtk", "3.0")
gi.require_version("WebKit2", "4.1")
gi.require_version("AyatanaAppIndicator3", "0.1")
from gi.repository import Gtk, WebKit2, AyatanaAppIndicator3  # noqa: F401
EOF

if command -v rgb-controller >/dev/null; then
    devices="$(rgb-controller --list 2>/dev/null | grep -c 'Device [0-9]*:')"
    if [[ "$devices" -gt 0 ]]; then
        pass "$devices RGB device(s) detected"
    else
        fail "No RGB devices detected (see docs/INSTALLATION.md, Troubleshooting)"
    fi
fi

echo
echo "$PASS passed, $FAIL failed"
[[ $FAIL -eq 0 ]]
