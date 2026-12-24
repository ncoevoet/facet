"""The viewer can save while a facet.py command that runs a model is at work.

SQLite allows one writer at a time, so a command must not keep a write open while its model
works. Nor a read: after another program's save, the connection could not write any more.
"""

import json
import sqlite3
import sys
from contextlib import closing

import pytest

pytest.importorskip("cv2")

import facet  # noqa: E402
from db.schema import init_database  # noqa: E402
from tests.conftest import insert_photo  # noqa: E402
from tests.test_iqa_stream import _jpeg  # noqa: E402

_CONFIG = {'translation': {'target_language': 'fr'}, 'ocr': {'enabled': True},
           'processing': {'gpu_batch_size': 1}}


class _Library:
    """A scratch library, and a stand-in for every model that saves in the viewer while it works."""

    def __init__(self, tmp_path, monkeypatch):
        self.db, self.monkeypatch = str(tmp_path / 'library.db'), monkeypatch
        self.config = tmp_path / 'scoring_config.json'
        self.config.write_text(json.dumps(_CONFIG))
        init_database(self.db)
        self.calls, self.refused, self.during_call, self.stop_after = 0, [], {}, None
        self.sides = []

    def fill(self, count, **columns):
        with closing(sqlite3.connect(self.db)) as conn:
            for number in range(count):
                insert_photo(conn, {'path': f'/{number:03}.jpg', 'filename': f'{number:03}.jpg', 'thumbnail': _jpeg(),
                                    **columns})
            conn.commit()

    def model_works(self):
        self.calls += 1
        try:
            with closing(sqlite3.connect(self.db, timeout=0)) as viewer:
                viewer.execute(*self.during_call.get(self.calls, ("UPDATE photos SET star_rating = 5 WHERE path = '/000.jpg'",)))
                viewer.commit()
        except sqlite3.OperationalError as error:
            self.refused.append((self.calls, str(error)))

    def run(self, flag):
        locks, acquire = [], facet._lock_upgraded_library
        with self.monkeypatch.context() as patch:
            patch.setattr(sys, 'argv', ['facet.py', flag, '--db', self.db, '--config', str(self.config)])
            patch.setattr(facet, '_lock_upgraded_library',
                          lambda *args, **kwargs: locks.append(acquire(*args, **kwargs)) or locks[-1])
            try:
                with pytest.raises(SystemExit) as end:
                    facet.main()
            finally:
                for lock in locks:  # a real command frees it when its process ends
                    lock.release()
        assert not end.value.code

    def column(self, name):
        with closing(sqlite3.connect(self.db)) as conn:
            return [value for value, in conn.execute(f'SELECT {name} FROM photos ORDER BY path')]

    # What the commands call on their models
    def load(self):
        pass

    unload = load

    def generate(self, _img, _prompt, max_new_tokens):
        if self.calls == self.stop_after:
            raise KeyboardInterrupt
        self.model_works()
        return f' text {self.calls} '

    def translate(self, text):
        self.model_works()
        return text.upper()

    def score_batch(self, images, *_):
        self.model_works()
        if self.saliency:
            return [{'subject_sharpness': 5.0, 'subject_prominence': 5.0, 'subject_placement': 5.0,
                     'bg_separation': 5.0, 'subject_bbox': None} for _ in images]
        return [5.0 for _ in images]

    def extract_text(self, _img):
        self.model_works()
        return 'read'


@pytest.fixture()
def library(tmp_path, monkeypatch):
    return _Library(tmp_path, monkeypatch)


def _use_captioner(library):
    library.monkeypatch.setattr('models.vlm_backend.create_remote_vlm_tagger', lambda *_: library)


def _use_translator(library):
    for name in ('load', 'unload'):
        library.monkeypatch.setattr(f'models.caption_translator.CaptionTranslator.{name}', lambda _self: None)
    library.monkeypatch.setattr('models.caption_translator.CaptionTranslator.translate',
                                lambda _self, text: library.translate(text))


