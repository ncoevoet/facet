"""Every face or person picture in the client falls back to the person icon.

An unregistered attribute compiles without an error, so only a scan of the sources
notices a new `<img>` that was left without the directive.
"""
import re
from pathlib import Path

import pytest

# Reads client files: runs on every pull request (see ci.yml).
pytestmark = pytest.mark.cross_file

_APP = Path(__file__).resolve().parents[1] / "client" / "src" / "app"
_IMG = re.compile(r'<img\b(?:"[^"]*"|[^>"])*>')
_FACE_PIPE = re.compile(r"\|\s*(?:face|person)ThumbnailUrl")


def _components():
    """(file name, component source, its face and person `<img>` tags)."""
    for path in sorted(_APP.rglob("*.ts")):
        if path.name.endswith(".spec.ts"):
            continue
        for source in path.read_text(encoding="utf-8").split("@Component(")[1:]:
            images = [tag for tag in _IMG.findall(source) if _FACE_PIPE.search(tag)]
            if images:
                yield path.name, source, images


def test_face_pictures_carry_the_imported_fallback_directive():
    components = list(_components())
    assert len(components) > 10
    missing = [
        name for name, source, images in components
        if not re.search(r"\bimports: \[[^\]]*\bFaceFallbackDirective\b", source)
        or not all(re.search(r"\sappFaceFallback\s", tag) for tag in images)
    ]
    assert missing == []


def test_loupe_is_off_while_the_icon_stands_in():
    loupes = [tag for _, _, images in _components() for tag in images if "[appLoupe]" in tag]
    assert loupes
    for tag in loupes:
        ref = re.search(r'#(\w+)="appFaceFallback"', tag)
        assert ref, tag
        assert re.search(rf'\[loupeActive\]="[^"]*!{ref[1]}\.failed\(\)', tag), tag
