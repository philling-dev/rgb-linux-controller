"""Unit tests for the persisted lighting state."""

from __future__ import annotations

from rgb_controller.state import LightingState


def test_round_trip(tmp_path) -> None:
    path = tmp_path / "state.json"
    state = LightingState(path)
    state.zone_sizes["Mobo/D_LED1"] = 60
    state.record_lighting("blue", "static", None)
    state.save()

    loaded = LightingState.load(path)
    assert loaded.zone_sizes == {"Mobo/D_LED1": 60}
    assert loaded.lighting == {
        "all": {
            "color": "#0000FF", "mode": "static", "speed": 50, "brightness": 100, "color2": None
        }
    }


def test_apply_to_all_clears_overrides(tmp_path) -> None:
    state = LightingState(tmp_path / "s.json")
    state.record_lighting("red", "breathing", "memory")
    state.record_lighting("green", "static", None)
    assert list(state.lighting) == ["all"]


def test_ordered_lighting_puts_all_first(tmp_path) -> None:
    state = LightingState(tmp_path / "s.json")
    state.record_lighting("green", "static", None)
    state.record_lighting("red", "breathing", "memory")
    order = [kind for kind, _entry in state.ordered_lighting()]
    assert order == [None, "memory"]


def test_missing_or_corrupt_file_is_empty(tmp_path) -> None:
    assert LightingState.load(tmp_path / "nope.json").lighting == {}
    bad = tmp_path / "bad.json"
    bad.write_text("{not json")
    loaded = LightingState.load(bad)
    assert loaded.lighting == {} and loaded.zone_sizes == {}


def test_invalid_entries_are_dropped(tmp_path) -> None:
    path = tmp_path / "s.json"
    path.write_text('{"zone_sizes": {"a/b": -1, "c/d": 5}, "lighting": {"all": {"color": "red"}}}')
    loaded = LightingState.load(path)
    assert loaded.zone_sizes == {"c/d": 5}
    assert loaded.lighting == {}


def test_color2_is_normalized(tmp_path) -> None:
    state = LightingState(tmp_path / "s.json")
    state.record_lighting("red", "gradient", None, color2="blue")
    assert state.lighting["all"]["color2"] == "#0000FF"
    state.record_lighting("red", "gradient", None, color2="not-a-color")
    assert state.lighting["all"]["color2"] is None


def test_settings_round_trip(tmp_path) -> None:
    path = tmp_path / "s.json"
    state = LightingState(path)
    assert state.settings["sync"] is True
    state.settings["sync"] = False
    state.save()
    assert LightingState.load(path).settings["sync"] is False
