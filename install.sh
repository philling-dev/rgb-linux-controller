#!/bin/bash

# RGB Linux Auto-Installer
# Automatic RGB hardware detection and control setup for Linux
# Supports: Corsair RGB Memory, AIGO Fans, Gigabyte motherboards
# Author: Guilherme Campos
# Repository: https://github.com/philling-dev/rgb-linux-controller

set -e

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
PURPLE='\033[0;35m'
CYAN='\033[0;36m'
NC='\033[0m' # No Color

# Script info
SCRIPT_VERSION="2.0.0"
SCRIPT_NAME="RGB Linux Auto-Installer"

# Directory this installer lives in (so we can pip-install the local package).
REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# URLs and paths
OPENRGB_URL="https://openrgb.org/releases/release_0.9/openrgb_0.9_amd64_bookworm_b5f46e3.deb"
INSTALL_DIR="/opt/rgb-linux-controller"
TEMP_DIR="/tmp/rgb-linux-installer"

# Logging
LOG_FILE="/var/log/rgb-linux-installer.log"

log() {
    echo "$(date '+%Y-%m-%d %H:%M:%S') - $1" | tee -a "$LOG_FILE"
}

print_header() {
    echo -e "${CYAN}"
    echo "╔══════════════════════════════════════════════════════════════╗"
    echo "║                    RGB Linux Controller                      ║"
    echo "║              Automatic Installation Script                   ║"
    echo "║                     Version $SCRIPT_VERSION                         ║"
    echo "╚══════════════════════════════════════════════════════════════╝"
    echo -e "${NC}"
}

print_section() {
    echo -e "\n${BLUE}▓▓▓ $1 ▓▓▓${NC}"
}

print_success() {
    echo -e "${GREEN}$1${NC}"
}

print_warning() {
    echo -e "${YELLOW}$1${NC}"
}

print_error() {
    echo -e "${RED}$1${NC}"
}

check_root() {
    if [[ $EUID -ne 0 ]]; then
        print_error "This script must be run as root"
        echo "Please run: sudo $0"
        exit 1
    fi
}

check_distribution() {
    print_section "Checking Linux Distribution"
    
    if command -v lsb_release &> /dev/null; then
        DISTRO=$(lsb_release -si)
        VERSION=$(lsb_release -sr)
        echo "Detected: $DISTRO $VERSION"
        
        case $DISTRO in
            "Ubuntu"|"LinuxMint"|"Pop")
                print_success "Supported distribution detected"
                ;;
            *)
                print_warning "Untested distribution. Proceeding anyway..."
                ;;
        esac
    else
        print_warning "Could not detect distribution. Assuming Ubuntu-based."
    fi
    
    log "Distribution check completed: $DISTRO $VERSION"
}

create_directories() {
    print_section "Creating Directories"
    
    mkdir -p "$INSTALL_DIR"
    mkdir -p "$TEMP_DIR"
    mkdir -p "/etc/rgb-linux-controller"
    
    print_success "Directories created"
    log "Directories created successfully"
}

backup_grub() {
    print_section "Backing up GRUB Configuration"
    
    if [[ -f /etc/default/grub ]]; then
        cp /etc/default/grub /etc/default/grub.backup.$(date +%Y%m%d_%H%M%S)
        print_success "GRUB configuration backed up"
        log "GRUB backup created"
    else
        print_error "GRUB configuration not found"
        exit 1
    fi
}

