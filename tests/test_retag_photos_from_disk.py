"""facet._retag_photos_from_disk: the shared batch loop of the two VLM re-tag CLI paths."""

from unittest import mock

import facet


class _Tagger:
    def __init__(self):
        self.batches = []

    def tag_batch(self, images, max_tags):
        self.batches.append((list(images), max_tags))
        return [["sky", "sea"] if img == "img:a" else [] for img in images]


class _Conn:
    def __init__(self):
        self.commits = 0

    def commit(self):
        self.commits += 1


def _load(path):
    if path == "broken":
        raise OSError("unreadable")
    if path == "empty":
        return None, None
    return "img:" + path, None


def test_skips_unloadable_files_and_commits_every_batch():
    tagger, conn, written = _Tagger(), _Conn(), []
    rows = [{"path": p} for p in ("a", "broken", "b", "empty", "c")]
    with mock.patch("utils.load_image_from_path", _load), \
            mock.patch.object(facet, "write_photo_tags", lambda _conn, rows, _tag_model: written.extend(rows)):
        updated = facet._retag_photos_from_disk(conn, tagger, rows, 2, 7, "test")
    assert updated == 3
    assert tagger.batches == [(["img:a"], 7), (["img:b"], 7), (["img:c"], 7)]
    assert written == [("a", "sky,sea"), ("b", None), ("c", None)]
    assert conn.commits == 3
