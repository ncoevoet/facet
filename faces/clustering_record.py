"""What the last face clustering left behind, so that a run with nothing new to do can stop at once.

A run is worth repeating when anything it reads has changed since: a face, the person of a face,
a person, or a setting. (A repeat without a change may still move a few faces between persons of
nearly the same mean; nobody asks for that.) The record is one hash over all of it, taken right
after a run. It reads no face vectors: ``faces.id`` is never reused, so a face that was added, removed or found again shows
in the ids, and the one other way to change a vector, an update in place, drops the record
through the trigger ``faces_clustering_record`` (``db.schema``).
"""

import hashlib
import sqlite3
import time
from importlib.metadata import version

from db import get_connection
from db.stats_cache import FACE_CLUSTERING_KEY

# Raise it when the clustering code can give other persons for the same faces and settings.
METHOD_VERSION = 1

FACES_SQL = 'SELECT person_id, id FROM faces ORDER BY person_id, id'  # read from idx_faces_person alone
# Everything of the library that a run depends on, and what the user refused.
_STATE_SQL = (
    FACES_SQL,
    'SELECT id, name, is_hidden, auto_clustered, face_count, centroid_model, centroid FROM persons ORDER BY id',
    'SELECT person_a_id, person_b_id FROM rejected_merge_suggestions ORDER BY person_a_id, person_b_id',
    'SELECT face_id, person_id FROM face_review_feedback ORDER BY face_id, person_id',
)


class ClusteringRecord:
    """The record of one database, compared before a run and renewed after it."""

    def __init__(self, db_path, settings):
        """``settings``: everything besides the library that decides the result, as a tuple."""
        self.db_path = db_path
        self.settings = (METHOD_VERSION, version('hdbscan'), *settings)
        self._before = None

    def _fingerprint(self, conn):
        """Hash of the settings and the library as ``conn`` sees it; needs an open transaction."""
        digest = hashlib.sha256(repr(self.settings).encode())
        for sql in _STATE_SQL:
            digest.update(sql.encode())
            for row in conn.execute(sql):
                digest.update(repr(row).encode())
        return digest.hexdigest()

    def _committed(self):
        """The fingerprint of what is committed, seen from a connection of its own."""
        with get_connection(self.db_path, row_factory=False, read_only=True) as conn:
            conn.execute('BEGIN')
            stored = conn.execute('SELECT value FROM stats_cache WHERE key = ?', (FACE_CLUSTERING_KEY,)).fetchone()
            return self._fingerprint(conn), stored and stored[0]

    def unchanged(self):
        """Whether the last run had the same settings and nothing changed since. Call it before a run."""
        self._before, stored = self._committed()
        return self._before == stored

    def renew(self, conn):
        """Write the new fingerprint, as the last step before ``conn`` commits the result of a run.

        None is written when somebody else changed the library since ``unchanged``: the run
        may not have seen that change, so the next one has to.
        """
        # This write also holds everybody else's back until the commit.
        conn.execute('DELETE FROM stats_cache WHERE key = ?', (FACE_CLUSTERING_KEY,))
        try:
            untouched = self._committed()[0] == self._before
        except sqlite3.OperationalError:  # without WAL a large write can lock readers out
            untouched = False
        if untouched:
            conn.execute('INSERT INTO stats_cache (key, value, updated_at) VALUES (?, ?, ?)',
                         (FACE_CLUSTERING_KEY, self._fingerprint(conn), time.time()))
