"""RGB Controller desktop app: tray icon + main window + effect engine.

One long-running process (started at login) that:

* waits for the OpenRGB server and restores the saved lighting;
* streams animated software effects to ARGB devices ~30 times per second;
* offers quick actions in the tray menu and the full window on demand;
* follows changes made with the ``rgb-controller`` CLI.

Requires GTK 3 and AyatanaAppIndicator (system packages ``python3-gi``,
``gir1.2-gtk-3.0`` and ``gir1.2-ayatanaappindicator3-0.1``).
"""

from __future__ import annotations

import fcntl
import os
import sys
from typing import Optional

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("AyatanaAppIndicator3", "0.1")
from gi.repository import AyatanaAppIndicator3 as AppIndicator  # noqa: E402
from gi.repository import Gio, GLib, Gtk  # noqa: E402

from rgb_controller import __version__  # noqa: E402
from rgb_controller.controller import RGBController  # noqa: E402
from rgb_controller.effects import EFFECT_OFF, EFFECT_STATIC, effect_of  # noqa: E402
from rgb_controller.engine import FRAME_INTERVAL_MS  # noqa: E402
from rgb_controller.errors import ControllerError  # noqa: E402
from rgb_controller.i18n import pick, tr  # noqa: E402
from rgb_controller.lighting import LightingManager  # noqa: E402
from rgb_controller.state import SCOPE_ALL, LightingState  # noqa: E402
from rgb_controller.window import MainWindow  # noqa: E402

APP_ID = "rgb-linux-controller"
REPO_URL = "https://github.com/philling-dev/rgb-linux-controller"
CONNECT_RETRY_SECONDS = 3
CONNECT_MAX_ATTEMPTS = 40  # ~2 minutes: the server may still be detecting at boot

EFFECTS = [
    ("static", ("Static", "Estático")),
    ("breathing", ("Breathing", "Respirar")),
    ("rainbow", ("Rainbow wave", "Onda arco-íris")),
    ("spectrum", ("Color cycle", "Ciclo de cores")),
    ("wave", ("Color wave", "Onda de cor")),
    ("comet", ("Comet", "Cometa")),
    ("flashing", ("Flashing", "Piscar")),
]

QUICK_COLORS = [
    ("#FF0000", ("Red", "Vermelho")),
    ("#00FF00", ("Green", "Verde")),
    ("#0000FF", ("Blue", "Azul")),
    ("#00FFFF", ("Cyan", "Ciano")),
    ("#8000FF", ("Purple", "Roxo")),
    ("#FF00FF", ("Pink", "Rosa")),
    ("#FF6500", ("Orange", "Laranja")),
    ("#FFFFFF", ("White", "Branco")),
]


