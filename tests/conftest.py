"""Shared test fixtures and fakes.

A ``FakeBackend`` lets the orchestration and CLI code be tested without any
OpenRGB server, binary, or physical hardware.
"""

from __future__ import annotations

from typing import List, Tuple

import pytest

from rgb_controller.backends import Device
from rgb_controller.colors import Color
from rgb_controller.errors import DeviceError, ServerUnavailableError


class FakeBackend:
    """In-memory backend recording every call.

    Attributes:
        calls: Ordered ``(device_index, hex_color, mode)`` tuples applied.
        resizes: Ordered ``(device_index, zone, size)`` tuples.
        closed: Whether close() was called.
    """

    def __init__(
        self,
        devices: List[Device],
        fail_indexes: Tuple[int, ...] = (),
        server_drop_indexes: Tuple[int, ...] = (),
    ) -> None:
        self._devices = devices
        self._fail_indexes = set(fail_indexes)
        self._server_drop_indexes = set(server_drop_indexes)
        self.calls: List[Tuple[int, str, str]] = []
        self.resizes: List[Tuple[int, int, int]] = []
        self.closed = False

    def list_devices(self) -> List[Device]:
        return list(self._devices)

    def set_color(self, device: Device, color: Color, mode: str) -> None:
        if device.index in self._server_drop_indexes:
            raise ServerUnavailableError("simulated server drop")
        if device.index in self._fail_indexes:
            raise DeviceError(f"simulated failure on device {device.index}")
        self.calls.append((device.index, color.as_hex(), mode))

    def resize_zone(self, device: Device, zone: int, size: int) -> None:
        if device.index in self._fail_indexes:
            raise DeviceError(f"simulated resize failure on device {device.index}")
        self.resizes.append((device.index, zone, size))

    def close(self) -> None:
        self.closed = True


@pytest.fixture
def sample_devices() -> List[Device]:
    """A representative mix of device categories."""
    return [
        Device(0, "Corsair Vengeance Pro RGB", "memory"),
        Device(1, "Corsair Vengeance Pro RGB", "memory"),
        Device(2, "B550M AORUS ELITE", "motherboard"),
    ]


@pytest.fixture
def fake_backend(sample_devices: List[Device]) -> FakeBackend:
    return FakeBackend(sample_devices)
