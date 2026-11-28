"""Software lighting effects.

Many controllers only offer "whole color" hardware effects: the Gigabyte RGB
Fusion "Color Cycle", for example, changes every LED on an ARGB header to the
same color at once, so fans never show a real rainbow. This module renders
effects LED by LED on the computer and streams the frames to the device in
Direct mode, so ARGB fans and strips get proper waves.

Two layers:

* :func:`render_zone` — pure frame math (no I/O), shared by the streaming
  engine and the GUI preview so what you see is what the hardware shows.
* :class:`EffectEngine` — keeps per-device assignments and pushes frames when
  :meth:`EffectEngine.tick` is called by the host's main loop.
"""

from __future__ import annotations

import colorsys
import math
from typing import Callable, Dict, List, NamedTuple, Optional, Sequence

from rgb_controller.backends import Device
from rgb_controller.colors import Color
from rgb_controller.errors import ServerUnavailableError
from rgb_controller.effects import (
    EFFECT_AURORA,
    EFFECT_BREATHING,
    EFFECT_CANDLE,
    EFFECT_COMET,
    EFFECT_FIRE,
    EFFECT_FLASHING,
    EFFECT_GRADIENT,
    EFFECT_HEARTBEAT,
    EFFECT_MARQUEE,
    EFFECT_OCEAN,
    EFFECT_RAIN,
    EFFECT_RAINBOW,
    EFFECT_RAINBOW_BREATHING,
    EFFECT_SCANNER,
    EFFECT_SPECTRUM,
    EFFECT_STATIC,
    EFFECT_STROBE,
    EFFECT_TEMPERATURE,
    EFFECT_TWINKLE,
    EFFECT_WAVE,
    resolve_mode,
)

# Effects rendered in software for devices that support per-LED streaming.
SOFTWARE_EFFECTS = (
    EFFECT_BREATHING,
    EFFECT_FLASHING,
    EFFECT_GRADIENT,
    EFFECT_RAINBOW,
    EFFECT_SPECTRUM,
    EFFECT_WAVE,
    EFFECT_COMET,
    EFFECT_GRADIENT,
    EFFECT_MARQUEE,
    EFFECT_SCANNER,
    EFFECT_RAIN,
    EFFECT_TWINKLE,
    EFFECT_STROBE,
    EFFECT_HEARTBEAT,
    EFFECT_RAINBOW_BREATHING,
    EFFECT_FIRE,
    EFFECT_CANDLE,
    EFFECT_AURORA,
    EFFECT_OCEAN,
    EFFECT_TEMPERATURE,
)

FRAME_INTERVAL_MS = 33  # ~30 fps; ARGB controllers handle this comfortably

BLACK = Color(0, 0, 0)


class EffectParams(NamedTuple):
    """What to render.

    Attributes:
        effect: Generic effect key.
        color: Main color.
        speed: 0-100.
        brightness: 0-100.
        color2: Optional second color: gradient end, breathing/flashing
            alternate color, background of moving effects.
        temperature: CPU temperature in degrees C (temperature effect).
    """

    effect: str
    color: Color
    speed: int = 50
    brightness: int = 100
    color2: Optional[Color] = None
    temperature: Optional[float] = None


def cycles_per_second(speed: int) -> float:
    """Map speed 0-100 to an effect frequency (0.05 to 1.5 cycles/s)."""
    speed = max(0, min(100, speed))
    return 0.05 * (30 ** (speed / 100))


def _hsv(hue: float, value: float = 1.0) -> Color:
    r, g, b = colorsys.hsv_to_rgb(hue % 1.0, 1.0, max(0.0, min(1.0, value)))
    return Color(round(r * 255), round(g * 255), round(b * 255))


def _mix(a: Color, b: Color, t: float) -> Color:
    """Linear blend from ``a`` (t=0) to ``b`` (t=1)."""
    t = max(0.0, min(1.0, t))
    return Color(
        round(a.red + (b.red - a.red) * t),
        round(a.green + (b.green - a.green) * t),
        round(a.blue + (b.blue - a.blue) * t),
    )


def noise(i: float, k: float) -> float:
    """Deterministic pseudo-random value in [0, 1) (same formula in the UI)."""
    x = math.sin(i * 12.9898 + k * 78.233) * 43758.5453
    return x - math.floor(x)


def smooth_noise(i: float, t: float) -> float:
    """Noise interpolated over time, for flicker without jumps."""
    k = math.floor(t)
    f = t - k
    f = f * f * (3 - 2 * f)
    return noise(i, k) * (1 - f) + noise(i, k + 1) * f


# Temperature scale for the "temperature" effect (degrees C -> color).
TEMPERATURE_STOPS = (
    (35.0, Color(0, 120, 255)),
    (50.0, Color(0, 220, 120)),
    (65.0, Color(255, 210, 0)),
    (80.0, Color(255, 40, 0)),
)


