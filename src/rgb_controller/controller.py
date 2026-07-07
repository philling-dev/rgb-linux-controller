"""High-level RGB controller orchestrating device discovery and color changes."""

from __future__ import annotations

from typing import List, NamedTuple, Optional

from rgb_controller.backends import Backend, Device, create_backend, mode_ignores_color
from rgb_controller.colors import Color, parse_color
from rgb_controller.errors import DeviceError, ServerUnavailableError

# Default lighting mode when the user does not specify one.
DEFAULT_MODE = "Static"


class ApplyResult(NamedTuple):
    """Outcome of applying a color to one device.

    Attributes:
        device: The targeted device.
        ok: Whether the command was applied successfully.
        error: Error message when ``ok`` is ``False``, otherwise ``None``.
        color_applied: ``False`` when the mode ignores the requested color
            (e.g. Rainbow); the mode still changed, but the color did not.
    """

    device: Device
    ok: bool
    error: Optional[str]
    color_applied: bool = True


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

    def __enter__(self) -> "RGBController":
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    def close(self) -> None:
        """Release backend resources (e.g. close the SDK socket)."""
        self._backend.close()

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

    def _select_targets(self, kind: Optional[str]) -> List[Device]:
        """Return the devices to act on, validating that any exist.

        Args:
            kind: Optional category filter.

        Returns:
            Every device when ``kind`` is ``None``, else those of that category.

        Raises:
            DeviceError: If no devices are detected at all.
        """
        all_devices = self.devices
        if not all_devices:
            raise DeviceError(
                "No RGB devices detected. Ensure OpenRGB is installed and, on "
                "first boot, that you rebooted after installation."
            )
        if kind is None:
            return all_devices
        return [device for device in all_devices if device.kind == kind]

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
            Empty if ``kind`` matches no device (the caller decides how to
            report that).

        Raises:
            ColorError: If ``color`` cannot be parsed.
            DeviceError: If no devices are detected at all.
        """
        parsed: Color = parse_color(color)
        targets = self._select_targets(kind)
        color_applied = not mode_ignores_color(mode)

        results: List[ApplyResult] = []
        for device in targets:
            try:
                self._backend.set_color(device, parsed, mode)
                results.append(ApplyResult(device, True, None, color_applied))
            except ServerUnavailableError:
                # The server dropped mid-batch: abort rather than reporting a
                # misleading per-device failure for every remaining device.
                raise
            except DeviceError as exc:
                results.append(ApplyResult(device, False, str(exc), color_applied))
        return results

    def resize(
        self, size: int, zone: int = 0, kind: Optional[str] = None
    ) -> List[ApplyResult]:
        """Set the LED count of a zone on every matching device.

        Needed for ARGB headers (e.g. AIGO fans wired through a motherboard
        header): OpenRGB must know how many LEDs are attached to light them
        correctly in Direct mode.

        Args:
            size: Number of LEDs on the zone.
            zone: Zone index (default the first zone).
            kind: Optional category filter.

        Returns:
            One :class:`ApplyResult` per targeted device.

        Raises:
            DeviceError: If no devices are detected at all.
        """
        targets = self._select_targets(kind)
        results: List[ApplyResult] = []
        for device in targets:
            try:
                self._backend.resize_zone(device, zone, size)
                results.append(ApplyResult(device, True, None))
            except ServerUnavailableError:
                raise
            except DeviceError as exc:
                results.append(ApplyResult(device, False, str(exc)))
        return results
