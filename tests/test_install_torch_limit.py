"""The package lists, install.sh and the manual commands carry the same upper limits for PyTorch and OpenCV.

The reasons for the limits are in requirements.txt. The files are read as text, so the check
also runs where bash does not.
"""

import pathlib
import re
import shlex

import pytest
from packaging.requirements import Requirement

import diagnostics

ROOT = pathlib.Path(__file__).resolve().parent.parent

LIMITS = [Requirement(part) for part in shlex.split(diagnostics._TORCH_PACKAGES)]
DOCS = [ROOT / "docs" / lang / "INSTALLATION.md" for lang in ("", "de", "es", "fr", "it", "pt", "zh")]

#: pyiqa asks for the headless build without a limit, so a limit on one build would not hold.
HEADLESS_OPENCV = "opencv-python-headless>=4.8.0,<5"
OPENCV = ["opencv-python>=4.8.0,<5", HEADLESS_OPENCV]


def _install_commands(path):
    """The lines that run ``pip install``, comments left out."""
    return [line for line in path.read_text(encoding="utf-8").splitlines()
            if "pip install" in line and not line.lstrip().startswith("#")]


def test_the_limit_excludes_the_releases_that_break_and_keeps_the_older_indexes():
    torch, torchvision = LIMITS
    assert not torch.specifier.contains("2.16.0")
    assert not torchvision.specifier.contains("0.30.0")
    # The newest releases of the cpu, cu126, cu128, cu124 and cu118 indexes below the limit.
    for version in ("2.15.0", "2.14.1", "2.11.0", "2.6.0", "2.7.1"):
        assert torch.specifier.contains(version)


def test_both_install_sh_branches_install_the_limited_packages():
    code = [line.strip() for line in (ROOT / "install.sh").read_text(encoding="utf-8").splitlines()]
    installs = [line for line in code if re.match(r'"\$\{INSTALLER\[@\]\}".*\btorch\b', line)]
    assert len(installs) == 2
    for line in installs:
        assert shlex.split(line)[1:3] == [str(limit) for limit in LIMITS]


def test_requirements_txt_and_pyproject_carry_the_limit():
    lines = (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines()
    project = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    dependencies = re.search(r"^dependencies = \[(.*?)^\]", project, re.MULTILINE | re.DOTALL).group(1)
    for limit in [*LIMITS, *OPENCV]:
        assert str(limit) in lines
        assert f'"{limit}",' in dependencies


def test_the_ci_tests_run_on_the_limited_opencv():
    assert HEADLESS_OPENCV in (ROOT / "requirements.ci.txt").read_text(encoding="utf-8").splitlines()


@pytest.mark.cross_file
@pytest.mark.parametrize("path", [doc.with_name("DEPLOYMENT.md") for doc in DOCS], ids=lambda path: path.parent.name)
def test_every_documented_viewer_install_limits_opencv(path):
    commands = [line for line in path.read_text(encoding="utf-8").splitlines() if "opencv" in line and "install" in line]
    assert len(commands) == 3
    for command in commands:
        assert f"'{HEADLESS_OPENCV}'" in command


@pytest.mark.cross_file
@pytest.mark.parametrize("path", DOCS, ids=lambda path: path.parent.name)
def test_every_documented_torch_install_keeps_the_limit(path):
    commands = _install_commands(path)
    # PyTorch first, from its own index. The -r requirements.txt commands get the limit from the file.
    direct = [line for line in commands if re.search(r'pip install "?torch\b', line)]
    assert len(direct) == 1
    assert diagnostics._TORCH_PACKAGES in direct[0]


@pytest.mark.parametrize("version, too_new", [
    ("2.16.0+cpu", True), ("2.17.0.dev20261201", True), ("3.0.0", True),
    ("2.15.0+cpu", False), ("2.11.0+cu128", False), ("2.6.0", False),
])
def test_the_doctor_knows_which_releases_are_too_new(version, too_new):
    assert diagnostics._torch_is_too_new(version) is too_new
