"""Hardware backends for talking to OpenRGB.

Two backends are provided:

* :class:`SdkBackend` — the preferred path. Connects to a running
  ``openrgb --server`` instance via the ``openrgb-python`` SDK. Robust: devices
  are addressed by object, colors are set through a typed API, categories come
  from the SDK's own device-type enum, and errors are real exceptions instead
  of parsed stderr.
* :class:`CliBackend` — a fallback that shells out to the ``openrgb`` binary.
  Used when the SDK package or the server is unavailable.

Both implement :class:`Backend` so :class:`~rgb_controller.controller.RGBController`
does not care which one it got.
"""

from __future__ import annotations

import shlex
import shutil
import subprocess
from typing import Callable, List, NamedTuple, Optional, Protocol, Tuple, TypeVar

from rgb_controller.colors import Color
from rgb_controller.effects import needs_black_fallback, resolve_mode
from rgb_controller.errors import DeviceError, ServerUnavailableError

# Default OpenRGB SDK server endpoint.
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 6742

# How long (seconds) to wait for a single CLI invocation before giving up.
_CLI_TIMEOUT = 15

# Coarse device categories. "other" is the fallback bucket.
KIND_MEMORY = "memory"
KIND_MOTHERBOARD = "motherboard"
KIND_COOLER = "cooler"
KIND_GPU = "gpu"
KIND_KEYBOARD = "keyboard"
KIND_MOUSE = "mouse"
KIND_LEDSTRIP = "ledstrip"
KIND_OTHER = "other"

ALL_KINDS = (
    KIND_MEMORY,
    KIND_MOTHERBOARD,
    KIND_COOLER,
    KIND_GPU,
    KIND_KEYBOARD,
    KIND_MOUSE,
    KIND_LEDSTRIP,
    KIND_OTHER,
)

# Maps the OpenRGB SDK DeviceType enum *name* to our coarse category. This is
# the authoritative source when the SDK backend is in use — far more reliable
# than guessing from the device name. See openrgb.utils.DeviceType.
_SDK_TYPE_TO_KIND = {
    "DRAM": KIND_MEMORY,
    "MOTHERBOARD": KIND_MOTHERBOARD,
    "COOLER": KIND_COOLER,
    "GPU": KIND_GPU,
    "KEYBOARD": KIND_KEYBOARD,
    "MOUSE": KIND_MOUSE,
    "LEDSTRIP": KIND_LEDSTRIP,
}

# Name-substring fallbacks, used only when the device type is unknown/unavailable
# (e.g. the CLI backend, which has no type field). Order matters: GPU is checked
# before motherboard because Gigabyte GPUs carry "AORUS" in their name.
_NAME_KIND_RULES = (
    (KIND_GPU, ("rtx", "gtx", "radeon", "geforce", "graphics", "gpu")),
    (
        KIND_MEMORY,
        ("dram", "dimm", "vengeance", "trident", "fury", "ballistix", "ripjaws"),
    ),
    (KIND_COOLER, ("cooler", "aio", "liquid", "kraken", "hydro", "commander", "fan")),
    (KIND_KEYBOARD, ("keyboard",)),
    (KIND_MOUSE, ("mouse",)),
    (KIND_LEDSTRIP, ("led strip", "ledstrip", "argb", "d_led", "addressable")),
    (
        KIND_MOTHERBOARD,
        (
            "aorus",
            "motherboard",
            "mystic",
            "aura",
            "polychrome",
            "b550",
            "x570",
            "b650",
            "x670",
            "z790",
            "b760",
            "tomahawk",
            "tuf",
        ),
    ),
)

# Device categories whose linear zones are user-sized ARGB headers.
_RESIZABLE_KINDS = (KIND_MOTHERBOARD, KIND_LEDSTRIP, KIND_COOLER, KIND_OTHER)

# Effect modes whose color is driven by the device, not the user. Setting a
# solid color on these is a no-op in OpenRGB, so we must not report success.
# Matches OpenRGB's MODE_COLORS_NONE / MODE_COLORS_RANDOM (see RGBControllerAPI).
_COLORLESS_MODE_TOKENS = (
    "rainbow", "spectrum", "random", "off", "fire", "candle", "aurora", "ocean", "temperature",
)


