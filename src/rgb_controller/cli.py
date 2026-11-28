"""Command-line interface for the RGB Linux Controller.

Usage examples::

    rgb-controller blue
    rgb-controller red --mode Breathing
    rgb-controller "#FF6600" --kind memory
    rgb-controller --leds 12 --kind motherboard   # set ARGB LED count
    rgb-controller --restore                      # re-apply the saved state
    rgb-controller --list
"""

from __future__ import annotations

import argparse
import sys
from typing import Optional, Sequence

from rgb_controller import __version__
from rgb_controller.backends import ALL_KINDS
from rgb_controller.colors import NAMED_COLORS
from rgb_controller.controller import DEFAULT_MODE, RGBController
from rgb_controller.effects import ALL_EFFECTS
from rgb_controller.errors import ColorError, ControllerError
from rgb_controller.state import LightingState, zone_key

# Emoji markers kept as constants so output stays consistent across commands.
_ICON_OK = "✅"
_ICON_FAIL = "❌"
_ICON_INFO = "🌈"
_ICON_WARN = "⚠️"

# Category icons for `--list` output. Every ALL_KINDS value must have an entry.
_KIND_ICONS = {
    "memory": "💾",
    "motherboard": "🔧",
    "cooler": "❄️",
    "gpu": "🎮",
    "keyboard": "⌨️",
    "mouse": "🖱️",
    "ledstrip": "🌈",
    "other": "🔸",
}


