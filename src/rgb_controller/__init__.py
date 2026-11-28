"""RGB Linux Controller.

A robust, manufacturer-independent RGB lighting controller for Linux built on
top of the OpenRGB SDK. Talks to a running ``openrgb --server`` instance when
available and transparently falls back to the ``openrgb`` binary otherwise.
"""

from rgb_controller.colors import NAMED_COLORS, parse_color
from rgb_controller.controller import RGBController
from rgb_controller.errors import (
    ColorError,
    ControllerError,
    DeviceError,
    ServerUnavailableError,
)

__version__ = "3.0.0"

__all__ = [
    "RGBController",
    "parse_color",
    "NAMED_COLORS",
    "ControllerError",
    "ServerUnavailableError",
    "DeviceError",
    "ColorError",
    "__version__",
]
