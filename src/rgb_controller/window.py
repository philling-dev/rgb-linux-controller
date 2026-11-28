"""Main window: a WebKitGTK view hosting the HTML/CSS/Canvas interface.

The UI (``rgb_controller/ui``) is a local page with no network access. It
talks to Python through a WebKit script message handler:

* JS → Python: ``window.webkit.messageHandlers.rgb.postMessage(json)``
  with ``cmd`` = ``ready`` | ``apply`` | ``resize`` | ``fans`` | ``log``.
* Python → JS: ``window.rgbUpdate(state)`` with devices and saved lighting,
  and ``window.rgbToast(message)`` for warnings.

The page renders previews itself with the same math as the effect engine,
so Python never has to stream frames to the UI.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Callable, Optional

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("WebKit2", "4.1")
from gi.repository import Gdk, Gio, GLib, Gtk, WebKit2  # noqa: E402

from rgb_controller import __version__  # noqa: E402
from rgb_controller.colors import parse_color  # noqa: E402
from rgb_controller.errors import ColorError, ControllerError  # noqa: E402
from rgb_controller.i18n import PT, tr  # noqa: E402
from rgb_controller.lighting import LightingManager  # noqa: E402

UI_DIR = Path(__file__).resolve().parent / "ui"
IDENTIFY_SECONDS = 10


def system_theme() -> str:
    """``"dark"`` or ``"light"``, following the GNOME/GTK preference.

    ``RGB_CONTROLLER_THEME=dark|light`` overrides it (used for screenshots).
    """
    forced = os.environ.get("RGB_CONTROLLER_THEME")
    if forced in ("dark", "light"):
        return forced
    try:
        source = Gio.SettingsSchemaSource.get_default()
        if source and source.lookup("org.gnome.desktop.interface", True):
            settings = Gio.Settings.new("org.gnome.desktop.interface")
            if "color-scheme" in settings.list_keys():
                return "dark" if settings.get_string("color-scheme") == "prefer-dark" else "light"
            if "dark" in settings.get_string("gtk-theme").lower():
                return "dark"
    except GLib.Error:
        pass
    return "light"


def openrgb_version() -> str:
    """Installed OpenRGB version, e.g. ``"1.1"`` (empty if unknown)."""
    binary = shutil.which("openrgb")
    if not binary:
        return ""
    try:
        out = subprocess.run([binary, "--version"], capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""
    for line in out.splitlines():
        if "Version:" in line:
            return line.split("Version:", 1)[1].strip()
    return ""


EFFECT_KEYS = {
    "static", "breathing", "rainbow", "spectrum", "wave", "comet", "flashing", "gradient",
    "marquee", "scanner", "rain", "twinkle", "strobe", "heartbeat", "rainbow_breathing",
    "fire", "candle", "aurora", "ocean", "temperature", "off",
}


class MainWindow(Gtk.Window):
    def __init__(self, manager: LightingManager, on_saved: Callable[[], None]) -> None:
        super().__init__(title=tr("title"))
        self.manager = manager
        self._on_saved = on_saved
        self._ready = False
        self._identify_timer: Optional[int] = None
        self._openrgb_version = openrgb_version()
        self.set_default_size(*self._fit_size(1280, 800))
        self.set_icon_name("rgb-linux-controller")
        try:
            self._theme_settings = Gio.Settings.new("org.gnome.desktop.interface")
            self._theme_settings.connect("changed", lambda *_a: self.push_state())
        except (TypeError, GLib.Error):
            self._theme_settings = None

        content = WebKit2.UserContentManager()
        content.register_script_message_handler("rgb")
        content.connect("script-message-received::rgb", self.on_message)
        self.view = WebKit2.WebView.new_with_user_content_manager(content)
        web_settings = self.view.get_settings()
        web_settings.set_enable_developer_extras("--debug" in sys.argv)
        web_settings.set_allow_file_access_from_file_urls(True)
        self.view.connect("context-menu", lambda *_a: True)  # no "Reload/Inspect" menu
        self.view.connect("decide-policy", self.on_policy)
        bg = Gdk.RGBA()
        bg.parse("#121212" if system_theme() == "dark" else "#F4F3EF")
        self.view.set_background_color(bg)
        self.view.load_uri((UI_DIR / "index.html").as_uri())
        self.add(self.view)
        GLib.timeout_add_seconds(2, self._push_temperature)

    def _push_temperature(self) -> bool:
        """Keep the "temperature" effect preview in sync with the CPU."""
        if self._ready and self.get_visible() and self.manager is not None:
            temp = self.manager.cpu_temp
            self._js(f"window.rgbTemp({json.dumps(temp)})")
        return True

    @staticmethod
    def _fit_size(width: int, height: int) -> tuple:
        """Default size, shrunk to 92% of the monitor work area if needed."""
        display = Gdk.Display.get_default()
        monitor = display.get_primary_monitor() or display.get_monitor(0) if display else None
        if monitor is None:
            return width, height
        area = monitor.get_workarea()
        return min(width, int(area.width * 0.92)), min(height, int(area.height * 0.92))

    # -- Python -> JS
    def push_state(self) -> bool:
        """Send devices and saved lighting to the page."""
        if not self._ready:
            return False
        m = self.manager
        state = {
            "lang": "pt" if PT else "en",
            "version": __version__,
            "openrgb": self._openrgb_version,
            "theme": system_theme(),
            "connected": True,
            "kinds": m.kinds(),
            "devices": [
                {
                    "index": d.index,
                    "name": d.name,
                    "kind": d.kind,
                    "modes": list(d.modes),
                    "zones": [
                        {"name": z.name, "leds": z.leds or 0, "resizable": z.resizable}
                        for z in d.zones
                    ],
                }
                for d in m.devices
            ],
            "lighting": m.state.lighting,
            "fanCounts": m.state.fan_counts,
            "cpuTemp": m.cpu_temp,
            "settings": m.state.settings,
        }
        self._js(f"window.rgbUpdate({json.dumps(state)})")
        return False

    def toast(self, message: str) -> None:
        print(f"[ui-warning] {message}", file=sys.stderr)
        self._js(f"window.rgbToast({json.dumps(message)})")

    def _js(self, script: str) -> None:
        self.view.evaluate_javascript(script, -1, None, None, None, None, None)

    # -- JS -> Python
    def on_message(self, _manager, message) -> None:
        try:
            # WebKit2GTK 4.1 hands over a JavascriptResult; the page posts a
            # JSON string.
            value = message.get_js_value() if hasattr(message, "get_js_value") else message
            data = json.loads(value.to_string())
        except (ValueError, AttributeError, TypeError):
            return
        if not isinstance(data, dict):
            return
        cmd = data.get("cmd")
        if self.manager is None:
            return
        try:
            if cmd == "ready":
                self._ready = True
                self.push_state()
            elif cmd == "apply":
                self._apply(data)
            elif cmd == "resize":
                self._resize(data)
            elif cmd == "fans":
                key = str(data.get("key", ""))
                count = int(data.get("count", 0))
                if key and 0 <= count <= 64:
                    self.manager.state.fan_counts[key] = count
                    self.manager.save()
                    self._on_saved()
            elif cmd == "sync":
                self.manager.set_sync(bool(data.get("enabled", True)))
                self._on_saved()
            elif cmd == "identify":
                self._identify()
            elif cmd == "log":
                print(f"[ui] {data.get('msg')}", file=sys.stderr)
        except (ControllerError, ValueError, TypeError) as exc:
            self.toast(str(exc))

    def _apply(self, data: dict) -> None:
        scope = str(data.get("scope", "all"))
        if scope != "all" and scope not in self.manager.kinds():
            return
        effect = str(data.get("mode", "static"))
        if effect not in EFFECT_KEYS:
            return
        color = str(data.get("color", "#FFFFFF"))
        try:
            parse_color(color)
        except ColorError:
            return
        speed = _clamp(data.get("speed", 50))
        brightness = _clamp(data.get("brightness", 100))
        color2 = data.get("color2")
        if color2 is not None:
            try:
                parse_color(str(color2))
                color2 = str(color2)
            except ColorError:
                color2 = None
        errors = self.manager.apply(scope, color, effect, speed, brightness, color2=color2)
        self._on_saved()
        if errors:
            self.toast(tr("error") + "\n" + "\n".join(dict.fromkeys(errors)))

    def _resize(self, data: dict) -> None:
        name = str(data.get("device", ""))
        zone = str(data.get("zone", ""))
        size = int(data.get("size", 0))
        if not 0 <= size <= 300:
            return
        for device in self.manager.devices:
            if device.name == name and any(z.name == zone and z.resizable for z in device.zones):
                self.manager.resize_zone(device, zone, size)
                self._on_saved()
                GLib.idle_add(self.push_state)
                return

    def _identify(self) -> None:
        """Light each zone in its own color for a few seconds, then restore."""
        legend = self.manager.identify()
        self._js(f"window.rgbIdentify({json.dumps(legend)}, {IDENTIFY_SECONDS})")
        if self._identify_timer is not None:
            GLib.source_remove(self._identify_timer)

        def done() -> bool:
            self._identify_timer = None
            if self.manager is not None:
                self.manager.restore_lighting()
            self._js("window.rgbIdentify(null, 0)")
            return False

        self._identify_timer = GLib.timeout_add_seconds(IDENTIFY_SECONDS, done)

    def on_policy(self, _view, decision, decision_type) -> bool:
        """Never navigate away from the local UI."""
        if decision_type == WebKit2.PolicyDecisionType.NAVIGATION_ACTION:
            uri = decision.get_navigation_action().get_request().get_uri()
            if not uri.startswith(UI_DIR.as_uri()):
                decision.ignore()
                return True
        return False


def _clamp(value: object) -> int:
    try:
        return max(0, min(100, int(value)))
    except (TypeError, ValueError):
        return 50