def temperature_color(celsius: Optional[float]) -> Color:
    """Blue when cool, green, yellow, red when hot."""
    if celsius is None:
        return TEMPERATURE_STOPS[1][1]
    if celsius <= TEMPERATURE_STOPS[0][0]:
        return TEMPERATURE_STOPS[0][1]
    for (t0, c0), (t1, c1) in zip(TEMPERATURE_STOPS, TEMPERATURE_STOPS[1:]):
        if celsius <= t1:
            return _mix(c0, c1, (celsius - t0) / (t1 - t0))
    return TEMPERATURE_STOPS[-1][1]


def _dim(color: Color, factor: float) -> Color:
    factor = max(0.0, min(1.0, factor))
    return Color(
        round(color.red * factor), round(color.green * factor), round(color.blue * factor)
    )


def render_zone(params: EffectParams, leds: int, t: float) -> List[Color]:
    """Compute the colors of one zone at time ``t`` (seconds).

    Args:
        params: Effect parameters.
        leds: Number of LEDs in the zone (a single fan, strip, stick...).
        t: Time in seconds; any monotonic clock works.

    Returns:
        ``leds`` colors, first LED first.
    """
    if leds <= 0:
        return []
    level = max(0, min(100, params.brightness)) / 100
    phase = t * cycles_per_second(params.speed)
    effect = params.effect
    base = params.color

    if effect == EFFECT_RAINBOW:
        return [_hsv(phase + i / leds, level) for i in range(leds)]
    if effect == EFFECT_SPECTRUM:
        return [_hsv(phase, level)] * leds
    second = params.color2
    if effect == EFFECT_GRADIENT:
        end = second if second is not None else base
        span = max(leds - 1, 1)
        return [_dim(_mix(base, end, i / span), level) for i in range(leds)]
    if effect == EFFECT_BREATHING:
        wave = 0.5 - 0.5 * math.cos(2 * math.pi * phase)
        color = base
        if second is not None and int(phase) % 2 == 1:
            color = second  # alternate colors on every breath
        return [_dim(color, level * (0.05 + 0.95 * wave))] * leds
    if effect == EFFECT_FLASHING:
        on = (phase * 2) % 1.0 < 0.5
        if second is not None:
            return [_dim(base if on else second, level)] * leds
        return [_dim(base, level if on else 0)] * leds
    if effect == EFFECT_WAVE:
        out = []
        for i in range(leds):
            x = max(0.0, math.cos(2 * math.pi * (i / leds - phase))) ** 2
            if second is not None:
                out.append(_dim(_mix(second, base, x), level))
            else:
                out.append(_dim(base, level * (0.08 + 0.92 * x)))
        return out
    if effect == EFFECT_COMET:
        head = (phase % 1.0) * leds
        out = []
        for i in range(leds):
            distance = (head - i) % leds  # LEDs behind the head
            tail = max(0.0, 1.0 - distance / max(leds * 0.6, 1))
            if second is not None:
                out.append(_dim(_mix(second, base, tail), level * max(tail, 0.12)))
            else:
                out.append(_dim(base, level * tail ** 2))
        return out
    background = second if second is not None else BLACK
    if effect == EFFECT_MARQUEE:
        shift = int(phase * 6)
        return [_dim(base if (i + shift) % 3 == 0 else background, level) for i in range(leds)]
    if effect == EFFECT_SCANNER:
        pos = (1 - abs((phase % 1.0) * 2 - 1)) * (leds - 1)
        width = leds * 0.18 + 1
        return [
            _dim(_mix(background, base, max(0.0, 1 - abs(i - pos) / width) ** 2), level)
            for i in range(leds)
        ]
    if effect == EFFECT_RAIN:
        out = []
        for i in range(leds):
            drop = 0.0
            for k in range(3):
                head = ((phase + k / 3 + noise(k, 3) * 0.2) % 1.0) * leds
                distance = (head - i) % leds
                drop = max(drop, 1 - distance / max(leds * 0.25, 1))
            out.append(_dim(_mix(background, base, max(0.0, drop) ** 2), level))
        return out
    if effect == EFFECT_TWINKLE:
        out = []
        for i in range(leds):
            v = max(0.0, math.sin(2 * math.pi * (phase * 0.7 + noise(i, 0)))) ** 6
            if second is not None:
                out.append(_dim(_mix(second, base, v), level))
            else:
                out.append(_dim(base, level * (0.12 + 0.88 * v)))
        return out
    if effect == EFFECT_STROBE:
        on = (phase * 4) % 1.0 < 0.12
        return [_dim(base if on else background, level)] * leds
    if effect == EFFECT_HEARTBEAT:
        x = phase % 1.0
        v = math.exp(-(((x - 0.1) / 0.04) ** 2)) + 0.7 * math.exp(-(((x - 0.3) / 0.05) ** 2))
        return [_dim(base, level * max(0.06, min(1.0, v)))] * leds
    if effect == EFFECT_RAINBOW_BREATHING:
        wave = 0.5 - 0.5 * math.cos(2 * math.pi * phase)
        return [_hsv(math.floor(phase) * 0.17, level * (0.05 + 0.95 * wave))] * leds
    if effect == EFFECT_FIRE:
        out = []
        for i in range(leds):
            heat = smooth_noise(i, phase * 8)
            color = _mix(Color(255, 30, 0), Color(255, 170, 30), heat)
            out.append(_dim(color, level * (0.45 + 0.55 * heat)))
        return out
    if effect == EFFECT_CANDLE:
        flame = smooth_noise(0, phase * 6)
        return [
            _dim(Color(255, 140, 40), level * (0.55 + 0.35 * flame + 0.1 * noise(i, 7)))
            for i in range(leds)
        ]
    if effect == EFFECT_AURORA:
        out = []
        for i in range(leds):
            u = i / leds
            hue = (
                0.42
                + 0.2 * math.sin(2 * math.pi * (phase * 0.5 + u))
                + 0.06 * math.sin(2 * math.pi * (phase * 1.3 + 2 * u))
            )
            v = 0.55 + 0.45 * math.sin(2 * math.pi * (phase * 0.8 + 1.5 * u))
            out.append(_hsv(hue, level * v))
        return out
    if effect == EFFECT_OCEAN:
        out = []
        for i in range(leds):
            u = i / leds
            hue = 0.55 + 0.06 * math.sin(2 * math.pi * (phase * 0.6 + u))
            v = 0.45 + 0.55 * max(0.0, math.sin(2 * math.pi * (u - phase))) ** 1.5
            out.append(_hsv(hue, level * v))
        return out
    if effect == EFFECT_TEMPERATURE:
        return [_dim(temperature_color(params.temperature), level)] * leds
    # Static (and anything unknown): solid color.
    return [_dim(base, level)] * leds


