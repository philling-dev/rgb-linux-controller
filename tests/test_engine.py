"""Unit tests for the software effect engine."""

from __future__ import annotations

from rgb_controller.backends import Device, Zone
from rgb_controller.colors import Color
from rgb_controller.engine import (
    EffectEngine,
    EffectParams,
    cycles_per_second,
    render_device,
    render_zone,
    wants_software,
)

RED = Color(255, 0, 0)


def test_rainbow_has_distinct_colors_along_the_zone() -> None:
    frame = render_zone(EffectParams("rainbow", RED), 12, 0.0)
    assert len(frame) == 12
    assert len(set(frame)) == 12  # a real wave, not one solid color


def test_spectrum_is_one_color_that_changes_over_time() -> None:
    a = render_zone(EffectParams("spectrum", RED), 12, 0.0)
    b = render_zone(EffectParams("spectrum", RED, speed=100), 12, 0.3)
    assert len(set(a)) == 1 and a != b


def test_brightness_scales_static() -> None:
    frame = render_zone(EffectParams("static", Color(200, 100, 0), brightness=50), 3, 0)
    assert frame == [Color(100, 50, 0)] * 3


def test_breathing_goes_dark_and_bright() -> None:
    params = EffectParams("breathing", RED, speed=50)
    period = 1 / cycles_per_second(50)
    dark = render_zone(params, 1, 0.0)[0]
    bright = render_zone(params, 1, period / 2)[0]
    assert dark.red < 30 and bright.red > 240


def test_speed_increases_frequency() -> None:
    assert cycles_per_second(100) > cycles_per_second(50) > cycles_per_second(0) > 0


def test_each_zone_gets_the_full_effect() -> None:
    frame = render_device(EffectParams("rainbow", RED), [12, 1], 0.0)
    assert len(frame) == 13
    assert frame[0] == frame[12]  # single-LED zone in step with LED 0


def test_zero_leds() -> None:
    assert render_zone(EffectParams("rainbow", RED), 0, 0.0) == []


def _mobo() -> Device:
    return Device(
        2, "Mobo", "motherboard", ("Direct",), (Zone("D_LED1", 12, True), Zone("C1", 1))
    )


def test_wants_software_only_for_argb_devices() -> None:
    ram = Device(0, "RAM", "memory", ("Direct", "Rainbow Wave"), (Zone("DRAM", 10, False),))
    assert wants_software(_mobo(), "rainbow") is True
    assert wants_software(_mobo(), "static") is False
    assert wants_software(ram, "rainbow") is False


def test_engine_sends_frames_and_releases_failing_devices() -> None:
    sent = []

    def send(device, colors):
        if device.index == 9:
            raise OSError("gone")
        sent.append((device.index, len(colors)))

    engine = EffectEngine(send)
    engine.assign(_mobo(), EffectParams("rainbow", RED))
    engine.assign(Device(9, "Broken", "ledstrip", (), (Zone("Z", 4, True),)), EffectParams("wave", RED))
    errors = engine.tick(0.0)
    assert sent == [(2, 13)]
    assert len(errors) == 1 and "Broken" in errors[0]
    engine.tick(0.1)
    assert sent[-1] == (2, 13) and len(sent) == 2
    engine.release(_mobo())
    assert engine.active is False


def test_missing_hardware_effect_falls_back_to_software() -> None:
    ram = Device(0, "RAM", "memory", ("Direct", "Color Pulse"), (Zone("DRAM", 10, False),))
    assert wants_software(ram, "flashing") is True  # no hardware flashing
    assert wants_software(ram, "breathing") is False  # Color Pulse exists
    no_direct = Device(1, "X", "mouse", ("Static",), (Zone("Z", 1, False),))
    assert wants_software(no_direct, "flashing") is False


BLUE = Color(0, 0, 255)


def test_gradient_goes_from_color_to_color2() -> None:
    frame = render_zone(EffectParams("gradient", RED, color2=BLUE), 5, 0.0)
    assert frame[0] == RED and frame[-1] == BLUE
    assert frame[2] == Color(128, 0, 128)


def test_wave_with_color2_uses_it_as_background() -> None:
    frame = render_zone(EffectParams("wave", RED, color2=BLUE), 12, 0.0)
    assert RED in frame and BLUE in frame


def test_breathing_alternates_with_color2() -> None:
    params = EffectParams("breathing", RED, speed=50, color2=BLUE)
    period = 1 / cycles_per_second(50)
    first = render_zone(params, 1, period * 0.5)[0]
    second = render_zone(params, 1, period * 1.5)[0]
    assert first.red > 200 and first.blue == 0
    assert second.blue > 200 and second.red == 0


def test_server_loss_keeps_assignments() -> None:
    import pytest

    from rgb_controller.errors import ServerUnavailableError

    def send(_device, _colors):
        raise ServerUnavailableError("down")

    engine = EffectEngine(send)
    engine.assign(_mobo(), EffectParams("rainbow", RED))
    with pytest.raises(ServerUnavailableError):
        engine.tick(0.0)
    assert engine.active  # resumes after the host reconnects


import pytest as _pytest  # noqa: E402

from rgb_controller.engine import SOFTWARE_EFFECTS, noise, temperature_color  # noqa: E402


@_pytest.mark.parametrize("effect", SOFTWARE_EFFECTS)
def test_every_effect_renders_the_requested_led_count(effect) -> None:
    for t in (0.0, 0.37, 2.5):
        frame = render_zone(EffectParams(effect, RED, color2=BLUE, temperature=60), 12, t)
        assert len(frame) == 12
        assert all(0 <= v <= 255 for c in frame for v in c)


def test_noise_is_deterministic_and_bounded() -> None:
    assert noise(3, 7) == noise(3, 7)
    assert all(0 <= noise(i, k) < 1 for i in range(20) for k in range(5))


def test_temperature_scale() -> None:
    assert temperature_color(20) == Color(0, 120, 255)
    assert temperature_color(95) == Color(255, 40, 0)
    assert temperature_color(None) == Color(0, 220, 120)


def test_marquee_lights_every_third_led() -> None:
    frame = render_zone(EffectParams("marquee", RED), 9, 0.0)
    assert [c == RED for c in frame] == [True, False, False] * 3


def test_engine_passes_cpu_temperature() -> None:
    sent = []
    engine = EffectEngine(lambda _d, colors: sent.append(colors[0]))
    engine.assign(_mobo(), EffectParams("temperature", RED))
    engine.tick(0.0, temperature=90)
    assert sent[-1] == Color(255, 40, 0)


def test_sync_renders_memory_in_software_too() -> None:
    ram = Device(0, "RAM", "memory", ("Direct", "Rainbow Wave"), (Zone("DRAM", 10, False),))
    assert wants_software(ram, "rainbow", sync=False) is False  # hardware effect
    assert wants_software(ram, "rainbow", sync=True) is True  # same clock as the fans
    assert wants_software(ram, "static", sync=True) is False
    no_direct = Device(1, "X", "mouse", ("Rainbow",), (Zone("Z", 1, False),))
    assert wants_software(no_direct, "rainbow", sync=True) is False
