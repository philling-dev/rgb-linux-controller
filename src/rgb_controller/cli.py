"""Command-line interface for the RGB Linux Controller.

Usage examples::

    rgb-controller blue
    rgb-controller red --mode Breathing
    rgb-controller "#FF6600" --kind memory
    rgb-controller --list
"""

from __future__ import annotations

import argparse
import sys
from typing import List, Optional, Sequence

from rgb_controller import __version__
from rgb_controller.colors import NAMED_COLORS
from rgb_controller.controller import DEFAULT_MODE, RGBController
from rgb_controller.errors import ColorError, ControllerError

# Emoji markers kept as constants so output stays consistent across commands.
_ICON_OK = "✅"
_ICON_FAIL = "❌"
_ICON_INFO = "🌈"

# Category label used for device grouping in `--list` output.
_KIND_ICONS = {
    "memory": "💾",
    "motherboard": "🔧",
    "cooler": "❄️",
    "gpu": "🎮",
    "keyboard": "⌨️",
    "mouse": "🖱️",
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
            "Modes:  Static, Breathing, 'Rainbow Wave', 'Color Pulse', "
            "'Color Shift'\n\n"
            "Examples:\n"
            "  rgb-controller blue\n"
            "  rgb-controller red --mode Breathing\n"
            "  rgb-controller '#FF6600' --kind memory\n"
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
        choices=sorted(_KIND_ICONS),
        help="Only target devices of this category",
    )
    parser.add_argument(
        "--list",
        action="store_true",
        help="List detected devices and exit",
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


def _apply_color(
    controller: RGBController, color: str, mode: str, kind: Optional[str]
) -> int:
    """Apply a color and print a per-device summary.

    Returns:
        Process exit code: ``0`` if at least one device succeeded, else ``1``.
    """
    print(f"{_ICON_INFO} Applying '{color}' (mode: {mode})")
    print("-" * 40)
    results = controller.apply(color, mode=mode, kind=kind)

    if not results:
        target = f" of kind '{kind}'" if kind else ""
        print(f"{_ICON_FAIL} No devices{target} to control.")
        return 1

    succeeded = 0
    for result in results:
        if result.ok:
            succeeded += 1
            print(f"   {_ICON_OK} {result.device.name}")
        else:
            print(f"   {_ICON_FAIL} {result.device.name}: {result.error}")

    print("-" * 40)
    total = len(results)
    if succeeded == total:
        print(f"🎉 All {total} device(s) configured!")
    elif succeeded:
        print(f"⚠️  {succeeded}/{total} device(s) configured.")
    else:
        print(f"{_ICON_FAIL} No devices could be configured.")
    return 0 if succeeded else 1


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

    if args.list:
        _print_devices(controller)
        return 0

    if not args.color:
        parser.print_help()
        return 0

    try:
        return _apply_color(controller, args.color, args.mode, args.kind)
    except ColorError as exc:
        print(f"{_ICON_FAIL} {exc}", file=sys.stderr)
        return 2
    except ControllerError as exc:
        print(f"{_ICON_FAIL} {exc}", file=sys.stderr)
        return 1


def _cli_only_backend():
    """Build a CLI-only backend for ``--no-sdk`` (kept out of hot import path)."""
    from rgb_controller.backends import create_backend

    return create_backend(prefer_sdk=False)


if __name__ == "__main__":
    sys.exit(main())
