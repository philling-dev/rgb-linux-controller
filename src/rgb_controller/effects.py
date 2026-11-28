"""Vendor-independent lighting effects.

Every manufacturer names its modes differently: the same "breathing" effect is
``Breathing`` on a Gigabyte motherboard and ``Color Pulse`` on Corsair memory,
and Corsair memory has no ``Static`` mode at all (only ``Direct``). This module
maps a small set of generic effects to the concrete mode each device exposes,
so one command can drive every device in the system.

Pure logic with no hardware dependency, so it is fully unit-testable.
"""

from __future__ import annotations

from typing import Dict, Optional, Sequence, Tuple

EFFECT_STATIC = "static"
EFFECT_BREATHING = "breathing"
EFFECT_FLASHING = "flashing"
EFFECT_RAINBOW = "rainbow"
EFFECT_SPECTRUM = "spectrum"
EFFECT_WAVE = "wave"
EFFECT_COMET = "comet"
EFFECT_GRADIENT = "gradient"
EFFECT_MARQUEE = "marquee"
EFFECT_SCANNER = "scanner"
EFFECT_RAIN = "rain"
EFFECT_TWINKLE = "twinkle"
EFFECT_STROBE = "strobe"
EFFECT_HEARTBEAT = "heartbeat"
EFFECT_RAINBOW_BREATHING = "rainbow_breathing"
EFFECT_FIRE = "fire"
EFFECT_CANDLE = "candle"
EFFECT_AURORA = "aurora"
EFFECT_OCEAN = "ocean"
EFFECT_TEMPERATURE = "temperature"
EFFECT_OFF = "off"

# Candidate device mode names per effect, in order of preference.
# "Direct" comes first for static colors: it is per-LED, supported by almost
# every controller, and lights ARGB headers that hardware "Static" may skip.
EFFECT_MODES: Dict[str, Tuple[str, ...]] = {
    EFFECT_STATIC: ("Direct", "Static", "Custom"),
    EFFECT_BREATHING: ("Breathing", "Color Pulse", "Pulse", "Breathe"),
    EFFECT_FLASHING: ("Flashing", "Flash", "Blink", "Strobe", "Double Flash"),
    EFFECT_RAINBOW: (
        "Rainbow Wave",
        "Rainbow",
        "Spectrum Cycle",
        "Color Cycle",
        "Spectrum",
    ),
    EFFECT_SPECTRUM: ("Spectrum Cycle", "Color Cycle", "Spectrum", "Rainbow"),
    EFFECT_WAVE: ("Color Wave", "Wave", "Marquee", "Color Shift"),
    EFFECT_COMET: ("Comet", "Visor", "Marquee", "Color Wave"),
    EFFECT_MARQUEE: ("Marquee", "Theater Chase", "Chase"),
    EFFECT_SCANNER: ("Scanner", "Bounce", "Visor"),
    EFFECT_RAIN: ("Rain",),
    EFFECT_STROBE: ("Strobe",),
    # No hardware equivalent: rendered per LED in software.
    EFFECT_GRADIENT: (),
    EFFECT_TWINKLE: (),
    EFFECT_HEARTBEAT: (),
    EFFECT_RAINBOW_BREATHING: (),
    EFFECT_FIRE: (),
    EFFECT_CANDLE: (),
    EFFECT_AURORA: (),
    EFFECT_OCEAN: (),
    EFFECT_TEMPERATURE: (),
    EFFECT_OFF: ("Off",),
}

# Effects that generate their own colors (the user's color is ignored).
COLORLESS_EFFECTS = (
    EFFECT_RAINBOW,
    EFFECT_SPECTRUM,
    EFFECT_RAINBOW_BREATHING,
    EFFECT_FIRE,
    EFFECT_CANDLE,
    EFFECT_AURORA,
    EFFECT_OCEAN,
    EFFECT_TEMPERATURE,
    EFFECT_OFF,
)

ALL_EFFECTS: Tuple[str, ...] = tuple(EFFECT_MODES)


def effect_of(mode: str) -> Optional[str]:
    """Return the generic effect a mode or effect name belongs to.

    Args:
        mode: A generic effect (``"breathing"``) or a device mode name
            (``"Color Pulse"``), case-insensitive.

    Returns:
        The effect key, or ``None`` if the name is not recognised.
    """
    lowered = mode.strip().lower()
    if lowered in EFFECT_MODES:
        return lowered
    for effect, candidates in EFFECT_MODES.items():
        if lowered in (c.lower() for c in candidates):
            return effect
    return None


def resolve_mode(requested: str, available: Sequence[str]) -> Optional[str]:
    """Pick the device mode that best implements ``requested``.

    Resolution order:

    1. A generic effect name (``"static"``, ``"breathing"``...; any case) maps
       to the first available mode in that effect's preference list, so
       ``"static"`` becomes ``"Direct"`` everywhere it exists and
       ``"breathing"`` becomes ``"Color Pulse"`` on Corsair memory.
    2. Otherwise, a device mode with exactly that name (case-insensitive) —
       so explicit vendor modes like ``"Marquee"`` keep working.
    3. Otherwise, the first available mode of the effect family the name
       belongs to (``"Color Pulse"`` requested on a Gigabyte board becomes
       ``"Breathing"``).

    Args:
        requested: Generic effect or device mode name.
        available: Mode names the device supports.

    Returns:
        The device's mode name, or ``None`` if nothing matches. ``"off"`` with
        no ``Off`` mode also returns ``None``; callers fall back to a black
        static color (see :func:`needs_black_fallback`).
    """
    lowered = requested.strip().lower()
    by_lower = {name.lower(): name for name in available}

    if lowered not in EFFECT_MODES and lowered in by_lower:
        return by_lower[lowered]

    effect = effect_of(requested)
    if effect is None:
        return None
    for candidate in EFFECT_MODES[effect]:
        match = by_lower.get(candidate.lower())
        if match is not None:
            return match
    return None


def needs_black_fallback(requested: str, available: Sequence[str]) -> bool:
    """True when "off" was requested but the device has no ``Off`` mode."""
    return effect_of(requested) == EFFECT_OFF and resolve_mode(requested, available) is None
