"""Unit tests for the high-level RGBController orchestration."""

from __future__ import annotations

import pytest

from rgb_controller.backends import Device
from rgb_controller.controller import RGBController
from rgb_controller.errors import ColorError, DeviceError, ServerUnavailableError

from .conftest import FakeBackend


class TestApplyHappyPath:
    def test_applies_to_all_devices(self, fake_backend: FakeBackend) -> None:
        controller = RGBController(backend=fake_backend)
        results = controller.apply("red")
        assert all(r.ok for r in results)
        assert len(results) == 3
        assert fake_backend.calls == [
            (0, "FF0000", "static"),
            (1, "FF0000", "static"),
            (2, "FF0000", "static"),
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

    def test_no_devices_raises_even_with_kind(self) -> None:
        # C1 regression: emptiness must be checked on the full list, before the
        # kind filter, so a real "no devices" case still raises.
        controller = RGBController(backend=FakeBackend(devices=[]))
        with pytest.raises(DeviceError, match="No RGB devices"):
            controller.apply("red", kind="memory")


class TestColorApplied:
    def test_color_applied_true_for_static(self, fake_backend: FakeBackend) -> None:
        controller = RGBController(backend=fake_backend)
        results = controller.apply("red", mode="Static")
        assert all(r.color_applied for r in results)

    def test_color_applied_false_for_rainbow(self, fake_backend: FakeBackend) -> None:
        controller = RGBController(backend=fake_backend)
        results = controller.apply("red", mode="Rainbow")
        assert all(r.color_applied is False for r in results)


class TestServerDropAborts:
    def test_server_drop_aborts_batch(self) -> None:
        devices = [Device(0, "A", "memory"), Device(1, "B", "memory")]
        backend = FakeBackend(devices, server_drop_indexes=(0,))
        controller = RGBController(backend=backend)
        with pytest.raises(ServerUnavailableError):
            controller.apply("red")
        # Aborted before touching device 1.
        assert backend.calls == []


class TestResize:
    def test_resize_all_devices(self, fake_backend: FakeBackend) -> None:
        controller = RGBController(backend=fake_backend)
        results = controller.resize(12)
        assert all(r.ok for r in results)
        assert fake_backend.resizes == [(0, 0, 12), (1, 0, 12), (2, 0, 12)]

    def test_resize_with_kind_and_zone(self, fake_backend: FakeBackend) -> None:
        controller = RGBController(backend=fake_backend)
        controller.resize(8, zone=1, kind="motherboard")
        assert fake_backend.resizes == [(2, 1, 8)]

    def test_resize_no_devices_raises(self) -> None:
        controller = RGBController(backend=FakeBackend(devices=[]))
        with pytest.raises(DeviceError, match="No RGB devices"):
            controller.resize(12)


class TestClose:
    def test_close_delegates_to_backend(self, fake_backend: FakeBackend) -> None:
        controller = RGBController(backend=fake_backend)
        controller.close()
        assert fake_backend.closed is True

    def test_context_manager_closes(self, fake_backend: FakeBackend) -> None:
        with RGBController(backend=fake_backend) as controller:
            controller.apply("red")
        assert fake_backend.closed is True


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


class TestArgbAutoFill:
    def _devices(self):
        from rgb_controller.backends import Zone

        return [
            Device(0, "RAM", "memory", ("Direct",), (Zone("DRAM", 10, False),)),
            Device(
                1,
                "Mobo",
                "motherboard",
                ("Direct", "Static"),
                (Zone("D_LED1", 0, True), Zone("LED_C1", 1, False)),
            ),
        ]

    def test_empty_argb_zone_is_sized_before_apply(self) -> None:
        backend = FakeBackend(self._devices())
        RGBController(backend=backend).apply("red")
        assert backend.resizes == [(1, 0, 60)]

    def test_restore_applies_sizes_then_lighting(self, tmp_path) -> None:
        from rgb_controller.state import LightingState

        state = LightingState(tmp_path / "s.json")
        state.zone_sizes["Mobo/D_LED1"] = 24
        state.record_lighting("blue", "static", None)
        state.record_lighting("red", "breathing", "memory")
        backend = FakeBackend(self._devices())
        results = RGBController(backend=backend).restore(state)
        assert backend.resizes[0] == (1, 0, 24)
        assert all(r.ok for r in results)
        # "all" first, then the memory override.
        assert backend.calls == [
            (0, "0000FF", "static"),
            (1, "0000FF", "static"),
            (0, "FF0000", "breathing"),
        ]


def test_identify_gives_each_zone_its_own_color() -> None:
    from rgb_controller.backends import Device, Zone
    from rgb_controller.lighting import LightingManager
    from rgb_controller.state import LightingState
    from rgb_controller.controller import RGBController
    from .conftest import FakeBackend

    devices = [
        Device(0, "RAM", "memory", ("Direct",), (Zone("DRAM", 2, False),)),
        Device(1, "Mobo", "motherboard", ("Direct",), (Zone("D_LED1", 3, True), Zone("CPU", 1, False))),
    ]
    backend = FakeBackend(devices)
    manager = LightingManager(RGBController(backend=backend), LightingState())
    legend = manager.identify()
    assert [entry["zone"] for entry in legend] == ["DRAM", "D_LED1", "CPU"]
    assert len({entry["color"] for entry in legend}) == 3
    assert backend.leds[1] == (1, ["00FF00"] * 3 + ["0000FF"])
