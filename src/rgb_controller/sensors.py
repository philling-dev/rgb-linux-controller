"""CPU temperature for the "temperature" effect.

Reads the Linux hwmon interface: ``k10temp``/``zenpower`` (AMD, Tctl/Tdie) or
``coretemp`` (Intel, Package), falling back to the first thermal zone.
"""

from __future__ import annotations

import glob
import os
from typing import Optional

_PREFERRED = {
    "k10temp": ("Tctl", "Tdie"),
    "zenpower": ("Tdie", "Tctl"),
    "coretemp": ("Package id 0",),
    "cpu_thermal": (),
}


def _read(path: str) -> Optional[str]:
    try:
        with open(path, encoding="utf-8") as handle:
            return handle.read().strip()
    except OSError:
        return None


def find_cpu_temp_file(root: str = "/sys/class") -> Optional[str]:
    """Return the sysfs file with the CPU temperature (millidegrees C)."""
    for hwmon in sorted(glob.glob(os.path.join(root, "hwmon", "hwmon*"))):
        name = _read(os.path.join(hwmon, "name"))
        if name not in _PREFERRED:
            continue
        inputs = sorted(glob.glob(os.path.join(hwmon, "temp*_input")))
        for wanted in _PREFERRED[name]:
            for path in inputs:
                if _read(path.replace("_input", "_label")) == wanted:
                    return path
        if inputs:
            return inputs[0]
    zones = sorted(glob.glob(os.path.join(root, "thermal", "thermal_zone*", "temp")))
    return zones[0] if zones else None


class CpuTemperature:
    """Cached CPU temperature reader (degrees Celsius)."""

    def __init__(self, path: Optional[str] = None) -> None:
        self.path = path if path is not None else find_cpu_temp_file()

    def read(self) -> Optional[float]:
        if not self.path:
            return None
        raw = _read(self.path)
        try:
            return int(raw) / 1000 if raw is not None else None
        except ValueError:
            return None