fix_acpi_conflict() {
    print_section "Fixing ACPI SMBus Conflicts"

    # Already active in the running kernel? Nothing to do.
    if grep -q "acpi_enforce_resources=lax" /proc/cmdline 2>/dev/null; then
        print_success "ACPI parameter already active in kernel"
        return 0
    fi

    # Use a GRUB drop-in instead of sed-editing /etc/default/grub. This is
    # idempotent and robust against single/double quotes and the
    # GRUB_CMDLINE_LINUX vs GRUB_CMDLINE_LINUX_DEFAULT distinction that broke
    # the old sed approach on several distros.
    local dropin="/etc/default/grub.d/99-rgb-linux-controller.cfg"
    if [[ -d /etc/default/grub.d ]]; then
        cat > "$dropin" << 'EOF'
# Added by rgb-linux-controller: resolve ACPI SMBus conflict so OpenRGB can
# access RGB memory over I2C/SMBus.
GRUB_CMDLINE_LINUX="$GRUB_CMDLINE_LINUX acpi_enforce_resources=lax"
EOF
        print_success "ACPI parameter added via GRUB drop-in ($dropin)"
    elif ! grep -q "acpi_enforce_resources=lax" /etc/default/grub; then
        # Fallback for distros without grub.d: append to the existing value,
        # handling both single and double quotes.
        if grep -qE '^GRUB_CMDLINE_LINUX=' /etc/default/grub; then
            sed -i -E \
                's/^(GRUB_CMDLINE_LINUX=)"(.*)"/\1"\2 acpi_enforce_resources=lax"/; '\
"s/^(GRUB_CMDLINE_LINUX=)'(.*)'/\\1'\\2 acpi_enforce_resources=lax'/" \
                /etc/default/grub
        else
            echo 'GRUB_CMDLINE_LINUX="acpi_enforce_resources=lax"' >> /etc/default/grub
        fi
        print_success "ACPI parameter added to /etc/default/grub"
    else
        print_success "ACPI parameter already configured"
    fi

    # Regenerate the GRUB config (command name varies by distro).
    if command -v update-grub &> /dev/null; then
        update-grub
    elif command -v grub2-mkconfig &> /dev/null; then
        grub2-mkconfig -o /boot/grub2/grub.cfg
    else
        print_warning "Could not find update-grub/grub2-mkconfig; regenerate GRUB manually"
    fi

    print_warning "System reboot required for memory RGB detection"
    log "ACPI parameter configured for GRUB"
}

setup_i2c_modules() {
    print_section "Loading I2C Kernel Modules"

    # OpenRGB reaches RGB memory and some motherboard controllers over I2C/SMBus.
    # i2c-dev is always required; the chipset driver depends on the CPU vendor.
    local vendor chipset_module=""
    vendor="$(grep -m1 -i 'vendor_id' /proc/cpuinfo | awk '{print $NF}')"
    case "$vendor" in
        *AMD*) chipset_module="i2c-piix4" ;;
        *Intel*) chipset_module="i2c-i801" ;;
        *) print_warning "Unknown CPU vendor; loading i2c-dev only" ;;
    esac

    modprobe i2c-dev 2>/dev/null || print_warning "Could not load i2c-dev now"
    if [[ -n "$chipset_module" ]]; then
        modprobe "$chipset_module" 2>/dev/null \
            || print_warning "Could not load $chipset_module now (may load after reboot)"
    fi

    # Persist across reboots.
    {
        echo "i2c-dev"
        [[ -n "$chipset_module" ]] && echo "$chipset_module"
    } > /etc/modules-load.d/rgb-i2c.conf

    print_success "I2C modules configured (i2c-dev${chipset_module:+, $chipset_module})"
    log "I2C modules set up: i2c-dev $chipset_module"
}

install_system_dependencies() {
    print_section "Installing System Dependencies"
    
    echo "Updating package lists..."
    apt update -qq
    
    PACKAGES=(
        "i2c-tools"
        "python3"
        "python3-pip"
        "python3-smbus"
        "python3-venv"
        "liquidctl"
        "wget"
        "curl"
        "git"
    )
    
    for package in "${PACKAGES[@]}"; do
        echo "Installing $package..."
        if apt install -y -qq "$package"; then
            print_success "$package installed"
        else
            print_warning "Failed to install $package, continuing..."
        fi
    done
    
    log "System dependencies installation completed"
}

install_openrgb() {
    print_section "Installing OpenRGB"
    
    cd "$TEMP_DIR"
    
    # Download OpenRGB
    echo "Downloading OpenRGB..."
    if wget -q "$OPENRGB_URL" -O openrgb.deb; then
        print_success "OpenRGB downloaded"
    else
        print_error "Failed to download OpenRGB"
        exit 1
    fi
    
    # Install OpenRGB
    echo "Installing OpenRGB..."
    if dpkg -i openrgb.deb 2>/dev/null; then
        print_success "OpenRGB installed successfully"
    else
        echo "Resolving dependencies..."
        apt-get install -f -y -qq
        print_success "OpenRGB installed with dependencies resolved"
    fi
    
    log "OpenRGB installation completed"
}

detect_rgb_hardware() {
    print_section "Detecting RGB Hardware"
    
    echo "Scanning for RGB devices..."
    
    # Detect USB devices
    echo "USB RGB Controllers:"
    lsusb | grep -i -E "(rgb|led|corsair|aigo|cooler|deep|ite|gigabyte)" || echo "  None detected"
    
    # Detect I2C devices
    echo -e "\nI2C Devices:"
    i2cdetect -l | head -5
    
    # Test OpenRGB detection
    echo -e "\nOpenRGB Device Detection:"
    if command -v openrgb &> /dev/null; then
        openrgb --list-devices 2>/dev/null | grep -E "^[0-9]+:" || echo "  Run after reboot for full detection"
    else
        echo "  OpenRGB not found"
    fi
    
    log "Hardware detection completed"
}

