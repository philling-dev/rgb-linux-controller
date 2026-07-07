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

import shutil
import subprocess
from typing import List, NamedTuple, Protocol

from rgb_controller.colors import Color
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

# Effect modes whose color is driven by the device, not the user. Setting a
# solid color on these is a no-op in OpenRGB, so we must not report success.
# Matches OpenRGB's MODE_COLORS_NONE / MODE_COLORS_RANDOM (see RGBControllerAPI).
_COLORLESS_MODE_TOKENS = ("rainbow", "spectrum", "random", "off", "breathing rainbow")


class Device(NamedTuple):
    """A detected RGB device, backend-agnostic.

    Attributes:
        index: Stable index used to address the device on its backend.
        name: Human-readable device name reported by OpenRGB.
        kind: Coarse device category, e.g. ``"memory"`` or ``"motherboard"``.
    """

    index: int
    name: str
    kind: str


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

    def set_color(self, device: Device, color: Color, mode: str) -> None:
        """Apply ``color``/``mode`` to a single ``device``.

        Raises:
            DeviceError: If the mode is unknown or the device rejects it.
            ServerUnavailableError: If the backend connection drops mid-operation.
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

        try:
            # OpenRGBClient connects eagerly and raises OSError (incl.
            # ConnectionRefusedError) when the server is not reachable.
            self._client = OpenRGBClient(host, port, name="rgb-linux-controller")
        except (ConnectionError, OSError, TimeoutError) as exc:
            raise ServerUnavailableError(
                f"Could not reach OpenRGB server at {host}:{port} "
                f"(is 'openrgb --server' running?): {exc}"
            ) from exc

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
        try:
            sdk_devices = self._client.devices
        except (ConnectionError, OSError) as exc:
            raise ServerUnavailableError(
                f"Lost OpenRGB server connection: {exc}"
            ) from exc
        devices: List[Device] = []
        for index, dev in enumerate(sdk_devices):
            devices.append(Device(index, dev.name, self._sdk_kind(dev)))
        return devices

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
        for name in available:
            if name.lower() == mode.lower():
                return name
        raise DeviceError(
            f"Mode '{mode}' not supported by '{sdk_device.name}'. "
            f"Available: {', '.join(available)}"
        )

    def set_color(self, device: Device, color: Color, mode: str) -> None:
        """Set ``color``/``mode`` on ``device`` through the SDK.

        Validates the mode against the device, and skips the color write for
        effect modes that ignore it (so callers are not told a color "worked"
        when the device drives its own colors).
        """
        from openrgb.utils import RGBColor

        try:
            sdk_device = self._client.devices[device.index]
        except IndexError as exc:
            raise DeviceError(f"Device index {device.index} no longer exists") from exc
        except (ConnectionError, OSError) as exc:
            raise ServerUnavailableError(
                f"Lost OpenRGB server connection: {exc}"
            ) from exc

        resolved_mode = self._resolve_mode(sdk_device, mode)
        try:
            sdk_device.set_mode(resolved_mode)
            if not mode_ignores_color(resolved_mode):
                sdk_device.set_color(RGBColor(color.red, color.green, color.blue))
        except (ConnectionError, OSError) as exc:
            raise ServerUnavailableError(
                f"Lost OpenRGB server connection: {exc}"
            ) from exc
        except ValueError as exc:
            raise DeviceError(f"'{device.name}' rejected mode '{mode}': {exc}") from exc

    def resize_zone(self, device: Device, zone: int, size: int) -> None:
        """Resize a device zone to ``size`` LEDs (for ARGB headers)."""
        try:
            sdk_device = self._client.devices[device.index]
            sdk_device.zones[zone].resize(size)
        except IndexError as exc:
            raise DeviceError(f"Device {device.index} has no zone {zone}") from exc
        except (ConnectionError, OSError) as exc:
            raise ServerUnavailableError(
                f"Lost OpenRGB server connection: {exc}"
            ) from exc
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
        followed by indented detail lines which we ignore. The CLI carries no
        device type, so category comes from the name heuristic.
        """
        devices: List[Device] = []
        for line in output.splitlines():
            # Only top-level (non-indented) lines start a device; detail lines
            # are indented, which prevents mis-parsing "  0 LEDs: 12".
            if line[:1].isspace():
                continue
            stripped = line.strip()
            if not stripped or ":" not in stripped:
                continue
            prefix, _, rest = stripped.partition(":")
            name = rest.strip()
            if prefix.isdigit() and name:
                index = int(prefix)
                devices.append(Device(index, name, classify_by_name(name)))
        return devices

    def set_color(self, device: Device, color: Color, mode: str) -> None:
        """Apply color/mode to ``device`` via a binary invocation."""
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
