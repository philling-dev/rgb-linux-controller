"""Hardware backends for talking to OpenRGB.

Two backends are provided:

* :class:`SdkBackend` — the preferred path. Connects to a running
  ``openrgb --server`` instance via the ``openrgb-python`` SDK. Robust: devices
  are addressed by object, colors are set through a typed API, and errors are
  real exceptions instead of parsed stderr.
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


def classify_device(name: str) -> str:
    """Map a raw device name to a coarse category for display/grouping.

    Args:
        name: The device name reported by OpenRGB.

    Returns:
        One of ``"memory"``, ``"motherboard"``, ``"cooler"``, ``"gpu"``,
        ``"keyboard"``, ``"mouse"`` or ``"other"``.
    """
    lowered = name.lower()
    if any(token in lowered for token in ("dram", "vengeance", "dimm", "memory")):
        return "memory"
    if any(token in lowered for token in ("aorus", "motherboard", "b550", "x570")):
        return "motherboard"
    if any(token in lowered for token in ("cooler", "aio", "liquid", "fan")):
        return "cooler"
    if "gpu" in lowered or "graphics" in lowered:
        return "gpu"
    if "keyboard" in lowered:
        return "keyboard"
    if "mouse" in lowered:
        return "mouse"
    return "other"


class Backend(Protocol):
    """Common interface every hardware backend must implement."""

    def list_devices(self) -> List[Device]:
        """Return every RGB device the backend can see."""
        ...

    def set_color(self, device: Device, color: Color, mode: str) -> None:
        """Apply ``color``/``mode`` to a single ``device``.

        Raises:
            DeviceError: If the device rejects the command.
        """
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
            self._client = OpenRGBClient(host, port, name="rgb-linux-controller")
        except (ConnectionError, OSError, TimeoutError) as exc:
            raise ServerUnavailableError(
                f"Could not reach OpenRGB server at {host}:{port} "
                f"(is 'openrgb --server' running?): {exc}"
            ) from exc

    def list_devices(self) -> List[Device]:
        """Return every device exposed by the SDK server."""
        devices: List[Device] = []
        for index, dev in enumerate(self._client.devices):
            devices.append(Device(index, dev.name, classify_device(dev.name)))
        return devices

    def set_color(self, device: Device, color: Color, mode: str) -> None:
        """Set ``color``/``mode`` on ``device`` through the SDK."""
        from openrgb.utils import RGBColor

        try:
            sdk_device = self._client.devices[device.index]
            sdk_device.set_mode(mode)
            sdk_device.set_color(RGBColor(color.red, color.green, color.blue))
        except IndexError as exc:
            raise DeviceError(f"Device index {device.index} no longer exists") from exc
        except Exception as exc:  # SDK raises assorted types; normalize them.
            raise DeviceError(
                f"Failed to set color on '{device.name}': {exc}"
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

    def _run(self, args: List[str]) -> subprocess.CompletedProcess:
        """Run the OpenRGB binary with ``args`` and captured output."""
        return subprocess.run(
            [self._binary, *args],
            capture_output=True,
            text=True,
            timeout=_CLI_TIMEOUT,
            check=False,
        )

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
        followed by indented detail lines which we ignore.
        """
        devices: List[Device] = []
        for line in output.splitlines():
            stripped = line.strip()
            if not stripped or ":" not in stripped:
                continue
            prefix, _, rest = stripped.partition(":")
            if prefix.isdigit() and rest.strip():
                index = int(prefix)
                name = rest.strip()
                devices.append(Device(index, name, classify_device(name)))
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