def _scaled(color: Color, brightness: Optional[int]) -> Color:
    """Scale ``color`` by ``brightness`` percent (``None`` = unchanged)."""
    if brightness is None or brightness >= 100:
        return color
    factor = max(0, brightness) / 100
    return Color(
        round(color.red * factor), round(color.green * factor), round(color.blue * factor)
    )


_T = TypeVar("_T")

# OpenRGB mode flags (RGBController.h).
_FLAG_HAS_SPEED = 1 << 0
_FLAG_HAS_BRIGHTNESS = 1 << 4


def _map_range(percent: int, low: int, high: int) -> int:
    """Map 0-100 onto a device range; works for inverted ranges too."""
    return round(low + (high - low) * max(0, min(100, percent)) / 100)


class Zone(NamedTuple):
    """A lighting zone of a device.

    Attributes:
        name: Zone name, e.g. ``"D_LED1"``.
        leds: Current LED count, or ``None`` when the backend cannot tell.
        resizable: ``True`` for addressable (ARGB) headers whose LED count
            must be configured by the user.
    """

    name: str
    leds: Optional[int] = None
    resizable: bool = False


class Device(NamedTuple):
    """A detected RGB device, backend-agnostic.

    Attributes:
        index: Stable index used to address the device on its backend.
        name: Human-readable device name reported by OpenRGB.
        kind: Coarse device category, e.g. ``"memory"`` or ``"motherboard"``.
        modes: Mode names the device supports (empty if unknown).
        zones: The device's zones (empty if unknown).
    """

    index: int
    name: str
    kind: str
    modes: Tuple[str, ...] = ()
    zones: Tuple[Zone, ...] = ()

    def empty_argb_zones(self) -> List[int]:
        """Indexes of ARGB zones with no LEDs configured (they stay dark)."""
        return [
            i for i, zone in enumerate(self.zones) if zone.resizable and zone.leds == 0
        ]


def classify_by_name(name: str) -> str:
    """Guess a device category from its name (fallback heuristic).

    Prefer :data:`_SDK_TYPE_TO_KIND` (via the SDK's device type) when available;
    this is only used for the CLI backend, which reports no type.

    Args:
        name: The device name reported by OpenRGB.

    Returns:
        One of the ``KIND_*`` categories.
    """
    lowered = name.lower()
    for kind, tokens in _NAME_KIND_RULES:
        if any(token in lowered for token in tokens):
            return kind
    return KIND_OTHER


def mode_ignores_color(mode_name: str) -> bool:
    """Return True if ``mode_name`` drives its own color and ignores ours.

    Applying a solid color in such a mode is a silent no-op in OpenRGB, so the
    controller should not claim success for the requested color.

    Args:
        mode_name: The mode name, e.g. ``"Rainbow"`` or ``"Static"``.
    """
    lowered = mode_name.lower()
    return any(token in lowered for token in _COLORLESS_MODE_TOKENS)


class Backend(Protocol):
    """Common interface every hardware backend must implement."""

    def list_devices(self) -> List[Device]:
        """Return every RGB device the backend can see."""
        ...

    def set_color(
        self,
        device: Device,
        color: Color,
        mode: str,
        speed: Optional[int] = None,
        brightness: Optional[int] = None,
        color2: Optional[Color] = None,
    ) -> None:
        """Apply ``color``/``mode`` to a single ``device``.

        Args:
            speed: Effect speed 0-100, mapped to the device's range if it has one.
            brightness: 0-100; uses the device's brightness control when the
                mode has one, otherwise scales the color.
            color2: Optional second color for modes that take two colors.

        Raises:
            DeviceError: If the mode is unknown or the device rejects it.
            ServerUnavailableError: If the backend connection drops mid-operation.
        """
        ...

    def set_leds(self, device: Device, colors: List[Color]) -> None:
        """Write one color per LED (Direct mode), for software effects.

        Raises:
            DeviceError: If the backend cannot stream per-LED colors.
        """
        ...

    def resize_zone(self, device: Device, zone: int, size: int) -> None:
        """Set the LED count of a device zone (needed for ARGB headers).

        Raises:
            DeviceError: If the zone cannot be resized.
        """
        ...

    def close(self) -> None:
        """Release any resources held by the backend."""
        ...


