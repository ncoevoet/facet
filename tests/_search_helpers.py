"""Vectors and the sqlite-vec index shared by the search tests."""

import contextlib
import math

import numpy as np

from db import DEFAULT_DB_PATH
from db.connection import get_connection


def unit_vector(cos: float, dimension: int) -> np.ndarray:
    """A unit vector whose similarity to the query ``unit_vector(1.0, dimension)`` is exactly ``cos``."""
    vector = np.zeros(dimension, dtype=np.float32)
    vector[:2] = cos, math.sqrt(1.0 - cos * cos)
    return vector


@contextlib.contextmanager
def photos_vec_table(prefix: str, dimension: int):
    """``photos_vec`` over the photos below ``prefix``, dropped again at the end."""
    with get_connection(DEFAULT_DB_PATH, row_factory=False) as conn:
        assert conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'photos_vec'").fetchone() is None
        conn.execute(f"CREATE VIRTUAL TABLE photos_vec USING vec0("
                     f"path TEXT PRIMARY KEY, embedding float[{dimension}] distance_metric=cosine)")
        conn.executemany(
            "INSERT INTO photos_vec (path, embedding) VALUES (?, ?)",
            conn.execute("SELECT path, clip_embedding FROM photos WHERE path LIKE ?", (prefix + "%",)).fetchall())
        conn.commit()
    try:
        yield
    finally:
        with get_connection(DEFAULT_DB_PATH, row_factory=False) as conn:
            conn.execute("DROP TABLE IF EXISTS photos_vec")
            conn.commit()
