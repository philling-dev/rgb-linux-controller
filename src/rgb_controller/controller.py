"""High-level RGB controller orchestrating device discovery and color changes."""

from __future__ import annotations

from typing import List, NamedTuple, Optional

from rgb_controller.backends import Backend, Device, create_backend
from rgb_controller.colors import Color, parse_color
from rgb_controller.errors import DeviceError

# Default lighting mode when the user does not specify one.
DEFAULT_MODE = "Static"


class ApplyResult(NamedTuple):
    """Outcome of applying a color to one device.

    Attributes:
        device: The targeted device.
        ok: Whether the color was applied successfully.
        error: Error message when ``ok`` is ``False``, otherwise ``None``.
    """

    device: Device
    ok: bool
    error: Optional[str]


class RGBController:
    """Coordinate RGB changes across every detected device.

    The controller is deliberately backend-agnostic: pass a custom
    :class:`~rgb_controller.backends.Backend` (e.g. a fake) to unit-test the
    orchestration logic without any hardware or OpenRGB server.
    """

    def __init__(self, backend: Optional[Backend] = None) -> None:
        """Create a controller.

        Args:
            backend: Backend to use. When ``None``, the best available backend
                is auto-selected via
                :func:`~rgb_controller.backends.create_backend`.
        """
        self._backend = backend if backend is not None else create_backend()
        self._devices: Optional[List[Device]] = None

    @property
    def devices(self) -> List[Device]:
        """Detected devices, discovered lazily and cached after first access."""
        if self._devices is None:
            self._devices = self._backend.list_devices()
        return self._devices

    def refresh(self) -> List[Device]:
        """Force re-detection of devices and return the fresh list."""
        self._devices = self._backend.list_devices()
        return self._devices

    def apply(
        self,
        color: str,
        mode: str = DEFAULT_MODE,
        kind: Optional[str] = None,
    ) -> List[ApplyResult]:
        """Apply a color/mode to every matching device.

        Args:
            color: Named color or hex code (see
                :func:`~rgb_controller.colors.parse_color`).
            mode: Lighting mode, e.g. ``"Static"`` or ``"Breathing"``.
            kind: When set, only devices of this category are targeted (e.g.
                ``"memory"``); when ``None``, every device is targeted.

        Returns:
            One :class:`ApplyResult` per targeted device, in device order.

        Raises:
            ColorError: If ``color`` cannot be parsed.
            DeviceError: If no devices are detected at all.
        """
        parsed: Color = parse_color(color)

        targets = self.devices
        if kind is not None:
            targets = [device for device in targets if device.kind == kind]

        if not self.devices:
            raise DeviceError(
                "No RGB devices detected. Ensure OpenRGB is installed and, on "
                "first boot, that you rebooted after installation."
            )

        results: List[ApplyResult] = []
        for device in targets:
            try:
                self._backend.set_color(device, parsed, mode)
                results.append(ApplyResult(device, True, None))
            except DeviceError as exc:
                results.append(ApplyResult(device, False, str(exc)))
        return results
