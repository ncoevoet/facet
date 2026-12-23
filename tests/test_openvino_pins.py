"""requirements.cpu.txt and the ``cpu`` extra install the same OpenVINO, only where Facet runs it."""

import re
from pathlib import Path

import pytest
from packaging.requirements import Requirement
from packaging.version import Version

tomllib = pytest.importorskip("tomllib")  # Python 3.11

ROOT = Path(__file__).resolve().parent.parent
CPU_FILE = "requirements.cpu.txt"

#: First openvino-telemetry that honours OPENVINO_TELEMETRY_OPTOUT (library_telemetry.py sets it).
FIRST_WITH_OPTOUT = Version("2026.5.0")


def _requirements(lines):
    return {req.name: req for req in map(Requirement, lines)}


def _cpu_file():
    lines = (line.strip() for line in (ROOT / CPU_FILE).read_text(encoding="utf-8").splitlines())
    return _requirements(line for line in lines if line and not line.startswith("#"))


def _installed_on(req, sys_platform, machine, python="3.12"):
    return req.marker.evaluate({"sys_platform": sys_platform, "platform_machine": machine, "python_version": python})


def test_the_extra_repeats_the_file():
    extras = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["optional-dependencies"]
    extra, file = _requirements(extras["cpu"]), _cpu_file()
    assert set(file) == {"openvino", "openvino-telemetry"}
    assert {name: (req.specifier, req.marker) for name, req in extra.items()} == {
        name: (req.specifier, req.marker) for name, req in file.items()}


def test_the_pinned_telemetry_can_be_switched_off():
    [pin] = _cpu_file()["openvino-telemetry"].specifier
    assert pin.operator == "==" and Version(pin.version) >= FIRST_WITH_OPTOUT


@pytest.mark.parametrize("system, machine, expected", [
    ("linux", "x86_64", True), ("win32", "AMD64", True),
    ("darwin", "arm64", False), ("darwin", "x86_64", False), ("linux", "aarch64", False),
])
def test_it_is_installed_on_x86_windows_and_linux_only(system, machine, expected):
    assert [_installed_on(req, system, machine) for req in _cpu_file().values()] == [expected] * 2


@pytest.mark.parametrize("python, expected", [("3.10", False), ("3.11", True), ("3.13", True)])
def test_it_is_left_out_where_it_has_no_wheels(python, expected):
    assert [_installed_on(req, "linux", "x86_64", python) for req in _cpu_file().values()] == [expected] * 2


#: The line of each installer that installs the file, inside its block for the CPU build. Facet-Env.ps1
#: installs nothing: a change to a file in its list makes the Windows app set up again.
INSTALLS_IT = {
    "install.sh": r'^if \[\[ "\$TORCH_INDEX" == \*/cpu \]\]; then\n(?: +.*\n)*? +"\$\{INSTALLER\[@\]\}" -r FILE$',
    "Dockerfile": r'^RUN if \[ "\$STRIP_TORCH" = "0" \]; then \\\n +pip install .*-r FILE ; \\$',
    "installer/Setup-Facet.ps1": r"^if \(\$variant -eq 'cpu'\) \{ \$locks \+= 'FILE' \}",
    "installer/Facet-Env.ps1": r"^    \$files = @\([^)]*'FILE'\)",
}


@pytest.mark.parametrize("installer", INSTALLS_IT)
def test_every_installer_with_a_cpu_build_installs_it(installer):
    text = (ROOT / installer).read_text(encoding="utf-8")
    assert re.search(INSTALLS_IT[installer].replace("FILE", re.escape(CPU_FILE)), text, re.MULTILINE)
