"""Unit tests for the hardware backends (no server/binary/hardware needed)."""

from __future__ import annotations

import subprocess

import pytest

import rgb_controller.backends as backends
from rgb_controller.backends import (
    CliBackend,
    Device,
    SdkBackend,
    classify_by_name,
    create_backend,
    mode_ignores_color,
)
from rgb_controller.colors import Color
from rgb_controller.errors import DeviceError, ServerUnavailableError


class TestClassifyByName:
    @pytest.mark.parametrize(
        "name,expected",
        [
            ("Corsair Vengeance Pro RGB", "memory"),
            ("G.Skill Trident Z RGB", "memory"),
            ("Kingston FURY Beast", "memory"),
            ("Generic DRAM DIMM", "memory"),
            ("B550M AORUS ELITE", "motherboard"),
            ("MSI MysticLight", "motherboard"),
            ("ASUS Aura Core", "motherboard"),
            ("ASRock Polychrome", "motherboard"),
            ("Corsair Hydro Series H100i", "cooler"),
            ("NZXT Kraken X63", "cooler"),
            ("ASUS ROG STRIX RTX 3080", "gpu"),
            ("Radeon RX 6800", "gpu"),
            ("Razer BlackWidow Keyboard", "keyboard"),
            ("Logitech G502 Mouse", "mouse"),
            ("Generic LED Strip", "ledstrip"),
            ("Weird Unknown Widget", "other"),
        ],
    )
    def test_classification(self, name: str, expected: str) -> None:
        assert classify_by_name(name) == expected

    def test_gpu_checked_before_motherboard(self) -> None:
        # Gigabyte GPUs carry "AORUS"; must not be mislabeled as motherboard.
        assert classify_by_name("AORUS GeForce RTX 4090") == "gpu"


class TestModeIgnoresColor:
    @pytest.mark.parametrize(
        "mode,ignores",
        [
            ("Static", False),
            ("Direct", False),
            ("Breathing", False),
            ("Rainbow", True),
            ("Rainbow Wave", True),
            ("Spectrum Cycle", True),
            ("Random", True),
            ("Off", True),
        ],
    )
    def test_mode_color_awareness(self, mode: str, ignores: bool) -> None:
        assert mode_ignores_color(mode) is ignores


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

    def test_indented_numeric_detail_not_parsed_as_device(self) -> None:
        # "  0 LEDs: 12" is a detail line, not device index 0.
        output = "0: Real Device\n  0 LEDs: 12\n"
        devices = CliBackend._parse_device_list(output)
        assert [d.index for d in devices] == [0]
        assert devices[0].name == "Real Device"

    def test_index_ten_or_more(self) -> None:
        output = "10: Device Ten\n11: Device Eleven\n"
        devices = CliBackend._parse_device_list(output)
        assert [d.index for d in devices] == [10, 11]

    def test_empty_name_ignored(self) -> None:
        assert CliBackend._parse_device_list("3: \n") == []


class TestCliBackendSubprocess:
    def _backend(self, monkeypatch) -> CliBackend:
        monkeypatch.setattr(backends.shutil, "which", lambda _n: "/usr/bin/openrgb")
        return CliBackend()

    def test_timeout_becomes_server_unavailable(self, monkeypatch) -> None:
        backend = self._backend(monkeypatch)

        def _timeout(*_a, **_k):
            raise subprocess.TimeoutExpired(cmd="openrgb", timeout=15)

        monkeypatch.setattr(backends.subprocess, "run", _timeout)
        with pytest.raises(ServerUnavailableError, match="timed out"):
            backend.list_devices()

    def test_nonzero_returncode_on_set_color_raises_device_error(
        self, monkeypatch
    ) -> None:
        backend = self._backend(monkeypatch)
        monkeypatch.setattr(
            backends.subprocess,
            "run",
            lambda *a, **k: subprocess.CompletedProcess(a, 1, "", "boom"),
        )
        with pytest.raises(DeviceError, match="boom"):
            backend.set_color(Device(0, "X", "memory"), Color(255, 0, 0), "Static")

    def test_set_color_builds_expected_args(self, monkeypatch) -> None:
        backend = self._backend(monkeypatch)
        captured = {}

        def _run(cmd, **_k):
            captured["cmd"] = cmd
            return subprocess.CompletedProcess(cmd, 0, "", "")

        monkeypatch.setattr(backends.subprocess, "run", _run)
        backend.set_color(Device(2, "Mobo", "motherboard"), Color(0, 255, 0), "Static")
        assert "--device" in captured["cmd"] and "2" in captured["cmd"]
        assert "00FF00" in captured["cmd"]


# --- SDK backend, driven by a fake OpenRGBClient injected via monkeypatch ---


class _FakeMode:
    def __init__(self, name: str) -> None:
        self.name = name


class _FakeType:
    def __init__(self, name: str) -> None:
        self.name = name


class _FakeZone:
    def __init__(self) -> None:
        self.resized_to = None

    def resize(self, size: int) -> None:
        self.resized_to = size


