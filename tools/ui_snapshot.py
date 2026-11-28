#!/usr/bin/env python3
"""Render the app interface offscreen with your real devices (visual QA).

Usage:
    tools/ui_snapshot.py OUT.png [lighting|color|devices] [WIDTH HEIGHT]

The page goes through the same message handlers as the real window, so a
broken Python <-> JS handshake shows up as an empty screenshot. Messages the
page sends (including JavaScript errors) are printed.

Set ``RGB_CONTROLLER_THEME=dark|light`` to force a theme and
``XDG_CONFIG_HOME`` to render a different saved lighting state.
"""

import os
import sys
from pathlib import Path

# Offscreen rendering has no GL context.
os.environ.setdefault("WEBKIT_DISABLE_COMPOSITING_MODE", "1")
os.environ.setdefault("WEBKIT_DISABLE_DMABUF_RENDERER", "1")
os.environ.setdefault("GDK_DEBUG", "gl-disable")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import gi  # noqa: E402

gi.require_version("Gtk", "3.0")
gi.require_version("WebKit2", "4.1")
from gi.repository import GLib, Gtk, WebKit2  # noqa: E402

from rgb_controller import window as W  # noqa: E402
from rgb_controller.controller import RGBController  # noqa: E402
from rgb_controller.lighting import LightingManager  # noqa: E402
from rgb_controller.state import LightingState  # noqa: E402

out = sys.argv[1]
page = sys.argv[2] if len(sys.argv) > 2 else "lighting"
width, height = (int(sys.argv[3]), int(sys.argv[4])) if len(sys.argv) > 4 else (1240, 800)

manager = LightingManager(RGBController(), LightingState.load())
offscreen = Gtk.OffscreenWindow()
offscreen.set_default_size(width, height)
content = WebKit2.UserContentManager()
content.register_script_message_handler("rgb")
view = WebKit2.WebView.new_with_user_content_manager(content)
settings = view.get_settings()
settings.set_enable_write_console_messages_to_stdout(True)
settings.set_hardware_acceleration_policy(WebKit2.HardwareAccelerationPolicy.NEVER)
view.set_size_request(width, height)
offscreen.add(view)
offscreen.show_all()
messages = []


class Harness:
    """Runs the real MainWindow message handlers against the offscreen view."""

    on_message = W.MainWindow.on_message
    push_state = W.MainWindow.push_state
    toast = W.MainWindow.toast
    _js = W.MainWindow._js
    _apply = W.MainWindow._apply
    _resize = W.MainWindow._resize
    _identify = W.MainWindow._identify

    def __init__(self):
        self.view, self.manager, self._ready = view, manager, False
        self._on_saved = lambda: None
        self._openrgb_version = W.openrgb_version()
        self._identify_timer = None


harness = Harness()
content.connect("script-message-received::rgb", harness.on_message)
content.connect(
    "script-message-received::rgb",
    lambda _m, msg: messages.append(msg.get_js_value().to_string()),
)


def run_js(script):
    view.evaluate_javascript(script, -1, None, None, None, None, None)
    return False


def snapshot():
    def done(source, result):
        source.get_snapshot_finish(result).write_to_png(out)
        print("messages from UI:", messages)
        Gtk.main_quit()

    view.get_snapshot(WebKit2.SnapshotRegion.VISIBLE, WebKit2.SnapshotOptions.NONE, None, done)
    return False


def on_load(_view, event):
    if event != WebKit2.LoadEvent.FINISHED:
        return
    if page == "color":
        script = 'document.getElementById("edit-color").click()'
    else:
        script = f'document.querySelector(\'.nav[data-page="{page}"]\').click()'
    GLib.timeout_add(600, run_js, script)
    GLib.timeout_add(1800, snapshot)


view.connect("load-changed", on_load)
view.load_uri((W.UI_DIR / "index.html").as_uri())
GLib.timeout_add_seconds(20, Gtk.main_quit)
Gtk.main()
