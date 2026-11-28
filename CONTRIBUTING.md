# Contributing to RGB Linux Controller

Thank you for your interest in contributing to RGB Linux Controller! This document provides guidelines for contributing to the project.

## Quick Start

1. Fork the repository
2. Create a feature branch: `git checkout -b feature/amazing-feature`
3. Make your changes
4. Test thoroughly
5. Commit with clear messages: `git commit -m 'Add amazing feature'`
6. Push to your branch: `git push origin feature/amazing-feature`
7. Open a Pull Request

## Types of Contributions

### Hardware Support
- Adding support for new RGB devices
- Improving existing device protocols
- Hardware compatibility testing

### Bug Fixes
- Fixing device detection issues
- Resolving permission problems
- Correcting installation scripts

### Documentation
- Improving setup guides
- Adding troubleshooting steps
- Hardware compatibility lists

### Features
- New RGB effects
- Better user interfaces
- Performance improvements

## Testing Guidelines

### Hardware Testing
Before submitting hardware support:

1. Test on clean Ubuntu/Mint installation
2. Document hardware specifications
3. Verify detection and control functionality
4. Test with different RGB modes

### Code Testing
Every code change must ship with unit tests. The suite mocks all hardware, so
it runs anywhere without an OpenRGB server or RGB devices:

```bash
# Install the package with dev tooling
python3 -m venv --system-site-packages .venv
.venv/bin/pip install -e ".[dev]"

# Run the full unit-test suite
.venv/bin/pytest

# Format and lint before opening a PR
black src tests
flake8 src tests
```

Then verify against real hardware when possible:

```bash
sudo ./install.sh          # test the installer
rgb-controller --list      # device detection
rgb-controller blue        # device control
```

## Hardware Support Submission

When adding new hardware support, include:

### 1. Hardware Information
```bash
# Device details
lsusb -v -d [vendor:product]
sudo i2cdetect -l
sudo i2cdetect -y -r [bus]

# System information  
lsb_release -a
uname -a
```

### 2. Detection Code
Most devices work out of the box through OpenRGB. If a device needs a new
category, extend `_NAME_KIND_RULES` / `classify_by_name()` in `src/rgb_controller/backends.py`
and add a matching case to `TestClassifyByName` in `tests/test_backends.py`. Devices whose
built-in effects use unusual mode names can be mapped in `EFFECT_MODES`
(`src/rgb_controller/effects.py`).

### 3. Protocol Implementation
Device protocols live in OpenRGB itself — if your device isn't detected, the fix
usually belongs upstream in [OpenRGB](https://openrgb.org/). Open an issue here
so we can track compatibility and, if useful, add a category mapping.

### 4. Testing Results
- Provide before/after photos
- Test multiple modes/colors
- Document any limitations

## Code Style

### Python
- Follow PEP 8 (run `black` and `flake8`)
- Type hints on every function
- Docstrings on public functions
- Raise the typed exceptions from `errors.py` instead of bare `Exception`

```python
def resolve_mode(requested: str, available: Sequence[str]) -> Optional[str]:
    """Pick the device mode that best implements ``requested``.

    Args:
        requested: Generic effect or device mode name.
        available: Mode names the device supports.

    Returns:
        The device's mode name, or ``None`` if nothing matches.
    """
```

### Interface (`src/rgb_controller/ui/`)
- Plain HTML/CSS/JS, no build step and no network access (strict CSP)
- Effect math in `app.js` must mirror `engine.py` — update both and the engine tests together
- Check every visual change with the snapshot tool before opening a pull request:

```bash
.venv/bin/python tools/ui_snapshot.py /tmp/ui.png lighting 1280 800
RGB_CONTROLLER_THEME=dark .venv/bin/python tools/ui_snapshot.py /tmp/ui-dark.png color
```

### Shell Scripts
- Use `set -e` for error handling
- Quote variables: `"$variable"`
- Add comments for complex logic
- Test on multiple distributions

```bash
#!/bin/bash
set -e

detect_hardware() {
    local device_type="$1"
    echo "Detecting $device_type devices..."
    
    # Implementation
}
```

## File Organization

```
src/rgb_controller/
├── cli.py           # Command-line entry point (rgb-controller)
├── controller.py    # High-level orchestration (RGBController)
├── backends.py      # SDK + CLI backends and device classification
├── colors.py        # Color parsing (named + hex)
└── errors.py        # Typed exceptions
tests/               # pytest suite mirroring each module above
```

## Bug Reports

When reporting bugs, include:

### System Information
```bash
# Distribution
lsb_release -a

# Kernel version
uname -a

# Installation method
cat /var/log/rgb-linux-installer.log | tail -50
```

### Hardware Information
```bash
# RGB devices
sudo openrgb --list-devices

# I2C devices
sudo i2cdetect -l

# USB devices
lsusb | grep -i rgb
```

### Error Details
- Complete error messages
- Steps to reproduce
- Expected vs actual behavior
- Screenshots if relevant

## Pull Request Checklist

- [ ] Code follows project style guidelines
- [ ] Changes are tested on target hardware
- [ ] Documentation is updated
- [ ] Commit messages are clear
- [ ] No sensitive information in commits
- [ ] Hardware compatibility is documented

## New Feature Proposals

For major features, please:

1. Open an issue first to discuss
2. Provide use case and benefits
3. Consider backward compatibility
4. Plan testing approach

## Getting Help

- **Issues**: Use GitHub issues for bugs and feature requests
- **Discussions**: Use GitHub discussions for questions
- **Email**: Contact maintainer for sensitive issues

## Recognition

Contributors will be recognized in:
- README.md contributors section
- Release notes
- Project documentation

Thank you for helping make RGB control accessible on Linux!