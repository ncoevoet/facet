"""How the built client's files are cached: a hashed name for good, everything else by its ETag."""

import pytest
from fastapi.testclient import TestClient

import api

HASHED = ['main-SEQGBYFG.js', 'chunk-0u-wvH5H.js', 'styles-OTREMVQP.css', 'media/layers-2x-TBM42ERR.png']
SHELL = ['index.html', 'ngsw.json', 'ngsw-worker.js', 'safety-worker.js', 'worker-basic.min.js']
FIXED = ['favicon.ico', 'manifest.webmanifest', 'icon-maskable-512.png', 'fonts/flUhRq6tzZclQEJ-Vdg-IuiaDsNc.woff2']


@pytest.fixture(scope='module')
def client(tmp_path_factory):
    root = tmp_path_factory.mktemp('install')
    built = root / 'client' / 'dist' / 'client' / 'browser'
    for name in HASHED + SHELL + FIXED:
        (built / name).parent.mkdir(parents=True, exist_ok=True)
        (built / name).write_text(f'content of {name}')
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(api, '_project_root', str(root))
        app = api.create_app()
    return TestClient(app)


@pytest.mark.parametrize('name', HASHED)
def test_a_hashed_file_is_kept_without_asking_again(client, name):
    response = client.get(f'/{name}')
    assert (response.status_code, response.text) == (200, f'content of {name}')
    assert response.headers['cache-control'] == 'public, max-age=31536000, immutable'


@pytest.mark.parametrize('name', SHELL)
def test_the_app_shell_is_checked_on_every_use(client, name):
    assert client.get(f'/{name}').headers['cache-control'] == 'no-cache'


@pytest.mark.parametrize('name', FIXED)
def test_a_file_with_a_fixed_name_gets_no_lifetime(client, name):
    response = client.get(f'/{name}')
    assert response.text == f'content of {name}'
    assert 'cache-control' not in response.headers


@pytest.mark.parametrize('name', HASHED + SHELL + FIXED + ['gallery'])
def test_an_unchanged_file_is_not_sent_again(client, name):
    first = client.get(f'/{name}')
    again = client.get(f'/{name}', headers={'If-None-Match': first.headers['etag']})
    assert (again.status_code, again.content) == (304, b'')
    assert again.headers.get('cache-control') == first.headers.get('cache-control')
    assert client.get(f'/{name}', headers={'If-None-Match': '"another"'}).status_code == 200


def test_a_script_of_an_older_build_gets_the_app_shell_uncached(client):
    response = client.get('/chunk-OLDBUILD.js')
    assert response.text == 'content of index.html'
    assert response.headers['cache-control'] == 'no-cache'
