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

ROOT = pathlib.Path(__file__).resolve().parent.parent

DOCKERFILE_PIN = re.compile(r"^ARG MEDIAPIPE_VERSION=(\S+)$", re.MULTILINE)
INSTALL_SH_PIN = re.compile(r"mediapipe==(\S+)\s+--no-deps")
DOCSTRING_PIN = re.compile(r"mediapipe==(\S+?)\s+--no-deps")
DOC_PIN = re.compile(r"mediapipe==(\d+(?:\.\d+)*)")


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

    def test_install_sh_pattern_reads_the_no_deps_install(self):
        assert _pin(INSTALL_SH_PIN, '    "${INSTALLER[@]}" mediapipe==1.2.3 --no-deps\n', "sample") == "1.2.3"

    def test_docstring_pattern_reads_a_pin_wrapped_across_lines(self):
        assert _pin(DOCSTRING_PIN, "install ``pip install\nmediapipe==4.5.6 --no-deps``)", "sample") == "4.5.6"

    def test_different_pins_compare_unequal(self):
        docker = _pin(DOCKERFILE_PIN, "ARG MEDIAPIPE_VERSION=0.10.35\n", "sample")
        installer = _pin(INSTALL_SH_PIN, "mediapipe==0.10.36 --no-deps", "sample")
        assert docker != installer


class TestPinsAgree:
    def test_dockerfile_matches_install_sh(self):
        docker = _pin(DOCKERFILE_PIN, _read("Dockerfile"), "Dockerfile")
        assert docker == _pin(INSTALL_SH_PIN, _read("install.sh"), "install.sh")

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