def render_device(params: EffectParams, zone_sizes: Sequence[int], t: float) -> List[Color]:
    """Render every zone of a device and concatenate them in LED order.

    Each zone gets the full effect independently. That matches how hubs wire
    fans in parallel (every fan shows the same frame) and keeps single-LED
    zones in step with the rest.
    """
    colors: List[Color] = []
    for size in zone_sizes:
        colors.extend(render_zone(params, size, t))
    return colors


class EffectEngine:
    """Streams software effects to assigned devices.

    The engine has no timer of its own: the host (GTK main loop, a CLI loop or
    a test) calls :meth:`tick` every :data:`FRAME_INTERVAL_MS`.
    """

    def __init__(self, send: Callable[[Device, List[Color]], None]) -> None:
        """Create the engine.

        Args:
            send: Function writing per-LED colors to a device, usually
                :meth:`~rgb_controller.controller.RGBController.set_leds`.
        """
        self._send = send
        self._assigned: Dict[int, tuple] = {}

    @property
    def active(self) -> bool:
        """Whether any device currently runs a software effect."""
        return bool(self._assigned)

    def assign(self, device: Device, params: EffectParams) -> None:
        """Run ``params`` on ``device`` from the next tick on."""
        self._assigned[device.index] = (device, params)

    def release(self, device: Device) -> None:
        """Stop streaming to ``device`` (a hardware mode takes over)."""
        self._assigned.pop(device.index, None)

    def clear(self) -> None:
        """Stop every software effect."""
        self._assigned.clear()

    def params_for(self, device: Device) -> Optional[EffectParams]:
        entry = self._assigned.get(device.index)
        return entry[1] if entry else None

    def tick(self, t: float, temperature: Optional[float] = None) -> List[str]:
        """Render and send one frame to every assigned device.

        Returns:
            Error messages for devices that failed (they are released so a
            broken device does not spam errors 30 times per second).

        Raises:
            ServerUnavailableError: If the OpenRGB server is unreachable; the
                assignments are kept so effects resume after reconnecting.
        """
        errors: List[str] = []
        for index, (device, params) in list(self._assigned.items()):
            sizes = [zone.leds or 0 for zone in device.zones] or [1]
            if params.effect == EFFECT_TEMPERATURE:
                params = params._replace(temperature=temperature)
            try:
                self._send(device, render_device(params, sizes, t))
            except ServerUnavailableError:
                raise  # the host reconnects; keep the assignments
            except Exception as exc:  # noqa: BLE001 - reported to the caller
                errors.append(f"{device.name}: {exc}")
                self._assigned.pop(index, None)
        return errors


def wants_software(device: Device, effect: str, sync: bool = False) -> bool:
    """Decide whether ``effect`` should be rendered in software on ``device``.

    * Devices with ARGB headers (motherboards, LED strip controllers) only
      offer whole-color hardware effects, so animated effects are streamed.
    * Devices without a hardware mode for the effect (e.g. "flashing" on
      Corsair memory) get it in software too, as long as they accept per-LED
      colors (a ``Direct`` mode).
    * With ``sync`` on, every device that accepts per-LED colors is rendered
      in software, so all devices follow one clock, speed and pattern.
    * Otherwise built-in effects are used (cheaper, but each device runs its
      own timing).

    Static colors are always set directly.
    """
    if effect == EFFECT_STATIC or effect not in SOFTWARE_EFFECTS:
        return False
    if any(zone.resizable for zone in device.zones):
        return True
    if not device.modes:
        return False
    has_direct = any(m.lower() == "direct" for m in device.modes)
    if not has_direct:
        return False
    return sync or resolve_mode(effect, device.modes) is None