class SdkBackend:
    """Backend backed by the ``openrgb-python`` SDK server connection."""

    def __init__(self, host: str = DEFAULT_HOST, port: int = DEFAULT_PORT) -> None:
        """Connect to the OpenRGB SDK server.

        Args:
            host: Server host.
            port: Server port.

        Raises:
            ServerUnavailableError: If the SDK is not installed or the server
                cannot be reached.
        """
        try:
            from openrgb import OpenRGBClient  # Imported lazily; optional dep.
        except ImportError as exc:
            raise ServerUnavailableError(
                "openrgb-python is not installed (pip install openrgb-python)"
            ) from exc
        self._client_class = OpenRGBClient
        self._host, self._port = host, port
        self._client = None
        self._connect()

    def _connect(self) -> None:
        """Open a fresh SDK connection."""
        try:
            # OpenRGBClient connects eagerly and raises OSError (incl.
            # ConnectionRefusedError) when the server is not reachable.
            self._client = self._client_class(
                self._host, self._port, name="rgb-linux-controller"
            )
        except (ConnectionError, OSError, TimeoutError) as exc:
            self._client = None
            raise ServerUnavailableError(
                f"Could not reach OpenRGB server at {self._host}:{self._port} "
                f"(is 'openrgb --server' running?): {exc}"
            ) from exc

    def _call(self, operation: Callable[[], _T]) -> _T:
        """Run an SDK operation, reconnecting once if the socket dropped.

        openrgb-python closes its socket for good on any slow reply (e.g.
        while the server is busy writing to SMBus memory). A new connection
        to the same server is cheap and keeps device indexes, so retry once.
        """
        try:
            if self._client is None:
                self._connect()
            return operation()
        except (ConnectionError, OSError) as first:
            try:
                self.close()
                self._connect()
                return operation()
            except (ConnectionError, OSError) as exc:
                raise ServerUnavailableError(
                    f"Lost OpenRGB server connection: {exc}"
                ) from first

    def __enter__(self) -> "SdkBackend":
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    def close(self) -> None:
        """Disconnect the SDK client socket (safe to call more than once)."""
        client = getattr(self, "_client", None)
        if client is not None:
            try:
                client.disconnect()
            except Exception:  # noqa: BLE001 - best-effort cleanup, never raise
                pass
            self._client = None

    def _sdk_kind(self, dev: object) -> str:
        """Derive our category from the SDK device's type, name as fallback."""
        device_type = getattr(dev, "type", None)
        type_name = getattr(device_type, "name", None)
        if type_name and type_name in _SDK_TYPE_TO_KIND:
            return _SDK_TYPE_TO_KIND[type_name]
        return classify_by_name(getattr(dev, "name", ""))

    def list_devices(self) -> List[Device]:
        """Return every device exposed by the SDK server."""
        sdk_devices = self._call(lambda: self._client.devices)
        devices: List[Device] = []
        for index, dev in enumerate(sdk_devices):
            kind = self._sdk_kind(dev)
            modes = tuple(m.name for m in getattr(dev, "modes", []))
            zones = tuple(self._sdk_zone(z, kind) for z in getattr(dev, "zones", []))
            devices.append(Device(index, dev.name, kind, modes, zones))
        return devices

    @staticmethod
    def _sdk_zone(zone: object, kind: str) -> Zone:
        """Convert an SDK zone.

        Linear zones on motherboards, LED strips and controllers are ARGB
        headers whose length depends on what is plugged in. Linear zones on
        memory, GPUs and peripherals are fixed by the hardware.
        """
        zone_type = getattr(getattr(zone, "type", None), "name", "")
        leds = len(getattr(zone, "leds", []) or [])
        resizable = zone_type == "LINEAR" and kind in _RESIZABLE_KINDS
        return Zone(getattr(zone, "name", ""), leds, resizable)

    @staticmethod
    def _resolve_mode(sdk_device: object, mode: str) -> str:
        """Return the device's actual mode name matching ``mode``.

        Args:
            sdk_device: The SDK device object.
            mode: Requested mode name (case-insensitive).

        Returns:
            The device's canonical mode name.

        Raises:
            DeviceError: If the device has no such mode, listing what it does
                support so the user can pick a valid one.
        """
        available = [m.name for m in sdk_device.modes]
        resolved = resolve_mode(mode, available)
        if resolved is not None:
            return resolved
        raise DeviceError(
            f"Mode '{mode}' not supported by '{sdk_device.name}'. "
            f"Available: {', '.join(available)}"
        )

    def set_color(
        self,
        device: Device,
        color: Color,
        mode: str,
        speed: Optional[int] = None,
        brightness: Optional[int] = None,
        color2: Optional[Color] = None,
    ) -> None:
        """Set ``color``/``mode`` on ``device`` through the SDK.

        ``mode`` may be a generic effect (``"static"``, ``"breathing"``...) or
        a device mode name; see :mod:`rgb_controller.effects`. The color is
        written where the mode reads it: per-LED colors for ``Direct``-style
        modes, the mode's own color list for hardware effects such as
        ``Breathing`` (otherwise the device would ignore it), and nowhere for
        modes that generate their own colors (``Rainbow``).
        """
        return self._call(
            lambda: self._set_color(device, color, mode, speed, brightness, color2)
        )

    def _set_color(
        self,
        device: Device,
        color: Color,
        mode: str,
        speed: Optional[int],
        brightness: Optional[int],
        color2: Optional[Color],
    ) -> None:
        from openrgb.utils import RGBColor

        try:
            sdk_device = self._client.devices[device.index]
        except IndexError as exc:
            raise DeviceError(f"Device index {device.index} no longer exists") from exc

        available = [m.name for m in sdk_device.modes]
        if needs_black_fallback(mode, available):
            mode, color = "static", Color(0, 0, 0)
        resolved_mode = self._resolve_mode(sdk_device, mode)
        mode_obj = next(m for m in sdk_device.modes if m.name == resolved_mode)
        color_mode = getattr(getattr(mode_obj, "color_mode", None), "name", "PER_LED")
        # Per-LED modes: scale the colors ourselves. Some controllers (e.g.
        # Gigabyte RGB Fusion 2) advertise a brightness for Direct but ignore it.
        hw_brightness = brightness if color_mode != "PER_LED" else None
        tuned = self._tune_mode(mode_obj, speed, hw_brightness)
        if brightness is not None and (
            color_mode == "PER_LED" or not self._supports(mode_obj, "brightness")
        ):
            color = _scaled(color, brightness)
            color2 = _scaled(color2, brightness) if color2 is not None else None
        rgb = RGBColor(color.red, color.green, color.blue)
        try:
            if color_mode == "MODE_SPECIFIC" and not mode_ignores_color(resolved_mode):
                count = max(int(getattr(mode_obj, "colors_min", 1) or 1), 1)
                colors = [rgb] * count
                if count >= 2 and color2 is not None:
                    colors[1] = RGBColor(color2.red, color2.green, color2.blue)
                mode_obj.colors = colors
                sdk_device.set_mode(mode_obj)
            else:
                sdk_device.set_mode(mode_obj if tuned else resolved_mode)
                if color_mode != "NONE" and not mode_ignores_color(resolved_mode):
                    sdk_device.set_color(rgb)
        except ValueError as exc:
            raise DeviceError(f"'{device.name}' rejected mode '{mode}': {exc}") from exc

    @staticmethod
    def _supports(mode_obj: object, attr: str) -> bool:
        """True if the mode really has ``attr`` (flag set and a usable range)."""
        flag = _FLAG_HAS_SPEED if attr == "speed" else _FLAG_HAS_BRIGHTNESS
        flags = getattr(mode_obj, "flags", None)
        if isinstance(flags, int) and not flags & flag:
            return False
        low = getattr(mode_obj, f"{attr}_min", None)
        high = getattr(mode_obj, f"{attr}_max", None)
        return isinstance(low, int) and isinstance(high, int) and low != high

    def _tune_mode(
        self, mode_obj: object, speed: Optional[int], brightness: Optional[int]
    ) -> bool:
        """Set speed/brightness on the mode object when it supports them."""
        tuned = False
        for attr, value in (("speed", speed), ("brightness", brightness)):
            if value is not None and self._supports(mode_obj, attr):
                low = getattr(mode_obj, f"{attr}_min")
                high = getattr(mode_obj, f"{attr}_max")
                setattr(mode_obj, attr, _map_range(value, low, high))
                tuned = True
        return tuned

    def set_leds(self, device: Device, colors: List[Color]) -> None:
        """Stream one color per LED in Direct mode (software effects)."""
        self._call(lambda: self._set_leds(device, colors))

    def _set_leds(self, device: Device, colors: List[Color]) -> None:
        from openrgb.utils import RGBColor

        try:
            sdk_device = self._client.devices[device.index]
        except IndexError as exc:
            raise DeviceError(f"Device index {device.index} no longer exists") from exc
        current = sdk_device.modes[sdk_device.active_mode].name
        if current != "Direct":
            direct = self._resolve_mode(sdk_device, "Direct")
            sdk_device.set_mode(direct)
            sdk_device.active_mode = next(
                i for i, m in enumerate(sdk_device.modes) if m.name == direct
            )
        sdk_device.set_colors([RGBColor(c.red, c.green, c.blue) for c in colors], fast=True)

    def resize_zone(self, device: Device, zone: int, size: int) -> None:
        """Resize a device zone to ``size`` LEDs (for ARGB headers)."""
        def operation() -> None:
            try:
                self._client.devices[device.index].zones[zone].resize(size)
            except IndexError as exc:
                raise DeviceError(f"Device {device.index} has no zone {zone}") from exc

        try:
            self._call(operation)
        except (DeviceError, ServerUnavailableError):
            raise
        except Exception as exc:  # noqa: BLE001
            raise DeviceError(
                f"Failed to resize zone {zone} on '{device.name}': {exc}"
            ) from exc


