"""Unit tests for color parsing."""

from __future__ import annotations

import pytest

from rgb_controller.colors import NAMED_COLORS, Color, parse_color
from rgb_controller.errors import ColorError


class TestColorHex:
    def test_as_hex_pads_and_uppercases(self) -> None:
        assert Color(255, 101, 0).as_hex() == "FF6500"
        assert Color(0, 0, 0).as_hex() == "000000"
        assert Color(1, 2, 3).as_hex() == "010203"


class TestParseNamed:
    def test_known_names_resolve(self) -> None:
        assert parse_color("red") == Color(255, 0, 0)
        assert parse_color("off") == Color(0, 0, 0)

    def test_is_case_insensitive_and_trims(self) -> None:
        assert parse_color("  BLUE ") == NAMED_COLORS["blue"]

    def test_every_named_color_roundtrips(self) -> None:
        # Each named color must parse back to itself via its own name.
        for name, color in NAMED_COLORS.items():
            assert parse_color(name) == color


class TestParseHex:
    def test_hash_prefixed(self) -> None:
        assert parse_color("#FF6600") == Color(255, 102, 0)

    def test_bare_six_digits(self) -> None:
        assert parse_color("00ff00") == Color(0, 255, 0)

    def test_mixed_case(self) -> None:
        assert parse_color("#aAbBcC") == Color(170, 187, 204)


class TestParseErrors:
    def test_empty_string(self) -> None:
        with pytest.raises(ColorError, match="empty"):
            parse_color("")

    def test_whitespace_only(self) -> None:
        with pytest.raises(ColorError, match="empty"):
            parse_color("   ")

    def test_non_string(self) -> None:
        with pytest.raises(ColorError, match="must be a string"):
            parse_color(123)  # type: ignore[arg-type]

    def test_unknown_name(self) -> None:
        with pytest.raises(ColorError, match="Unknown color"):
            parse_color("chartreuse")

    def test_wrong_hex_length(self) -> None:
        with pytest.raises(ColorError, match="exactly 6"):
            parse_color("#FFF")

    def test_invalid_hex_digits(self) -> None:
        with pytest.raises(ColorError, match="Invalid hex"):
            parse_color("#GGGGGG")