class App:
    def __init__(self, open_window: bool = False) -> None:
        self.manager: Optional[LightingManager] = None
        self.window: Optional[MainWindow] = None
        self.status = tr("connecting")
        self.attempts = 0
        self.building = False
        self.open_on_connect = open_window
        self._own_save_mtime = 0.0

        self.ind = AppIndicator.Indicator.new(
            APP_ID, "rgb-linux-controller", AppIndicator.IndicatorCategory.HARDWARE
        )
        self.ind.set_status(AppIndicator.IndicatorStatus.ACTIVE)
        self.ind.set_title(tr("title"))
        self.build_menu()

        state_path = LightingState().path
        state_path.parent.mkdir(parents=True, exist_ok=True)
        self.monitor = Gio.File.new_for_path(str(state_path)).monitor_file(
            Gio.FileMonitorFlags.NONE, None
        )
        self.monitor.connect("changed", self.on_state_file_changed)

        GLib.idle_add(self.try_connect)
        GLib.timeout_add(FRAME_INTERVAL_MS, self.on_frame)

    # -- connection
    def try_connect(self) -> bool:
        self.attempts += 1
        try:
            controller = RGBController()
            if not controller.devices:
                controller.close()
                raise ControllerError("no devices yet")
        except ControllerError:
            if self.attempts < CONNECT_MAX_ATTEMPTS:
                GLib.timeout_add_seconds(CONNECT_RETRY_SECONDS, self.try_connect)
                self.status = tr("connecting")
            else:
                self.status = tr("no_server")
            self.build_menu()
            return False

        self.manager = LightingManager(controller, LightingState.load())
        self.status = tr("devices").format(n=len(controller.devices))
        try:
            self.manager.restore()
        except ControllerError:
            pass
        self.build_menu()
        if self.window is not None:
            self.window.manager = self.manager  # keep the window open
            self.window.push_state()
        if self.open_on_connect:
            self.open_on_connect = False
            self.show_window()
        return False

    def reconnect(self, *_a) -> None:
        if self.manager is not None:
            self.manager.engine.clear()
            self.manager.controller.close()
        self.manager = None
        self.attempts = 0
        self.status = tr("connecting")
        self.build_menu()
        GLib.idle_add(self.try_connect)

    # -- main loop hooks
    def on_frame(self) -> bool:
        if self.manager is not None:
            try:
                if self.manager.engine.active:
                    for error in self.manager.tick():
                        print(f"[engine] {error}", file=sys.stderr)
            except ControllerError as exc:
                print(f"[engine] reconnecting: {exc}", file=sys.stderr)
                self.reconnect()
        return True

    def on_state_file_changed(self, _monitor, _file, _other, event) -> None:
        """Follow changes made by the CLI (ignore our own saves)."""
        if event != Gio.FileMonitorEvent.CHANGES_DONE_HINT or self.manager is None:
            return
        try:
            mtime = os.path.getmtime(self.manager.state.path)
        except OSError:
            return
        if abs(mtime - self._own_save_mtime) < 0.5:
            return
        self.manager.reload_state()
        self.manager.restore_lighting()
        if self.window is not None:
            self.window.push_state()
        self.build_menu()

    def remember_save(self) -> None:
        try:
            self._own_save_mtime = os.path.getmtime(self.manager.state.path)
        except (OSError, AttributeError):
            pass

    # -- actions
    def show_window(self, *_a) -> None:
        if self.manager is None:
            self.open_on_connect = True
            return
        if self.window is None:
            self.window = MainWindow(self.manager, self.on_window_saved)
            self.window.connect("delete-event", self.on_window_close)
        else:
            self.window.push_state()
        self.window.show_all()
        self.window.present()

    def on_window_saved(self) -> None:
        self.remember_save()
        self.build_menu()

    def on_window_close(self, window, _event) -> bool:
        window.hide()  # keep running: effects need this process
        self.remember_save()
        return True

    def quick_apply(self, color: Optional[str] = None, effect: Optional[str] = None) -> None:
        if self.building or self.manager is None:
            return
        entry = self.manager.entry_for(SCOPE_ALL)
        color = color or entry["color"]
        effect = effect or entry["mode"]
        if color and effect_of(effect) in (EFFECT_OFF,):
            effect = EFFECT_STATIC
        errors = self.manager.apply(
            SCOPE_ALL, color, effect, entry.get("speed", 50), entry.get("brightness", 100)
        )
        self.remember_save()
        if errors:
            self.error("\n".join(errors))
        if self.window is not None:
            self.window.push_state()
        self.build_menu()

    def lights_off(self, *_a) -> None:
        if self.manager is None:
            return
        entry = self.manager.entry_for(SCOPE_ALL)
        self.manager.apply(SCOPE_ALL, entry["color"], EFFECT_OFF)
        self.remember_save()
        if self.window is not None:
            self.window.push_state()
        self.build_menu()

    def error(self, detail: str) -> None:
        dialog = Gtk.MessageDialog(
            message_type=Gtk.MessageType.WARNING, buttons=Gtk.ButtonsType.OK, text=tr("error")
        )
        dialog.format_secondary_text(detail)
        dialog.run()
        dialog.destroy()

    def about(self, *_a) -> None:
        dialog = Gtk.AboutDialog()
        dialog.set_program_name(tr("title"))
        dialog.set_version(__version__)
        dialog.set_logo_icon_name("rgb-linux-controller")
        dialog.set_comments(tr("about_text"))
        dialog.set_website(REPO_URL)
        dialog.set_license_type(Gtk.License.MIT_X11)
        dialog.set_authors(["philling-dev", "Built on OpenRGB — https://openrgb.org"])
        dialog.run()
        dialog.destroy()

    def quit(self, *_a) -> None:
        if self.manager is not None:
            self.manager.engine.clear()
            self.manager.controller.close()
        Gtk.main_quit()

    # -- tray menu
    def _item(self, menu, label, callback, sensitive=True) -> Gtk.MenuItem:
        item = Gtk.MenuItem(label=label)
        item.connect("activate", callback)
        item.set_sensitive(sensitive)
        menu.append(item)
        return item

    def build_menu(self) -> None:
        self.building = True
        menu = Gtk.Menu()
        open_item = self._item(menu, tr("open"), self.show_window)
        status = Gtk.MenuItem(label=self.status)
        status.set_sensitive(False)
        menu.append(status)
        menu.append(Gtk.SeparatorMenuItem())

        if self.manager is not None:
            entry = self.manager.entry_for(SCOPE_ALL)
            current = effect_of(entry["mode"]) or EFFECT_STATIC

            effect_item = Gtk.MenuItem(label=tr("effect"))
            effect_menu = Gtk.Menu()
            group = None
            for key, names in EFFECTS:
                radio = Gtk.RadioMenuItem.new_with_label_from_widget(group, pick(names))
                group = radio
                radio.set_active(key == current)
                radio.connect("toggled", lambda w, k=key: w.get_active() and self.quick_apply(effect=k))
                effect_menu.append(radio)
            effect_item.set_submenu(effect_menu)
            menu.append(effect_item)

            color_item = Gtk.MenuItem(label=tr("color"))
            color_menu = Gtk.Menu()
            for hexcolor, names in QUICK_COLORS:
                item = Gtk.MenuItem(label=pick(names))
                item.connect("activate", lambda _w, c=hexcolor: self.quick_apply(color=c))
                color_menu.append(item)
            color_item.set_submenu(color_menu)
            menu.append(color_item)

            if current == EFFECT_OFF:
                self._item(menu, tr("lights_on"), lambda *_a: self.quick_apply(effect=EFFECT_STATIC))
            else:
                self._item(menu, tr("lights_off"), self.lights_off)
            menu.append(Gtk.SeparatorMenuItem())

        self._item(menu, tr("rescan"), self.reconnect)
        self._item(menu, tr("about"), self.about)
        self._item(menu, tr("quit"), self.quit)
        menu.show_all()
        self.ind.set_menu(menu)
        # Middle-click on the icon opens the window.
        self.ind.set_secondary_activate_target(open_item)
        self.building = False


def main() -> int:
    """Entry point for ``rgb-controller-tray``.

    ``--open`` shows the window right away (used by the app menu entry); if
    the app is already running, a second launch just exits.
    """
    open_window = "--open" in sys.argv[1:]
    lock_path = os.path.join(GLib.get_user_runtime_dir(), f"{APP_ID}-tray.lock")
    lock = open(lock_path, "w")  # noqa: SIM115 - held for the process lifetime
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        # Already running: if asked to, tell it to open its window.
        if open_window:
            flag = os.path.join(GLib.get_user_runtime_dir(), f"{APP_ID}-open")
            open(flag, "w").close()
        return 0
    GLib.set_prgname(APP_ID)
    app = App(open_window=open_window)

    flag = os.path.join(GLib.get_user_runtime_dir(), f"{APP_ID}-open")

    def check_open_request() -> bool:
        if os.path.exists(flag):
            os.remove(flag)
            app.show_window()
        return True

    GLib.timeout_add(500, check_open_request)
    Gtk.main()
    return 0


if __name__ == "__main__":
    sys.exit(main())
