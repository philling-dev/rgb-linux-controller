#!/bin/bash

# RGB Linux Controller - Quick Start Examples
# Basic usage examples for RGB control

echo "RGB Linux Controller - Quick Start Examples"
echo "================================================"

# Check if script is run as root
if [[ $EUID -ne 0 ]]; then
   echo "Please run as root: sudo $0"
   exit 1
fi

echo "Listing detected RGB devices..."
rgb-controller --list

echo ""
echo "Basic color examples:"

echo "Setting all devices to RED..."
rgb-controller red
sleep 3

echo "Setting all devices to BLUE..."
rgb-controller blue --no-save
sleep 3

echo "Setting all devices to GREEN..."
rgb-controller green --no-save
sleep 3

echo ""
echo "Effect examples:"

echo "Purple with breathing effect..."
rgb-controller purple --mode breathing --no-save
sleep 5

echo "Cyan wave..."
rgb-controller cyan --mode wave --no-save
sleep 5

echo ""
echo "Advanced examples:"

echo "Custom hex color..."
rgb-controller "#FF6600" --no-save  # Orange
sleep 3

echo "Rainbow effect (color is ignored for this mode)..."
rgb-controller blue --mode rainbow --no-save
sleep 5

echo ""
echo "Targeting a single category (memory only)..."
rgb-controller green --kind memory --no-save
sleep 3

echo ""
rgb-controller --restore >/dev/null
echo "Demo complete (your saved lighting was restored)."
echo "Use 'rgb-controller --help' for more options, or open the RGB Controller app."
echo "Try: rgb-controller [color] --mode [effect] --kind [category]"