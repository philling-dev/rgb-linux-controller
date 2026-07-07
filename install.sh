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
    echo -e "${GREEN}✅ $1${NC}"
}

print_warning() {
    echo -e "${YELLOW}⚠️  $1${NC}"
}

print_error() {
    echo -e "${RED}❌ $1${NC}"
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
    
    # Check if parameter already exists
    if grep -q "acpi_enforce_resources=lax" /etc/default/grub; then
        print_success "ACPI parameter already configured"
        return 0
    fi
    
    # Add ACPI parameter to GRUB
    sed -i 's/GRUB_CMDLINE_LINUX=""/GRUB_CMDLINE_LINUX="acpi_enforce_resources=lax"/' /etc/default/grub
    
    # If the line was empty, try the other format
    if ! grep -q "acpi_enforce_resources=lax" /etc/default/grub; then
        sed -i 's/GRUB_CMDLINE_LINUX="\(.*\)"/GRUB_CMDLINE_LINUX="\1 acpi_enforce_resources=lax"/' /etc/default/grub
    fi
    
    # Update GRUB
    update-grub
    
    print_success "ACPI SMBus conflict fix applied"
    print_warning "System reboot required for memory RGB detection"
    log "ACPI parameter added to GRUB"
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
    echo "🔍 USB RGB Controllers:"
    lsusb | grep -i -E "(rgb|led|corsair|aigo|cooler|deep|ite|gigabyte)" || echo "  None detected"
    
    # Detect I2C devices
    echo -e "\n🔍 I2C Devices:"
    i2cdetect -l | head -5
    
    # Test OpenRGB detection
    echo -e "\n🔍 OpenRGB Device Detection:"
    if command -v openrgb &> /dev/null; then
        openrgb --list-devices 2>/dev/null | grep -E "^[0-9]+:" || echo "  Run after reboot for full detection"
    else
        echo "  OpenRGB not found"
    fi
    
    log "Hardware detection completed"
}

install_rgb_controller() {
    print_section "Installing RGB Controller Package"

    # Install the Python package from this repository. --break-system-packages
    # keeps it working on PEP 668 "externally managed" distros (Ubuntu 23.04+).
    echo "Installing rgb-linux-controller (and openrgb-python SDK)..."
    if pip3 install --break-system-packages "$REPO_DIR" 2>/dev/null \
        || pip3 install "$REPO_DIR"; then
        print_success "Python package installed (provides 'rgb-controller')"
    else
        print_error "Failed to install the Python package"
        exit 1
    fi

    # Confirm the console script is reachable.
    if command -v rgb-controller &> /dev/null; then
        print_success "'rgb-controller' command available"
    else
        print_warning "'rgb-controller' not on PATH; try: python3 -m rgb_controller.cli"
    fi

    log "RGB Controller package installed"
}

install_openrgb_service() {
    print_section "Enabling OpenRGB SDK Server"

    # A background OpenRGB server lets rgb-controller use the fast SDK path
    # instead of spawning the binary on every call.
    cat > /etc/systemd/system/openrgb-server.service << 'EOF'
[Unit]
Description=OpenRGB SDK Server
After=network.target

[Service]
Type=simple
ExecStart=/usr/bin/openrgb --server --server-host 127.0.0.1 --server-port 6742
Restart=on-failure
RestartSec=3

[Install]
WantedBy=multi-user.target
EOF

    systemctl daemon-reload
    if systemctl enable --now openrgb-server.service 2>/dev/null; then
        print_success "openrgb-server service enabled and started"
    else
        print_warning "Could not start openrgb-server now (will start after reboot)"
    fi

    log "OpenRGB SDK server service configured"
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

# Advanced usage
sudo rgb-controller purple --mode "Rainbow Wave"
```

## Supported Colors
red, green, blue, white, purple, yellow, cyan, orange, pink, off
Or use hex codes: #FF0000, #00FF00, #0000FF

## Supported Modes
Static, Breathing, Rainbow Wave, Color Pulse, Color Shift

## Troubleshooting

If devices are not detected:
1. Reboot your system (required after installation)
2. Check BIOS RGB settings
3. Run: sudo openrgb --list-devices

## Hardware Compatibility
- ✅ Corsair Vengeance RGB Memory
- ✅ AIGO RGB Fans 
- ✅ Gigabyte AORUS motherboards
- ✅ Most OpenRGB compatible devices
EOF
    
    print_success "Documentation created"
    log "Documentation created"
}

setup_permissions() {
    print_section "Setting Up Permissions"
    
    # Add user to i2c group if exists
    if getent group i2c > /dev/null 2>&1; then
        if [[ -n "$SUDO_USER" ]]; then
            usermod -a -G i2c "$SUDO_USER"
            print_success "User added to i2c group"
        fi
    fi
    
    # Set permissions for hidraw devices
    cat > /etc/udev/rules.d/99-rgb-permissions.rules << EOF
# RGB Controller permissions
KERNEL=="hidraw*", SUBSYSTEM=="hidraw", MODE="0666"
SUBSYSTEM=="i2c-dev", MODE="0666"
EOF
    
    udevadm control --reload-rules
    
    print_success "Permissions configured"
    log "Permissions and udev rules configured"
}

run_system_test() {
    print_section "Running System Test"
    
    echo "Testing RGB detection..."
    
    # Test I2C
    if command -v i2cdetect &> /dev/null; then
        echo "✅ I2C tools available"
    else
        echo "❌ I2C tools missing"
    fi
    
    # Test OpenRGB
    if command -v openrgb &> /dev/null; then
        echo "✅ OpenRGB installed"
        
        # Quick device count
        device_count=$(openrgb --list-devices 2>/dev/null | grep -c "^[0-9]:" || echo "0")
        echo "📊 Detected $device_count RGB device(s)"
        
        if [[ $device_count -eq 0 ]]; then
            print_warning "No devices detected - reboot may be required"
        fi
    else
        echo "❌ OpenRGB not found"
    fi
    
    # Test RGB Controller
    if command -v rgb-controller &> /dev/null; then
        echo "✅ RGB Controller command installed"
    else
        echo "❌ RGB Controller command missing"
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
    
    echo -e "${YELLOW}🔄 IMPORTANT: Please reboot your system now for full RGB support${NC}"
    echo ""
    echo "After reboot, test with:"
    echo "  sudo rgb-controller --list"
    echo "  sudo rgb-controller blue"
    echo ""
    echo "📚 Documentation: $INSTALL_DIR/README.md"
    echo "📝 Log file: $LOG_FILE"
    echo ""
    echo -e "${CYAN}🎉 Enjoy your RGB Linux setup!${NC}"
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
    install_openrgb
    detect_rgb_hardware
    install_rgb_controller
    install_openrgb_service
    create_desktop_entry
    create_documentation
    setup_permissions
    run_system_test
    cleanup
    print_final_instructions
    
    log "RGB Linux installation completed successfully"
}

# Error handling
trap 'echo -e "\n${RED}Installation failed. Check log: $LOG_FILE${NC}"; exit 1' ERR

# Run main installation
main "$@"