"""Unit tests for the high-level RGBController orchestration."""

from __future__ import annotations

import pytest

from rgb_controller.backends import Device
from rgb_controller.controller import RGBController
from rgb_controller.errors import ColorError, DeviceError

from .conftest import FakeBackend


class TestApplyHappyPath:
    def test_applies_to_all_devices(self, fake_backend: FakeBackend) -> None:
        controller = RGBController(backend=fake_backend)
        results = controller.apply("red")
        assert all(r.ok for r in results)
        assert len(results) == 3
        assert fake_backend.calls == [
            (0, "FF0000", "Static"),
            (1, "FF0000", "Static"),
            (2, "FF0000", "Static"),
        ]

    def test_mode_is_passed_through(self, fake_backend: FakeBackend) -> None:
        controller = RGBController(backend=fake_backend)
        controller.apply("#00FF00", mode="Breathing")
        assert all(mode == "Breathing" for _, _, mode in fake_backend.calls)


class TestKindFilter:
    def test_only_targets_matching_kind(self, fake_backend: FakeBackend) -> None:
        controller = RGBController(backend=fake_backend)
        results = controller.apply("blue", kind="memory")
        assert {r.device.index for r in results} == {0, 1}
        assert all(index in (0, 1) for index, _, _ in fake_backend.calls)

    def test_no_matching_kind_returns_empty(self, fake_backend: FakeBackend) -> None:
        controller = RGBController(backend=fake_backend)
        assert controller.apply("blue", kind="gpu") == []


class TestErrorHandling:
    def test_invalid_color_raises_before_touching_hardware(
        self, fake_backend: FakeBackend
    ) -> None:
        controller = RGBController(backend=fake_backend)
        with pytest.raises(ColorError):
            controller.apply("not-a-color")
        assert fake_backend.calls == []  # nothing applied

    def test_no_devices_raises_device_error(self) -> None:
        controller = RGBController(backend=FakeBackend(devices=[]))
        with pytest.raises(DeviceError, match="No RGB devices"):
            controller.apply("red")

    def test_partial_failure_reports_per_device(self) -> None:
        devices = [Device(0, "A", "memory"), Device(1, "B", "memory")]
        backend = FakeBackend(devices, fail_indexes=(1,))
        controller = RGBController(backend=backend)
        results = controller.apply("red")
        assert results[0].ok is True
        assert results[1].ok is False
        assert "simulated failure" in results[1].error


class TestDeviceCaching:
    def test_devices_detected_once_then_cached(self, fake_backend: FakeBackend) -> None:
        controller = RGBController(backend=fake_backend)
        first = controller.devices
        second = controller.devices
        assert first is second  # cached, not re-fetched

    def test_refresh_refetches(self, fake_backend: FakeBackend) -> None:
        controller = RGBController(backend=fake_backend)
        _ = controller.devices
        refreshed = controller.refresh()
        assert len(refreshed) == 3
