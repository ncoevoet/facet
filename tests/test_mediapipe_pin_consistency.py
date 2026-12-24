"""The MediaPipe version is pinned in several places that cannot import each other (issue #611).

The Dockerfile's ``ARG MEDIAPIPE_VERSION`` installs it in the image, install.sh installs it
natively in commercial mode, the module docstring of ``analyzers/face_blendshapes.py``, the
``pyproject.toml`` comment, the root ``CLAUDE.md`` and the docs (every language) tell operators
which version to install by hand. They are read as text so
a bump of one without the others fails here instead of shipping two different MediaPipe builds.
"""

import pathlib
import re

import pytest
from packaging.version import Version

from analyzers.face_blendshapes import MEDIAPIPE_PIN

pytestmark = pytest.mark.cross_file

ROOT = pathlib.Path(__file__).resolve().parent.parent

DOCKERFILE_PIN = re.compile(r"^ARG MEDIAPIPE_VERSION=(\S+)$", re.MULTILINE)
INSTALL_SH_PIN = re.compile(r"^MEDIAPIPE_VERSION=(\S+)$", re.MULTILINE)
DOCSTRING_PIN = re.compile(r"mediapipe==(\S+?)\s+--no-deps")
DOC_PIN = re.compile(r"mediapipe==(\d+(?:\.\d+)*)")

#: Newest release whose Windows, macOS and Linux libraries carry no usage-statistics uploader.
LAST_WITHOUT_UPLOADER = Version("0.10.33")


def _read(name):
    return (ROOT / name).read_text(encoding="utf-8")


def _pin(pattern, text, where):
    match = pattern.search(text)
    assert match, f"no MediaPipe pin found in {where}"
    return match.group(1)


def _docstring(source):
    match = re.match(r'\s*"""(.*?)"""', source, re.DOTALL)
    assert match, "analyzers/face_blendshapes.py has no module docstring"
    return match.group(1)


class TestParsers:
    """The parsers read what they claim to, so a mismatch below cannot hide behind a failed parse."""

    def test_dockerfile_pattern_reads_the_arg_value(self):
        assert _pin(DOCKERFILE_PIN, "ARG X=1\nARG MEDIAPIPE_VERSION=9.9.9\n", "sample") == "9.9.9"

    def test_install_sh_pattern_reads_the_version_variable(self):
        assert _pin(INSTALL_SH_PIN, "X=1\nMEDIAPIPE_VERSION=1.2.3\n", "sample") == "1.2.3"

    def test_docstring_pattern_reads_a_pin_wrapped_across_lines(self):
        assert _pin(DOCSTRING_PIN, "install ``pip install\nmediapipe==4.5.6 --no-deps``)", "sample") == "4.5.6"

    def test_different_pins_compare_unequal(self):
        docker = _pin(DOCKERFILE_PIN, "ARG MEDIAPIPE_VERSION=0.10.35\n", "sample")
        installer = _pin(INSTALL_SH_PIN, "MEDIAPIPE_VERSION=0.10.36", "sample")
        assert docker != installer


class TestPinsAgree:
    def test_the_pin_sends_no_usage_statistics(self):
        docker = _pin(DOCKERFILE_PIN, _read("Dockerfile"), "Dockerfile")
        assert Version(docker) <= LAST_WITHOUT_UPLOADER, (
            f"MediaPipe {docker} is not known to be free of the uploader that sends usage statistics to Google "
            "(https://play.googleapis.com/log, https://github.com/google-ai-edge/mediapipe/issues/6291). Facet "
            "promises that everything stays local: raise LAST_WITHOUT_UPLOADER only after inspecting the "
            "Windows, macOS and Linux libraries of the new release.")

    def test_the_commercial_install_gets_matplotlib(self):
        """``import mediapipe`` needs it, and ``--no-deps`` leaves it to these two lists."""
        installed = re.search(r'^\s*"\$\{INSTALLER\[@\]\}" absl-py .*$', _read("install.sh"), re.MULTILINE)
        assert installed and "matplotlib" in installed.group(0).split()
        extra = re.search(r"^commercial = \[(.*?)^\]", _read("pyproject.toml"), re.MULTILINE | re.DOTALL)
        assert extra and '"matplotlib",' in extra.group(1)

    def test_the_pin_the_doctor_recommends_matches_the_dockerfile(self):
        assert MEDIAPIPE_PIN == _pin(DOCKERFILE_PIN, _read("Dockerfile"), "Dockerfile")

    def test_dockerfile_matches_install_sh(self):
        docker = _pin(DOCKERFILE_PIN, _read("Dockerfile"), "Dockerfile")
        assert docker == _pin(INSTALL_SH_PIN, _read("install.sh"), "install.sh")

    def test_install_sh_installs_only_the_pinned_version(self):
        source = _read("install.sh")
        assert not re.search(r"mediapipe==\d", source), "install.sh must install $MEDIAPIPE_VERSION only"
        assert source.count('"mediapipe==$MEDIAPIPE_VERSION" --no-deps') == 2

    def test_dockerfile_matches_the_face_blendshapes_docstring(self):
        docker = _pin(DOCKERFILE_PIN, _read("Dockerfile"), "Dockerfile")
        docstring = _docstring(_read("analyzers/face_blendshapes.py"))
        assert docker == _pin(DOCSTRING_PIN, docstring, "analyzers/face_blendshapes.py docstring")

    def test_every_documented_install_command_matches_the_dockerfile(self):
        docker = _pin(DOCKERFILE_PIN, _read("Dockerfile"), "Dockerfile")
        docs = sorted([*ROOT.glob("docs/*.md"), *ROOT.glob("docs/*/*.md")])
        found = {path: DOC_PIN.findall(path.read_text(encoding="utf-8")) for path in docs}
        assert any(found.values()), "no `mediapipe==X` found in docs/: the glob or the pattern is broken"
        stale = sorted(str(path.relative_to(ROOT)) for path, pins in found.items()
                       if any(pin != docker for pin in pins))
        assert not stale, f"docs pin a MediaPipe other than the Dockerfile's {docker}: {stale}"

    @pytest.mark.parametrize("name", ["pyproject.toml", "CLAUDE.md"])
    def test_the_install_command_in_pyproject_and_claude_md_matches_the_dockerfile(self, name):
        docker = _pin(DOCKERFILE_PIN, _read("Dockerfile"), "Dockerfile")
        pins = DOC_PIN.findall(_read(name))
        assert pins, f"no `mediapipe==X` found in {name}: the pattern or the file changed"
        assert set(pins) == {docker}, f"{name} pins {sorted(set(pins))}, the Dockerfile pins {docker}"
