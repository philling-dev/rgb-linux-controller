"""Unit tests for vendor-independent effect resolution."""

from __future__ import annotations

import pytest

from rgb_controller.effects import effect_of, needs_black_fallback, resolve_mode

CORSAIR = ["Direct", "Custom", "Color Shift", "Color Pulse", "Rainbow Wave", "Rainbow"]
GIGABYTE = ["Direct", "Static", "Breathing", "Flashing", "Color Cycle", "Random"]


@pytest.mark.parametrize(
    "requested, available, expected",
    [
        ("static", CORSAIR, "Direct"),
        ("Static", CORSAIR, "Direct"),  # no hardware Static on Corsair memory
        ("static", GIGABYTE, "Direct"),
        ("Static", GIGABYTE, "Direct"),  # generic effect: Direct lights ARGB
        ("Color Pulse", GIGABYTE, "Breathing"),  # vendor name, other vendor
        ("breathing", CORSAIR, "Color Pulse"),
        ("breathing", GIGABYTE, "Breathing"),
        ("rainbow", CORSAIR, "Rainbow Wave"),
        ("rainbow", GIGABYTE, "Color Cycle"),
        ("flashing", GIGABYTE, "Flashing"),
        ("Marquee", ["Direct", "Marquee"], "Marquee"),  # vendor mode passthrough
    ],
)
def test_resolve_mode(requested, available, expected) -> None:
    assert resolve_mode(requested, available) == expected


def test_unknown_mode_returns_none() -> None:
    assert resolve_mode("Fireworks", GIGABYTE) is None


def test_missing_effect_returns_none() -> None:
    assert resolve_mode("flashing", CORSAIR) is None


def test_effect_of_maps_vendor_names() -> None:
    assert effect_of("Color Pulse") == "breathing"
    assert effect_of("RAINBOW") == "rainbow"
    assert effect_of("Visor") == "comet"
    assert effect_of("Sequential") is None


def test_off_falls_back_to_black_without_off_mode() -> None:
    assert needs_black_fallback("off", GIGABYTE) is True
    assert needs_black_fallback("off", GIGABYTE + ["Off"]) is False
    assert needs_black_fallback("static", GIGABYTE) is False
