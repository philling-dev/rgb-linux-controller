"""Unit tests for the CLI, driving main() with a fake backend."""

from __future__ import annotations

import pytest

import rgb_controller.cli as cli
from rgb_controller.controller import RGBController

from .conftest import FakeBackend


@pytest.fixture(autouse=True)
def patch_backend(monkeypatch, fake_backend: FakeBackend):
    """Make every RGBController built by the CLI use the fake backend."""
    original_init = RGBController.__init__

    def _init(self, backend=None):
        original_init(self, backend=fake_backend)

    monkeypatch.setattr(RGBController, "__init__", _init)
    return fake_backend


class TestListCommand:
    def test_list_exits_zero_and_prints_devices(self, capsys) -> None:
        assert cli.main(["--list"]) == 0
        out = capsys.readouterr().out
        assert "B550M AORUS ELITE" in out
        assert "💾" in out


class TestApplyCommand:
    def test_apply_named_color_succeeds(self, capsys, patch_backend) -> None:
        assert cli.main(["blue"]) == 0
        assert all(hex_ == "0000FF" for _, hex_, _ in patch_backend.calls)
        assert "All 3 device(s) configured" in capsys.readouterr().out

    def test_apply_with_mode_and_kind(self, patch_backend) -> None:
        assert cli.main(["red", "--mode", "Breathing", "--kind", "memory"]) == 0
        assert {i for i, _, _ in patch_backend.calls} == {0, 1}
        assert all(m == "Breathing" for _, _, m in patch_backend.calls)

    def test_invalid_color_returns_exit_2(self, capsys) -> None:
        assert cli.main(["bogus"]) == 2
        assert "Unknown color" in capsys.readouterr().err

    def test_no_matching_kind_returns_exit_1(self) -> None:
        assert cli.main(["red", "--kind", "gpu"]) == 1

    def test_colorless_mode_warns_but_succeeds(self, capsys, patch_backend) -> None:
        assert cli.main(["red", "--mode", "Rainbow"]) == 0
        out = capsys.readouterr().out
        assert "mode ignores color" in out


class TestResizeCommand:
    def test_leds_resizes_and_exits_zero(self, capsys, patch_backend) -> None:
        assert cli.main(["--leds", "12"]) == 0
        assert patch_backend.resizes == [(0, 0, 12), (1, 0, 12), (2, 0, 12)]
        assert "resized" in capsys.readouterr().out

    def test_leds_with_zone_and_kind(self, patch_backend) -> None:
        assert cli.main(["--leds", "8", "--zone", "1", "--kind", "motherboard"]) == 0
        assert patch_backend.resizes == [(2, 1, 8)]


class TestBackendClosed:
    def test_backend_closed_after_run(self, patch_backend) -> None:
        cli.main(["blue"])
        assert patch_backend.closed is True

    def test_backend_closed_even_on_error(self, patch_backend) -> None:
        cli.main(["bogus"])  # invalid color -> exit 2
        assert patch_backend.closed is True


class TestNoArgs:
    def test_prints_help_and_exits_zero(self, capsys) -> None:
        assert cli.main([]) == 0
        assert "usage" in capsys.readouterr().out.lower()