install_rgb_controller() {
    print_section "Installing RGB Controller Package"

    # Install into a dedicated virtualenv instead of polluting the system
    # Python (avoids PEP 668 "externally managed" errors and apt conflicts).
    local venv="$INSTALL_DIR/venv"
    echo "Creating virtualenv at $venv..."
    if ! python3 -m venv "$venv"; then
        print_error "Failed to create virtualenv (is python3-venv installed?)"
        exit 1
    fi

    echo "Installing rgb-linux-controller (and openrgb-python SDK)..."
    if "$venv/bin/pip" install --quiet --upgrade pip \
        && "$venv/bin/pip" install --quiet "$REPO_DIR"; then
        print_success "Python package installed into venv"
    else
        print_error "Failed to install the Python package"
        exit 1
    fi

    # Expose the console script system-wide via a symlink.
    ln -sf "$venv/bin/rgb-controller" /usr/local/bin/rgb-controller

    if command -v rgb-controller &> /dev/null; then
        print_success "'rgb-controller' command available"
    else
        print_warning "'rgb-controller' not on PATH; add /usr/local/bin"
    fi

    log "RGB Controller package installed into $venv"
}

install_openrgb_service() {
    print_section "Enabling OpenRGB SDK Server"

    # Run the server as a dedicated unprivileged system user in the hardware
    # access groups, rather than as root. The udev rules from setup_permissions
    # grant this user I2C/HID access (group-scoped, not world-writable), which
    # is a much smaller attack surface than a root server on an unauthenticated
    # TCP socket.
    local svc_user="openrgb"
    if ! getent passwd "$svc_user" > /dev/null 2>&1; then
        useradd --system --no-create-home --shell /usr/sbin/nologin "$svc_user" \
            2>/dev/null || true
    fi
    # Add to the groups that own the hardware nodes (created if missing).
    for grp in i2c plugdev; do
        getent group "$grp" > /dev/null 2>&1 || groupadd --system "$grp"
        usermod -a -G "$grp" "$svc_user" 2>/dev/null || true
    done

    local openrgb_bin
    openrgb_bin="$(command -v openrgb || echo /usr/bin/openrgb)"

    cat > /etc/systemd/system/openrgb-server.service << EOF
[Unit]
Description=OpenRGB SDK Server
After=network.target

[Service]
Type=simple
User=$svc_user
SupplementaryGroups=i2c plugdev
ExecStart=$openrgb_bin --server --server-host 127.0.0.1 --server-port 6742
Restart=on-failure
RestartSec=3
# Hardening
NoNewPrivileges=true
ProtectSystem=strict
ProtectHome=true
PrivateTmp=true

[Install]
WantedBy=multi-user.target
EOF

    systemctl daemon-reload
    if systemctl enable --now openrgb-server.service 2>/dev/null; then
        print_success "openrgb-server service enabled (runs as '$svc_user', not root)"
    else
        print_warning "Could not start openrgb-server now (will start after reboot)"
    fi
    print_warning "If some devices need root SMBus access, run the server manually with sudo"

    log "OpenRGB SDK server service configured (user=$svc_user)"
}

create_desktop_entry() {
    print_section "Creating Desktop Entry"
    
    cat > /usr/share/applications/rgb-controller.desktop << EOF
[Desktop Entry]
Name=RGB Controller
Comment=Control RGB lighting on Linux
Exec=pkexec rgb-controller --list
Icon=preferences-color
Terminal=true
Type=Application
Categories=System;Settings;
EOF
    
    print_success "Desktop entry created"
    log "Desktop entry created"
}

create_documentation() {
    print_section "Creating Documentation"
    
    cat > "$INSTALL_DIR/README.md" << 'EOF'
# RGB Linux Controller

## Quick Start

```bash
# List detected devices
sudo rgb-controller --list

# Set colors
sudo rgb-controller red
sudo rgb-controller blue --mode Breathing
sudo rgb-controller "#FF6600"

# Target only one category, or set ARGB LED count (fans on a header)
sudo rgb-controller purple --kind memory
sudo rgb-controller --leds 12 --kind motherboard
```

## Supported Colors
red, green, blue, white, purple, yellow, cyan, orange, pink, off
Or use hex codes: #FF0000, #00FF00, #0000FF

## Supported Modes
Modes depend on the device. Common ones: Direct, Static, Breathing, Rainbow.
Use `rgb-controller --list` and check OpenRGB for the exact mode names.

## Troubleshooting

If devices are not detected:
1. Reboot your system (required after installation)
2. Check BIOS RGB settings
3. Run: sudo openrgb --list-devices

## Hardware Compatibility
- Corsair Vengeance RGB Memory
- AIGO RGB Fans 
- Gigabyte AORUS motherboards
- Most OpenRGB compatible devices
EOF
    
    print_success "Documentation created"
    log "Documentation created"
}

