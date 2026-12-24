"""The Docker lock files hold what requirements.txt and transformers ask for."""

import re
from pathlib import Path

import pytest
from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

REPO = Path(__file__).resolve().parent.parent
LOCKS = ['requirements.lock.txt', 'requirements.legacy.lock.txt']
# Not in the locks: PyTorch's base image or a pinned package brings them.
BROUGHT_ALONG = {'numpy', 'psutil', 'tqdm'}


def _pins(lock):
    lines = (REPO / lock).read_text(encoding='utf-8').splitlines()
    return {canonicalize_name(name): version for name, _, version in (line.partition('==') for line in lines)
            if version and not name.startswith('#')}


def _left_out():
    lines = (REPO / 'build-tools' / 'docker-lock-excludes.txt').read_text(encoding='utf-8').splitlines()
    return re.compile('|'.join(line for line in lines if line and not line.startswith('#')))


@pytest.mark.parametrize('lock', [*LOCKS, *(name.replace('.lock', '.restricted.lock') for name in LOCKS)])
def test_what_is_left_out_is_not_pinned(lock):
    pins = _pins(lock)
    assert pins and not [name for name in pins if _left_out().match(name)]


@pytest.mark.parametrize('lock', LOCKS)
def test_every_requirement_is_pinned_in_an_accepted_version(lock):
    left_out = _left_out()
    pins = _pins(lock)
    wrong = {}
    for line in (REPO / 'requirements.txt').read_text(encoding='utf-8').splitlines():
        if not (text := line.split('#')[0].strip()) or text.startswith('-'):
            continue
        requirement = Requirement(text)
        name = canonicalize_name(requirement.name)
        if name in BROUGHT_ALONG or left_out.match(name):
            continue
        if name not in pins or not requirement.specifier.contains(pins[name]):
            wrong[name] = pins.get(name)
    assert not wrong


@pytest.mark.parametrize('lock', LOCKS)
def test_the_chat_template_package_is_one_transformers_accepts(lock):
    # transformers checks it while tagging and does not ask pip for it.
    deps = pytest.importorskip('transformers.dependency_versions_table').deps
    assert Requirement(deps['jinja2']).specifier.contains(_pins(lock)['jinja2'])
