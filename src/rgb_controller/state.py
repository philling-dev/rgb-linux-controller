"""Persistent lighting state.

OpenRGB does not remember what a client applied: after a reboot (or a restart
of the server) devices fall back to their hardware defaults, and ARGB header
sizes are lost. This module stores the last applied lighting and zone sizes in
``$XDG_CONFIG_HOME/rgb-linux-controller/state.json`` so they can be restored
with ``rgb-controller --restore`` (run automatically by the tray app at login).

Format::

    {
      "version": 1,
      "zone_sizes": {"B550M AORUS ELITE/D_LED1": 60},
      "lighting": {
        "all":    {"color": "#0000FF", "mode": "static", "speed": 50, "brightness": 100},
        "memory": {"color": "#FF0000", "mode": "breathing", "speed": 50, "brightness": 100}
      }
    }

``lighting["all"]`` is applied first, then per-category overrides.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Dict, Optional

from rgb_controller.colors import parse_color
from rgb_controller.errors import ColorError

STATE_VERSION = 1
SCOPE_ALL = "all"
DEFAULT_SPEED = 50
DEFAULT_BRIGHTNESS = 100


def _percent(value: object, default: int) -> int:
    """Clamp a stored 0-100 value; anything invalid becomes ``default``."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return default
    return max(0, min(100, int(value)))


def _color_or_none(value: object) -> Optional[str]:
    """Normalize an optional color to ``#RRGGBB`` (invalid becomes ``None``)."""
    if not isinstance(value, str) or not value:
        return None
    try:
        return "#" + parse_color(value).as_hex()
    except ColorError:
        return None


def default_state_path() -> Path:
    """Return the per-user state file location (XDG config dir)."""
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(Path.home(), ".config")
    return Path(base) / "rgb-linux-controller" / "state.json"


def zone_key(device_name: str, zone_name: str) -> str:
    """Stable key for a zone: device and zone names survive index changes."""
    return f"{device_name}/{zone_name}"


class LightingState:
    """In-memory view of the persisted state with load/save helpers."""

    def __init__(self, path: Optional[Path] = None) -> None:
        self.path = path or default_state_path()
        self.zone_sizes: Dict[str, int] = {}
        # Fans wired to each ARGB header (display only: hubs mirror one fan).
        self.fan_counts: Dict[str, int] = {}
        # App preferences. "sync": render animated effects in software on every
        # device so they share one clock (instead of each device's own effect).
        self.settings: Dict[str, bool] = {"sync": True}
        self.lighting: Dict[str, Dict[str, str]] = {}

    @classmethod
    def load(cls, path: Optional[Path] = None) -> "LightingState":
        """Load the state file; a missing or corrupt file yields empty state."""
        state = cls(path)
        try:
            data = json.loads(state.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return state
        if not isinstance(data, dict):
            return state
        sizes = data.get("zone_sizes", {})
        if isinstance(sizes, dict):
            state.zone_sizes = {
                str(k): int(v)
                for k, v in sizes.items()
                if isinstance(v, int) and v >= 0
            }
        fans = data.get("fan_counts", {})
        if isinstance(fans, dict):
            state.fan_counts = {
                str(k): int(v)
                for k, v in fans.items()
                if isinstance(v, int) and not isinstance(v, bool) and 0 <= v <= 64
            }
        settings = data.get("settings", {})
        if isinstance(settings, dict):
            state.settings.update(
                {str(k): v for k, v in settings.items() if isinstance(v, bool)}
            )
        lighting = data.get("lighting", {})
        if isinstance(lighting, dict):
            state.lighting = {
                str(scope): {
                    "color": str(v["color"]),
                    "mode": str(v["mode"]),
                    "speed": _percent(v.get("speed"), DEFAULT_SPEED),
                    "brightness": _percent(v.get("brightness"), DEFAULT_BRIGHTNESS),
                    "color2": _color_or_none(v.get("color2")),
                }
                for scope, v in lighting.items()
                if isinstance(v, dict) and "color" in v and "mode" in v
            }
        return state

    def save(self) -> None:
        """Write the state atomically (temp file + rename)."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "version": STATE_VERSION,
            "zone_sizes": self.zone_sizes,
            "fan_counts": self.fan_counts,
            "settings": self.settings,
            "lighting": self.lighting,
        }
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, self.path)

    def record_lighting(
        self,
        color: str,
        mode: str,
        kind: Optional[str],
        speed: int = DEFAULT_SPEED,
        brightness: int = DEFAULT_BRIGHTNESS,
        color2: Optional[str] = None,
    ) -> None:
        """Remember a lighting change.

        Applying to every device replaces all per-category overrides, so the
        restored result matches what the user sees now.
        """
        try:
            color = "#" + parse_color(color).as_hex()
        except ColorError:
            pass
        entry = {
            "color": color,
            "mode": mode,
            "speed": _percent(speed, DEFAULT_SPEED),
            "brightness": _percent(brightness, DEFAULT_BRIGHTNESS),
            "color2": _color_or_none(color2),
        }
        if kind is None:
            self.lighting = {SCOPE_ALL: entry}
        else:
            self.lighting[kind] = entry

    def ordered_lighting(self):
        """Yield ``(kind_or_None, entry)`` with ``all`` first.

        ``entry`` has ``color``, ``mode``, ``speed`` and ``brightness``.
        """
        if SCOPE_ALL in self.lighting:
            yield None, self.lighting[SCOPE_ALL]
        for scope, entry in sorted(self.lighting.items()):
            if scope != SCOPE_ALL:
                yield scope, entry
