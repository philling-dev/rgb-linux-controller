"""Typed exceptions for the RGB Linux Controller.

Using specific exception types (instead of bare ``Exception``) lets callers and
tests react to distinct failure modes: an unreachable server, an unknown
device, or a malformed color.
"""

from __future__ import annotations


class ControllerError(Exception):
    """Base class for every error raised by this package."""


class ServerUnavailableError(ControllerError):
    """Raised when neither the OpenRGB SDK server nor the CLI can be reached."""


class DeviceError(ControllerError):
    """Raised when a requested device does not exist or cannot be controlled."""


class ColorError(ControllerError):
    """Raised when a color string cannot be parsed into a valid RGB value."""
