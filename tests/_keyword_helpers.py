"""Seed hierarchy assignments the way the viewer and a sidecar import write them."""
from db.keyword_hierarchy import (
    ImportVocabulary, assign_node, ensure_path, load_hierarchy_map, plan_path_import,
)
from db.transactions import savepoint


def photo_hierarchies(conn, photo_path):
    return load_hierarchy_map(conn, [photo_path]).get(photo_path, [])


def load_vocabulary(conn, photo_path):
    vocabulary = ImportVocabulary(has_table=True)
    vocabulary.load_batch(conn, [photo_path])
    return vocabulary


def assign_path(conn, photo_path, segments, *, source='user', created_by=None, imported_path=None):
    """Return ``(node_id, changed)``; the id is None for a sidecar path that is refused."""
    with savepoint(conn):
        if source == 'user':
            node_id = ensure_path(conn, segments)
            return node_id, assign_node(conn, photo_path, node_id, created_by=created_by)
        vocabulary = load_vocabulary(conn, photo_path)
        plan, _ = plan_path_import(conn, photo_path, ['|'.join(segments)], vocabulary)
        if not plan:
            return None, False
        vocabulary.prepare(photo_path, [(names, imported_path or path) for names, path in plan])
        vocabulary.apply(conn, created_by)
        return ensure_path(conn, segments), True