class CliBackend:
    """Fallback backend that shells out to the ``openrgb`` binary."""

    def __init__(self, binary: str = "openrgb") -> None:
        """Locate the ``openrgb`` binary.

        Args:
            binary: Name or path of the OpenRGB executable.

        Raises:
            ServerUnavailableError: If the binary is not on ``PATH``.
        """
        resolved = shutil.which(binary)
        if resolved is None:
            raise ServerUnavailableError(
                f"'{binary}' binary not found on PATH; install OpenRGB or start "
                "its SDK server."
            )
        self._binary = resolved

    def close(self) -> None:
        """No persistent resources to release for the CLI backend."""

    def _run(self, args: List[str]) -> "subprocess.CompletedProcess[str]":
        """Run the OpenRGB binary with ``args`` and captured output.

        Raises:
            ServerUnavailableError: If the binary hangs past the timeout.
        """
        try:
            return subprocess.run(
                [self._binary, *args],
                capture_output=True,
                text=True,
                timeout=_CLI_TIMEOUT,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise ServerUnavailableError(
                f"openrgb timed out after {_CLI_TIMEOUT}s: {' '.join(args)}"
            ) from exc

    def list_devices(self) -> List[Device]:
        """Parse ``openrgb --list-devices`` into :class:`Device` objects."""
        result = self._run(["--list-devices"])
        if result.returncode != 0:
            raise ServerUnavailableError(
                f"openrgb --list-devices failed: {result.stderr.strip()}"
            )
        return self._parse_device_list(result.stdout)

    @staticmethod
    def _parse_device_list(output: str) -> List[Device]:
        """Extract devices from ``--list-devices`` text output.

        OpenRGB prints one device per numbered line, e.g. ``0: B550M AORUS``,
        followed by indented detail lines. ``Modes:`` and ``Zones:`` details
        are parsed (the active mode is shown in brackets); everything else is
        ignored. The CLI carries no device type, so category comes from the
        name heuristic.
        """
        devices: List[Device] = []
        for line in output.splitlines():
            stripped = line.strip()
            if line[:1].isspace():
                # Detail line: attach modes/zones to the last device.
                if devices and ":" in stripped:
                    key, _, rest = stripped.partition(":")
                    if key in ("Modes", "Zones"):
                        try:
                            names = tuple(
                                n.strip("[]") for n in shlex.split(rest.strip())
                            )
                        except ValueError:
                            names = tuple(rest.split())
                        last = devices[-1]
                        if key == "Modes":
                            devices[-1] = last._replace(modes=names)
                        else:
                            devices[-1] = last._replace(
                                zones=tuple(Zone(n) for n in names)
                            )
                continue
            if not stripped or ":" not in stripped:
                continue
            prefix, _, rest = stripped.partition(":")
            name = rest.strip()
            if prefix.isdigit() and name:
                index = int(prefix)
                devices.append(Device(index, name, classify_by_name(name)))
        return devices

    def set_color(
        self,
        device: Device,
        color: Color,
        mode: str,
        speed: Optional[int] = None,
        brightness: Optional[int] = None,
        color2: Optional[Color] = None,
    ) -> None:
        """Apply color/mode to ``device`` via a binary invocation."""
        color = _scaled(color, brightness)
        if device.modes:
            if needs_black_fallback(mode, device.modes):
                mode, color = "static", Color(0, 0, 0)
            resolved = resolve_mode(mode, device.modes)
            if resolved is None:
                raise DeviceError(
                    f"Mode '{mode}' not supported by '{device.name}'. "
                    f"Available: {', '.join(device.modes)}"
                )
            mode = resolved
        result = self._run(
            [
                "--device",
                str(device.index),
                "--mode",
                mode,
                "--color",
                color.as_hex(),
            ]
        )
        if result.returncode != 0:
            raise DeviceError(
                f"Failed to set color on '{device.name}': {result.stderr.strip()}"
            )

    def set_leds(self, device: Device, colors: List[Color]) -> None:
        """Not available: streaming needs the SDK server."""
        raise DeviceError(
            "Animated effects need the OpenRGB server (systemctl start openrgb)"
        )

    def resize_zone(self, device: Device, zone: int, size: int) -> None:
        """Resize a device zone via ``openrgb --zone N --size M``."""
        result = self._run(
            [
                "--device",
                str(device.index),
                "--zone",
                str(zone),
                "--size",
                str(size),
            ]
        )
        if result.returncode != 0:
            raise DeviceError(
                f"Failed to resize zone {zone} on '{device.name}': "
                f"{result.stderr.strip()}"
            )


def create_backend(
    prefer_sdk: bool = True,
    host: str = DEFAULT_HOST,
    port: int = DEFAULT_PORT,
) -> Backend:
    """Return the best available backend.

    Tries the SDK first (unless ``prefer_sdk`` is ``False``) and falls back to
    the CLI binary. This keeps the tool working both for users running the
    OpenRGB server as a service and for those who only have the binary.

    Args:
        prefer_sdk: Whether to attempt the SDK backend before the CLI.
        host: SDK server host.
        port: SDK server port.

    Returns:
        A ready-to-use :class:`Backend`.

    Raises:
        ServerUnavailableError: If no backend can be constructed.
    """
    errors: List[str] = []

    if prefer_sdk:
        try:
            return SdkBackend(host, port)
        except ServerUnavailableError as exc:
            errors.append(f"SDK: {exc}")

    try:
        return CliBackend()
    except ServerUnavailableError as exc:
        errors.append(f"CLI: {exc}")

    raise ServerUnavailableError(
        "No RGB backend available. Tried:\n  " + "\n  ".join(errors)
    )
