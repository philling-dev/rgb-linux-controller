"""Unit tests for the hardware backends (no server/binary/hardware needed)."""

from __future__ import annotations

import pytest

from rgb_controller.backends import (
    CliBackend,
    classify_device,
    create_backend,
)
from rgb_controller.errors import ServerUnavailableError


class TestClassifyDevice:
    @pytest.mark.parametrize(
        "name,expected",
        [
            ("Corsair Vengeance Pro RGB", "memory"),
            ("Generic DRAM DIMM", "memory"),
            ("B550M AORUS ELITE", "motherboard"),
            ("X570 AORUS", "motherboard"),
            ("Corsair AIO Liquid Cooler", "cooler"),
            ("NVIDIA GPU", "gpu"),
            ("Razer Keyboard", "keyboard"),
            ("Logitech Mouse", "mouse"),
            ("Weird Unknown Widget", "other"),
        ],
    )
    def test_classification(self, name: str, expected: str) -> None:
        assert classify_device(name) == expected


class TestCliParsing:
    def test_parses_numbered_devices_and_ignores_details(self) -> None:
        output = (
            "0: B550M AORUS ELITE\n"
            "  Type: Motherboard\n"
            "  Modes: Static Breathing\n"
            "1: Corsair Vengeance Pro RGB\n"
            "  Type: DRAM\n"
        )
        devices = CliBackend._parse_device_list(output)
        assert [d.index for d in devices] == [0, 1]
        assert devices[0].name == "B550M AORUS ELITE"
        assert devices[0].kind == "motherboard"
        assert devices[1].kind == "memory"

    def test_empty_output_yields_no_devices(self) -> None:
        assert CliBackend._parse_device_list("") == []

    def test_ignores_non_numbered_lines(self) -> None:
        output = "No devices detected\n[warning]: something\n"
        assert CliBackend._parse_device_list(output) == []


class TestCreateBackendFallback:
    def test_raises_when_nothing_available(self, monkeypatch) -> None:
        # Force both the SDK import and the binary lookup to fail.
        import rgb_controller.backends as backends

        def _no_binary(_name: str):
            return None

        monkeypatch.setattr(backends.shutil, "which", _no_binary)
        # Make SdkBackend construction fail as if SDK missing.
        monkeypatch.setattr(
            backends,
            "SdkBackend",
            _raising_sdk,
        )

        with pytest.raises(ServerUnavailableError, match="No RGB backend"):
            create_backend()

    def test_falls_back_to_cli_when_sdk_unavailable(self, monkeypatch) -> None:
        import rgb_controller.backends as backends

        monkeypatch.setattr(backends, "SdkBackend", _raising_sdk)
        monkeypatch.setattr(backends.shutil, "which", lambda _n: "/usr/bin/openrgb")

        backend = create_backend()
        assert isinstance(backend, CliBackend)


def _raising_sdk(*_args, **_kwargs):
    raise ServerUnavailableError("SDK unavailable (test)")