def _build_parser() -> argparse.ArgumentParser:
    """Construct the argument parser for the CLI."""
    parser = argparse.ArgumentParser(
        prog="rgb-controller",
        description="Control RGB lighting on Linux via OpenRGB.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Colors: "
            + ", ".join(sorted(NAMED_COLORS))
            + " or a hex code like #FF6600\n"
            "Modes:  generic effects that work on every device: "
            + ", ".join(ALL_EFFECTS)
            + ",\n        or any mode name a device exposes (see --list).\n\n"
            "Examples:\n"
            "  rgb-controller blue\n"
            "  rgb-controller red --mode Breathing\n"
            "  rgb-controller '#FF6600' --kind memory\n"
            "  rgb-controller --leds 12 --kind motherboard\n"
            "  rgb-controller --restore\n"
            "  rgb-controller --list"
        ),
    )
    parser.add_argument("color", nargs="?", help="Color to apply")
    parser.add_argument(
        "--mode",
        default=DEFAULT_MODE,
        help=f"Lighting mode (default: {DEFAULT_MODE})",
    )
    parser.add_argument(
        "--kind",
        choices=sorted(ALL_KINDS),
        help="Only target devices of this category",
    )
    parser.add_argument(
        "--leds",
        type=int,
        metavar="N",
        help="Set the LED count of an ARGB zone (for fans on a header), then exit",
    )
    parser.add_argument(
        "--zone",
        type=int,
        default=0,
        help="Zone index for --leds (default: 0)",
    )
    parser.add_argument(
        "--list",
        action="store_true",
        help="List detected devices and exit",
    )
    parser.add_argument(
        "--restore",
        action="store_true",
        help="Re-apply the last saved lighting and ARGB sizes, then exit",
    )
    parser.add_argument(
        "--no-save",
        action="store_true",
        help="Do not remember this change for --restore",
    )
    parser.add_argument(
        "--no-sdk",
        action="store_true",
        help="Skip the SDK server and use the openrgb binary directly",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    return parser


def _print_devices(controller: RGBController) -> None:
    """Print the detected devices grouped with category icons."""
    devices = controller.devices
    print(f"{_ICON_INFO} RGB DEVICES DETECTED")
    print("=" * 40)
    if not devices:
        print(f"{_ICON_FAIL} No RGB devices detected.")
        print("   Make sure OpenRGB is installed and reboot after installation.")
        return
    for device in devices:
        icon = _KIND_ICONS.get(device.kind, _KIND_ICONS["other"])
        print(f"{icon} Device {device.index}: {device.name} ({device.kind})")
        if device.modes:
            print(f"     Modes: {', '.join(device.modes)}")
        for index, zone in enumerate(device.zones):
            leds = "" if zone.leds is None else f" — {zone.leds} LED(s)"
            argb = " [ARGB]" if zone.resizable else ""
            print(f"     Zone {index}: {zone.name}{leds}{argb}")


def _summarize(results, total_label: str) -> int:
    """Print a per-device summary and return the exit code.

    Args:
        results: List of ApplyResult.
        total_label: Noun for the success line, e.g. "configured" or "resized".

    Returns:
        ``0`` if at least one device succeeded, else ``1``.
    """
    succeeded = 0
    for result in results:
        if result.ok:
            succeeded += 1
            note = ""
            if not result.color_applied:
                note = f"  ({_ICON_WARN} mode ignores color; only the mode changed)"
            print(f"   {_ICON_OK} {result.device.name}{note}")
        else:
            print(f"   {_ICON_FAIL} {result.device.name}: {result.error}")

    print("-" * 40)
    total = len(results)
    if succeeded == total:
        print(f"🎉 All {total} device(s) {total_label}!")
    elif succeeded:
        print(f"{_ICON_WARN}  {succeeded}/{total} device(s) {total_label}.")
    else:
        print(f"{_ICON_FAIL} No devices could be {total_label}.")
    return 0 if succeeded else 1


def _apply_color(
    controller: RGBController, color: str, mode: str, kind: Optional[str]
) -> int:
    """Apply a color and print a per-device summary."""
    print(f"{_ICON_INFO} Applying '{color}' (mode: {mode})")
    print("-" * 40)
    results = controller.apply(color, mode=mode, kind=kind)
    if not results:
        target = f" of kind '{kind}'" if kind else ""
        print(f"{_ICON_FAIL} No devices{target} to control.")
        return 1
    return _summarize(results, "configured")


def _resize(
    controller: RGBController, size: int, zone: int, kind: Optional[str]
) -> int:
    """Resize an ARGB zone on matching devices and print a summary."""
    print(f"{_ICON_INFO} Setting zone {zone} to {size} LED(s)")
    print("-" * 40)
    results = controller.resize(size, zone=zone, kind=kind)
    if not results:
        target = f" of kind '{kind}'" if kind else ""
        print(f"{_ICON_FAIL} No devices{target} to resize.")
        return 1
    return _summarize(results, "resized")


def main(argv: Optional[Sequence[str]] = None) -> int:
    """CLI entry point.

    Args:
        argv: Argument list (defaults to ``sys.argv[1:]``); injectable for tests.

    Returns:
        A process exit code.
    """
    parser = _build_parser()
    args = parser.parse_args(argv)

    try:
        controller = RGBController(
            backend=None if not args.no_sdk else _cli_only_backend()
        )
    except ControllerError as exc:
        print(f"{_ICON_FAIL} {exc}", file=sys.stderr)
        return 1

    try:
        if args.list:
            _print_devices(controller)
            return 0

        if args.restore:
            return _restore(controller)

        if args.leds is not None:
            code = _resize(controller, args.leds, args.zone, args.kind)
            if code == 0 and not args.no_save:
                _save_sizes(controller, args.leds, args.zone, args.kind)
            return code

        if not args.color:
            parser.print_help()
            return 0

        code = _apply_color(controller, args.color, args.mode, args.kind)
        if code == 0 and not args.no_save:
            state = LightingState.load()
            state.record_lighting(args.color, args.mode, args.kind)
            _save(state)
        return code
    except ColorError as exc:
        print(f"{_ICON_FAIL} {exc}", file=sys.stderr)
        return 2
    except ControllerError as exc:
        print(f"{_ICON_FAIL} {exc}", file=sys.stderr)
        return 1
    finally:
        controller.close()


def _save(state: LightingState) -> None:
    """Persist state; a read-only home must not fail the color change."""
    try:
        state.save()
    except OSError as exc:
        print(f"{_ICON_WARN}  Could not save state to {state.path}: {exc}", file=sys.stderr)


def _save_sizes(
    controller: RGBController, size: int, zone: int, kind: Optional[str]
) -> None:
    """Remember the zone size by device/zone name for --restore."""
    state = LightingState.load()
    for device in controller.devices:
        if kind is not None and device.kind != kind:
            continue
        if zone < len(device.zones):
            state.zone_sizes[zone_key(device.name, device.zones[zone].name)] = size
    _save(state)


def _restore(controller: RGBController) -> int:
    """Re-apply the saved state and print a summary."""
    state = LightingState.load()
    if not state.lighting and not state.zone_sizes:
        print(f"{_ICON_INFO} Nothing saved yet; apply a color first.")
        return 0
    print(f"{_ICON_INFO} Restoring saved lighting from {state.path}")
    print("-" * 40)
    results = controller.restore(state)
    if not results:
        print(f"{_ICON_OK} Zone sizes restored.")
        return 0
    return _summarize(results, "restored")


def _cli_only_backend():
    """Build a CLI-only backend for ``--no-sdk`` (kept out of hot import path)."""
    from rgb_controller.backends import create_backend

    return create_backend(prefer_sdk=False)


if __name__ == "__main__":
    sys.exit(main())