class _FakeSdkDevice:
    def __init__(self, name, type_name, modes) -> None:
        self.name = name
        self.type = _FakeType(type_name)
        self.modes = [_FakeMode(m) for m in modes]
        self.zones = [_FakeZone()]
        self.active_mode = None
        self.color = None

    def set_mode(self, name: str) -> None:
        self.active_mode = name

    def set_color(self, color) -> None:
        self.color = color


class _FakeClient:
    def __init__(self, devices) -> None:
        self.devices = devices
        self.disconnected = False

    def disconnect(self) -> None:
        self.disconnected = True


def _make_sdk_backend(monkeypatch, sdk_devices) -> SdkBackend:
    """Build an SdkBackend whose _client is a fake, bypassing the real import."""
    backend = SdkBackend.__new__(SdkBackend)
    backend._client = _FakeClient(sdk_devices)
    # Provide a fake openrgb.utils.RGBColor so set_color's lazy import works.
    import sys
    import types

    utils = types.ModuleType("openrgb.utils")
    utils.RGBColor = lambda r, g, b: (r, g, b)
    openrgb = types.ModuleType("openrgb")
    openrgb.utils = utils
    monkeypatch.setitem(sys.modules, "openrgb", openrgb)
    monkeypatch.setitem(sys.modules, "openrgb.utils", utils)
    return backend


class TestSdkBackend:
    def test_kind_comes_from_sdk_type(self, monkeypatch) -> None:
        dev = _FakeSdkDevice("Some Weird Name", "DRAM", ["Static"])
        backend = _make_sdk_backend(monkeypatch, [dev])
        devices = backend.list_devices()
        # Name would classify as "other"; SDK type says DRAM -> memory.
        assert devices[0].kind == "memory"

    def test_set_color_applies_mode_and_color(self, monkeypatch) -> None:
        sdk_dev = _FakeSdkDevice("RAM", "DRAM", ["Static", "Rainbow"])
        backend = _make_sdk_backend(monkeypatch, [sdk_dev])
        backend.set_color(Device(0, "RAM", "memory"), Color(255, 0, 0), "Static")
        assert sdk_dev.active_mode == "Static"
        assert sdk_dev.color == (255, 0, 0)

    def test_unknown_mode_raises_device_error_with_available(self, monkeypatch) -> None:
        sdk_dev = _FakeSdkDevice("RAM", "DRAM", ["Static", "Direct"])
        backend = _make_sdk_backend(monkeypatch, [sdk_dev])
        with pytest.raises(DeviceError, match="Available: Static, Direct"):
            backend.set_color(
                Device(0, "RAM", "memory"), Color(255, 0, 0), "Rainbow Wave"
            )

    def test_colorless_mode_skips_set_color(self, monkeypatch) -> None:
        sdk_dev = _FakeSdkDevice("RAM", "DRAM", ["Rainbow"])
        backend = _make_sdk_backend(monkeypatch, [sdk_dev])
        backend.set_color(Device(0, "RAM", "memory"), Color(255, 0, 0), "Rainbow")
        assert sdk_dev.active_mode == "Rainbow"
        assert sdk_dev.color is None  # color intentionally not written

    def test_missing_index_raises_device_error(self, monkeypatch) -> None:
        backend = _make_sdk_backend(monkeypatch, [])
        with pytest.raises(DeviceError, match="no longer exists"):
            backend.set_color(Device(5, "Gone", "memory"), Color(1, 2, 3), "Static")

    def test_resize_zone(self, monkeypatch) -> None:
        sdk_dev = _FakeSdkDevice("Mobo", "MOTHERBOARD", ["Direct"])
        backend = _make_sdk_backend(monkeypatch, [sdk_dev])
        backend.resize_zone(Device(0, "Mobo", "motherboard"), 0, 24)
        assert sdk_dev.zones[0].resized_to == 24

    def test_close_disconnects_and_is_idempotent(self, monkeypatch) -> None:
        backend = _make_sdk_backend(monkeypatch, [])
        client = backend._client
        backend.close()
        assert client.disconnected is True
        backend.close()  # no error second time


class TestCreateBackendFallback:
    def test_raises_when_nothing_available(self, monkeypatch) -> None:
        monkeypatch.setattr(backends.shutil, "which", lambda _n: None)
        monkeypatch.setattr(backends, "SdkBackend", _raising_sdk)
        with pytest.raises(ServerUnavailableError, match="No RGB backend"):
            create_backend()

    def test_falls_back_to_cli_when_sdk_unavailable(self, monkeypatch) -> None:
        monkeypatch.setattr(backends, "SdkBackend", _raising_sdk)
        monkeypatch.setattr(backends.shutil, "which", lambda _n: "/usr/bin/openrgb")
        assert isinstance(create_backend(), CliBackend)


def _raising_sdk(*_args, **_kwargs):
    raise ServerUnavailableError("SDK unavailable (test)")
