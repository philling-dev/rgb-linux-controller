"""Lighting manager: one entry point for the GUI and tray.

Combines the hardware path (:class:`~rgb_controller.controller.RGBController`)
with the software effect engine, and keeps the persisted state in sync:

* devices with good built-in effects (memory, GPUs) get the hardware mode;
* devices with ARGB headers get animated effects rendered in software;
* every change is saved so it can be restored at the next login.
"""

from __future__ import annotations

import time
from typing import Dict, List, Optional

from rgb_controller.backends import Device
from rgb_controller.colors import parse_color
from rgb_controller.controller import ApplyResult, RGBController
from rgb_controller.effects import EFFECT_GRADIENT, EFFECT_OFF, EFFECT_STATIC, effect_of
from rgb_controller.engine import EffectEngine, EffectParams, wants_software
from rgb_controller.sensors import CpuTemperature
from rgb_controller.errors import ColorError, DeviceError
from rgb_controller.state import (
    DEFAULT_BRIGHTNESS,
    DEFAULT_SPEED,
    SCOPE_ALL,
    LightingState,
)


class LightingManager:
    """Applies lighting to scopes (``"all"`` or a device kind)."""

    def __init__(self, controller: RGBController, state: LightingState) -> None:
        self.controller = controller
        self.state = state
        self.engine = EffectEngine(controller.set_leds)
        self._t0 = time.monotonic()
        self._sensor = CpuTemperature()
        self.cpu_temp: Optional[float] = self._sensor.read()
        self._temp_read_at = 0.0

    # -- queries
    @property
    def devices(self) -> List[Device]:
        return self.controller.devices

    def kinds(self) -> List[str]:
        """Device kinds present, in detection order, without duplicates."""
        seen: List[str] = []
        for device in self.devices:
            if device.kind not in seen:
                seen.append(device.kind)
        return seen

    def entry_for(self, scope: str) -> Dict:
        """Lighting currently stored for ``scope`` (falls back to ``all``)."""
        entry = self.state.lighting.get(scope) or self.state.lighting.get(SCOPE_ALL)
        if entry:
            return dict(entry)
        return {
            "color": "#FFFFFF",
            "mode": EFFECT_STATIC,
            "speed": DEFAULT_SPEED,
            "brightness": DEFAULT_BRIGHTNESS,
        }

    def entry_for_device(self, device: Device) -> Dict:
        return self.entry_for(device.kind if device.kind in self.state.lighting else SCOPE_ALL)

    def now(self) -> float:
        return time.monotonic() - self._t0

    # -- actions
    def apply(
        self,
        scope: str,
        color: str,
        effect: str,
        speed: int = DEFAULT_SPEED,
        brightness: int = DEFAULT_BRIGHTNESS,
        save: bool = True,
        color2: Optional[str] = None,
    ) -> List[str]:
        """Apply lighting to a scope.

        Args:
            scope: ``"all"`` or a device kind such as ``"memory"``.
            color: Named or hex color.
            effect: Generic effect (see :mod:`rgb_controller.effects`).
            speed: 0-100.
            brightness: 0-100.
            save: Persist the change for the next login.
            color2: Optional second color (gradient end, alternate color...).

        Returns:
            Human-readable errors (empty when everything worked).
        """
        parsed = parse_color(color)
        parsed2 = parse_color(color2) if color2 else None
        kind = None if scope == SCOPE_ALL else scope
        targets = [d for d in self.devices if kind is None or d.kind == kind]
        if any(d.empty_argb_zones() for d in targets):
            self.controller.fill_empty_argb()
            targets = [d for d in self.devices if kind is None or d.kind == kind]

        errors: List[str] = []
        hardware: List[Device] = []
        params = EffectParams(effect_of(effect) or effect, parsed, speed, brightness, parsed2)
        sync = bool(self.state.settings.get("sync", True))
        for device in targets:
            if wants_software(device, params.effect, sync):
                self.engine.assign(device, params)
            else:
                self.engine.release(device)
                hardware.append(device)

        if hardware:
            mode = EFFECT_OFF if params.effect == EFFECT_OFF else effect
            if params.effect == EFFECT_GRADIENT:
                mode = EFFECT_STATIC  # no per-LED control: solid main color
            results: List[ApplyResult] = self.controller.apply_devices(
                hardware, parsed, mode, speed=speed, brightness=brightness, color2=parsed2
            )
            errors += [f"{r.device.name}: {r.error}" for r in results if not r.ok]

        if save:
            self.state.record_lighting(color, effect, kind, speed, brightness, color2)
            self.save()
        return errors

    def set_sync(self, enabled: bool) -> None:
        """Turn effect synchronisation on/off and re-apply the lighting."""
        self.state.settings["sync"] = bool(enabled)
        self.save()
        self.restore_lighting()

    def resize_zone(self, device: Device, zone_name: str, size: int) -> None:
        """Change an ARGB header's LED count, remember it and re-apply."""
        from rgb_controller.state import zone_key

        self.controller.resize_by_name(device.name, zone_name, size)
        self.state.zone_sizes[zone_key(device.name, zone_name)] = size
        self.save()
        self.restore_lighting()

    def restore(self) -> List[str]:
        """Re-apply saved zone sizes and lighting (used at login)."""
        for key, size in self.state.zone_sizes.items():
            device_name, _, zone_name = key.rpartition("/")
            if device_name:
                try:
                    self.controller.resize_by_name(device_name, zone_name, size)
                except DeviceError:
                    pass
        return self.restore_lighting()

    def restore_lighting(self) -> List[str]:
        self.engine.clear()
        errors: List[str] = []
        entries = list(self.state.ordered_lighting())
        if not entries:
            return errors
        for kind, entry in entries:
            try:
                errors += self.apply(
                    kind or SCOPE_ALL,
                    entry["color"],
                    entry["mode"],
                    entry.get("speed", DEFAULT_SPEED),
                    entry.get("brightness", DEFAULT_BRIGHTNESS),
                    save=False,
                    color2=entry.get("color2"),
                )
            except ColorError:
                continue
        return errors

    # Distinct, easy-to-name colors for "identify connections".
    IDENTIFY_PALETTE = (
        "#FF0000", "#00FF00", "#0000FF", "#FFFF00", "#FF00FF",
        "#00FFFF", "#FFFFFF", "#FF7F00", "#7F00FF", "#00FF7F",
    )

    def identify(self) -> List[Dict]:
        """Light every zone of every device in a different solid color.

        Software effects are paused; call :meth:`restore_lighting` afterwards.

        Returns:
            ``[{"device", "zone", "color"}]`` so the UI can show a legend.
        """
        self.engine.clear()
        legend: List[Dict] = []
        palette = [parse_color(c) for c in self.IDENTIFY_PALETTE]
        index = 0
        for device in self.devices:
            colors = []
            for zone in device.zones:
                color = palette[index % len(palette)]
                index += 1
                colors.extend([color] * (zone.leds or 0))
                legend.append(
                    {"device": device.name, "zone": zone.name, "color": "#" + color.as_hex()}
                )
            if colors:
                try:
                    self.controller.set_leds(device, colors)
                except DeviceError:
                    pass
        return legend

    def tick(self) -> List[str]:
        """Push one frame of software effects (call ~30 times per second)."""
        t = self.now()
        if t - self._temp_read_at >= 1.0:
            self._temp_read_at = t
            self.cpu_temp = self._sensor.read()
        return self.engine.tick(t, self.cpu_temp)

    def save(self) -> None:
        try:
            self.state.save()
        except OSError:
            pass

    def reload_state(self) -> None:
        """Pick up changes made by the CLI while the app is running."""
        self.state = LightingState.load(self.state.path)

    def params_for(self, device: Device, t: Optional[float] = None) -> EffectParams:
        """Effect parameters a device is showing (for the GUI preview)."""
        entry = self.entry_for_device(device)
        try:
            color = parse_color(entry["color"])
        except ColorError:
            color = parse_color("white")
        effect = effect_of(entry["mode"]) or EFFECT_STATIC
        color2 = None
        if entry.get("color2"):
            try:
                color2 = parse_color(entry["color2"])
            except ColorError:
                pass
        return EffectParams(
            effect, color, entry.get("speed", 50), entry.get("brightness", 100), color2
        )