setup_permissions() {
    print_section "Setting Up Permissions"

    # Ensure the hardware-access groups exist, then add the invoking user so
    # they can talk to RGB devices without root.
    for grp in i2c plugdev; do
        getent group "$grp" > /dev/null 2>&1 || groupadd --system "$grp"
    done
    if [[ -n "$SUDO_USER" ]]; then
        usermod -a -G i2c,plugdev "$SUDO_USER"
        print_success "User '$SUDO_USER' added to i2c and plugdev groups"
    fi

    # Grant group-scoped access (0660) instead of world-writable (0666).
    # World-writable I2C/HID lets any local process write to RAM SPD EEPROMs
    # and RGB controllers — a real risk. Scope it to the i2c/plugdev groups.
    cat > /etc/udev/rules.d/99-rgb-permissions.rules << 'EOF'
# RGB Controller permissions (group-scoped, not world-writable)
KERNEL=="hidraw*", SUBSYSTEM=="hidraw", GROUP="plugdev", MODE="0660"
SUBSYSTEM=="i2c-dev", GROUP="i2c", MODE="0660"
EOF

    udevadm control --reload-rules
    udevadm trigger 2>/dev/null || true

    print_warning "Log out and back in for group membership to take effect"
    print_success "Permissions configured"
    log "Permissions and udev rules configured"
}

run_system_test() {
    print_section "Running System Test"
    
    echo "Testing RGB detection..."
    
    # Test I2C
    if command -v i2cdetect &> /dev/null; then
        echo "I2C tools available"
    else
        echo "I2C tools missing"
    fi
    
    # Test OpenRGB
    if command -v openrgb &> /dev/null; then
        echo "OpenRGB installed"
        
        # Quick device count
        device_count=$(openrgb --list-devices 2>/dev/null | grep -cE "^[0-9]+:" || echo "0")
        echo "Detected $device_count RGB device(s)"
        
        if [[ $device_count -eq 0 ]]; then
            print_warning "No devices detected - reboot may be required"
        fi
    else
        echo "OpenRGB not found"
    fi
    
    # Test RGB Controller
    if command -v rgb-controller &> /dev/null; then
        echo "RGB Controller command installed"
    else
        echo "RGB Controller command missing"
    fi

    log "System test completed"
}

cleanup() {
    print_section "Cleaning Up"
    
    rm -rf "$TEMP_DIR"
    
    print_success "Cleanup completed"
    log "Installation cleanup completed"
}

print_final_instructions() {
    echo -e "\n${GREEN}"
    echo "╔══════════════════════════════════════════════════════════════╗"
    echo "║                    INSTALLATION COMPLETE!                   ║"
    echo "╚══════════════════════════════════════════════════════════════╝"
    echo -e "${NC}"
    
    echo -e "${YELLOW}IMPORTANT: Please reboot your system now for full RGB support${NC}"
    echo ""
    echo "After reboot, test with:"
    echo "  sudo rgb-controller --list"
    echo "  sudo rgb-controller blue"
    echo ""
    echo "Documentation: $INSTALL_DIR/README.md"
    echo "Log file: $LOG_FILE"
    echo ""
    echo -e "${CYAN}Enjoy your RGB Linux setup!${NC}"
}

# Main installation flow
main() {
    print_header
    
    log "Starting RGB Linux installation v$SCRIPT_VERSION"
    
    check_root
    check_distribution
    create_directories
    backup_grub
    fix_acpi_conflict
    install_system_dependencies
    setup_i2c_modules
    install_openrgb
    detect_rgb_hardware
    install_rgb_controller
    setup_permissions
    install_openrgb_service
    create_desktop_entry
    create_documentation
    run_system_test
    cleanup
    print_final_instructions
    
    log "RGB Linux installation completed successfully"
}

# Error handling
trap 'echo -e "\n${RED}Installation failed. Check log: $LOG_FILE${NC}"; exit 1' ERR

# Run main installation
main "$@"