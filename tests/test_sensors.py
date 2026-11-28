"""Unit tests for the CPU temperature reader (fake sysfs tree)."""

from __future__ import annotations

from rgb_controller.sensors import CpuTemperature, find_cpu_temp_file


def _hwmon(root, index, name, temps):
    d = root / "hwmon" / f"hwmon{index}"
    d.mkdir(parents=True)
    (d / "name").write_text(name + "\n")
    for n, (label, milli) in enumerate(temps, start=1):
        (d / f"temp{n}_input").write_text(f"{milli}\n")
        (d / f"temp{n}_label").write_text(label + "\n")


def test_prefers_amd_tctl(tmp_path) -> None:
    _hwmon(tmp_path, 0, "nvme", [("Composite", 30000)])
    _hwmon(tmp_path, 1, "k10temp", [("Tccd1", 40000), ("Tctl", 52500)])
    path = find_cpu_temp_file(str(tmp_path))
    assert path.endswith("hwmon1/temp2_input")
    assert CpuTemperature(path).read() == 52.5


def test_intel_package(tmp_path) -> None:
    _hwmon(tmp_path, 0, "coretemp", [("Core 0", 41000), ("Package id 0", 47000)])
    assert CpuTemperature(find_cpu_temp_file(str(tmp_path))).read() == 47.0


def test_missing_sensor(tmp_path) -> None:
    assert find_cpu_temp_file(str(tmp_path)) is None
    assert CpuTemperature("").read() is None