def _use_saliency(library):
    pytest.importorskip('torch')
    library.saliency = True
    for name in ('load', 'unload'):
        library.monkeypatch.setattr(f'models.saliency_scorer.SaliencyScorer.{name}', lambda _self: None)
    library.monkeypatch.setattr('models.saliency_scorer.SaliencyScorer.score_batch',
                                lambda scorer, *args: library.sides.append(scorer.resolution) or library.score_batch(*args))


def _use_topiq(library):
    pytest.importorskip('torch')
    library.saliency = False
    library.monkeypatch.setattr('models.pyiqa_scorer.PyIQAScorer', lambda _model: library)


def _use_ocr(library):
    library.monkeypatch.setattr('analyzers.ocr.is_ocr_available', lambda: True)
    library.monkeypatch.setattr('analyzers.ocr.extract_text', library.extract_text)


@pytest.mark.parametrize('flag, use_model, photos, columns, written', [
    ('--generate-captions', _use_captioner, 102, {}, 'caption'),
    ('--translate-captions', _use_translator, 102, {'caption': 'a boat'}, 'caption_translated'),
    ('--recompute-saliency', _use_saliency, 3, {}, 'subject_prominence'),
    ('--score-topiq', _use_topiq, 34, {}, 'topiq_score'),
    ('--detect-text', _use_ocr, 3, {}, 'ocr_text'),
])
def test_the_viewer_saves_while_the_model_works(library, flag, use_model, photos, columns, written):
    library.fill(photos, **columns)
    use_model(library)
    library.run(flag)
    assert library.refused == []
    assert library.calls > 1
    assert None not in library.column(written)
    assert library.column('star_rating')[0] == 5


@pytest.mark.parametrize('settings, side', [({}, 1024), ({'resolution': 512}, 512)])
def test_a_thumbnail_is_read_at_full_size_on_a_processor_too(library, settings, side):
    _use_saliency(library)
    library.monkeypatch.setattr('utils.device.get_device', lambda: 'cpu')
    library.monkeypatch.setattr('models.saliency_openvino.applies', lambda _device: True)
    library.config.write_text(json.dumps({**_CONFIG, 'models': {'saliency': settings}}))
    library.fill(1)
    library.run('--recompute-saliency')
    assert library.sides == [side]


def test_a_stopped_caption_run_keeps_its_blocks_and_the_next_run_does_the_rest(library):
    library.fill(102)
    _use_captioner(library)
    library.stop_after = 101
    with pytest.raises(KeyboardInterrupt):
        library.run('--generate-captions')
    first = [f'text {number}' for number in range(1, 101)]
    assert library.column('caption') == [*first, None, None]

    library.stop_after = None
    library.run('--generate-captions')
    assert library.column('caption') == [*first, 'text 102', 'text 103']


def test_what_the_viewer_writes_meanwhile_stays(library):
    library.fill(3)
    _use_captioner(library)
    library.during_call = {1: ("UPDATE photos SET caption = 'mine' WHERE path = '/001.jpg'",),
                           2: ("DELETE FROM photos WHERE path = '/002.jpg'",)}
    library.run('--generate-captions')
    assert library.column('caption') == ['text 1', 'mine']

    library.calls = 0
    _use_translator(library)
    library.during_call = {1: ("UPDATE photos SET caption = 'new' WHERE path = '/000.jpg'",)}
    library.run('--translate-captions')
    assert library.column('caption_translated') == [None, 'MINE']


def test_a_block_that_cannot_be_saved_does_not_end_the_run(library, monkeypatch):
    monkeypatch.setattr(facet, 'TEXT_COMMIT_BATCH', 1)
    library.fill(2)
    with closing(sqlite3.connect(library.db, timeout=0)) as conn, \
            closing(sqlite3.connect(library.db, isolation_level=None)) as viewer:
        conn.row_factory = sqlite3.Row

        def caption(row):
            viewer.execute('BEGIN IMMEDIATE' if row['path'] == '/000.jpg' else 'COMMIT')
            return 'text', row['path']

        facet._write_texts(conn, ['/000.jpg', '/001.jpg'], 'caption', caption,
                           'UPDATE photos SET caption = ? WHERE path = ?', 'Captioning', 'Caption')
    assert library.column('caption') == [None, 'text']
