"""Color parsing utilities.

This module is intentionally free of any hardware or SDK dependency so it can be
unit-tested in isolation and reused by both the SDK and CLI backends.
"""

from __future__ import annotations

from typing import Dict, NamedTuple

from rgb_controller.errors import ColorError

# Bounds for a single 8-bit color channel.
_CHANNEL_MIN = 0
_CHANNEL_MAX = 255

# Number of hex characters in an "RRGGBB" string.
_HEX_LENGTH = 6


class Color(NamedTuple):
    """An 8-bit RGB color.

    Attributes:
        red: Red channel, 0-255.
        green: Green channel, 0-255.
        blue: Blue channel, 0-255.
    """

    red: int
    green: int
    blue: int

    def as_hex(self) -> str:
        """Return the color as an uppercase ``RRGGBB`` string (no ``#``)."""
        return f"{self.red:02X}{self.green:02X}{self.blue:02X}"


# Human-friendly color names. Kept as (r, g, b) tuples so `Color` stays the only
# place that knows how to format hex, avoiding drift between the two.
NAMED_COLORS: Dict[str, Color] = {
    "red": Color(255, 0, 0),
    "green": Color(0, 255, 0),
    "blue": Color(0, 0, 255),
    "white": Color(255, 255, 255),
    "purple": Color(128, 0, 128),
    "yellow": Color(255, 255, 0),
    "cyan": Color(0, 255, 255),
    "orange": Color(255, 101, 0),
    "pink": Color(255, 105, 180),
    "off": Color(0, 0, 0),
}


def _parse_hex(value: str) -> Color:
    """Parse a ``#RRGGBB`` or ``RRGGBB`` string into a :class:`Color`.

    Args:
        value: Hex color, with or without a leading ``#``.

    Returns:
        The parsed :class:`Color`.

    Raises:
        ColorError: If the string is not exactly six valid hex digits.
    """
    digits = value.lstrip("#")
    if len(digits) != _HEX_LENGTH:
        raise ColorError(
            f"Hex color must have exactly {_HEX_LENGTH} digits, got '{value}'"
        )
    try:
        red = int(digits[0:2], 16)
        green = int(digits[2:4], 16)
        blue = int(digits[4:6], 16)
    except ValueError as exc:
        raise ColorError(f"Invalid hex color '{value}': {exc}") from exc
    return Color(red, green, blue)


def parse_color(value: str) -> Color:
    """Convert a user-supplied color string into a :class:`Color`.

    Accepts either a named color (see :data:`NAMED_COLORS`) or a hex code in
    ``#RRGGBB`` / ``RRGGBB`` form. Matching is case-insensitive and surrounding
    whitespace is ignored.

    Args:
        value: The color string, e.g. ``"red"``, ``"#FF6600"`` or ``"ff6600"``.

    Returns:
        The parsed :class:`Color`.

    Raises:
        ColorError: If ``value`` is empty, not a string, or not a recognizable
            named/hex color.
    """
    if not isinstance(value, str):
        raise ColorError(f"Color must be a string, got {type(value).__name__}")

    normalized = value.strip().lower()
    if not normalized:
        raise ColorError("Color cannot be empty")

    if normalized in NAMED_COLORS:
        return NAMED_COLORS[normalized]

    # Anything that looks like hex (starts with '#' or is 6 hex-ish chars).
    if normalized.startswith("#") or len(normalized) == _HEX_LENGTH:
        return _parse_hex(normalized)

    raise ColorError(
        f"Unknown color '{value}'. Use a named color "
        f"({', '.join(sorted(NAMED_COLORS))}) or a hex code like #FF6600."
    )
