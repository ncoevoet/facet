"""Logical review authority over an explicitly authorized physical metadata target."""
from api import logical_reviews
from api.db_helpers import _label_scope
from db.metadata_edits import reviewed_paths
from db.metadata_provenance import photo_provenance


def attach(conn, rows, user_id, *, reviewed):
    """Give each grouped row the review of its group; ``reviewed`` also says whether one was made.

    Only a metadata export reads that answer, and it costs a read per group.
    """
    if not rows:
        return
    states = {}
    made = {}
    for path, row in rows.items():
        member = conn.execute('SELECT asset_id FROM logical_asset_members WHERE photo_path=?', (path,)).fetchone()
        if member is None:
            continue
        key = member[0]
        if key not in states:
            states[key] = logical_reviews.read(conn, key, user_id)
            if reviewed:
                made[key] = _reviewed(conn, states[key], user_id)
        state = states[key]
        row.update(state['values'])
        if reviewed:
            row['reviewed'] = made[key]
        row['_logical_review'] = state


def _reviewed(conn, state, user_id):
    """A review of the group itself, now or before a reset, or else of the file whose review the group takes.

    ``revision`` counts every change this account made to the group review and is kept
    by a reset, which removes the values.
    """
    if state['revision']:
        return True
    source = {**state['values'], 'path': state['source_path']}
    return bool(reviewed_paths(conn, [source], _label_scope(user_id)))


def guard(row):
    state = row.get('_logical_review')
    return {key: state[key] for key in ('asset_id', 'group_revision', 'revision', 'input_token')} if state else None


def provenance(conn, row, user_id, personal):
    options = dict(review_user_id=user_id if personal else None, values=row, personal=personal)
    result = photo_provenance(conn, row['path'], **options)
    state = row.get('_logical_review')
    if not state:
        return result
    source = state['source_path']
    inherited = {item['field']: item for item in photo_provenance(conn, source, **options)['review']} if source else {}
    for item in result['review']:
        origin = state['origins'][item['field']]
        if origin == 'file' and item['field'] in inherited:
            item.update(inherited[item['field']])
        else:
            item.update(source='local' if origin in ('user', 'agent') else 'unrecorded', changed_at=None, source_at=None)
    return result


def representation(conn, path, user_id):
    """Bind collection delivery to an authorized group, without disclosing partial groups."""
    from fastapi import HTTPException
    member = conn.execute('SELECT asset_id FROM logical_asset_members WHERE photo_path=?', (path,)).fetchone()
    if member is None:
        return None
    try:
        state = logical_reviews.read(conn, member[0], user_id)
    except HTTPException as error:
        if error.status_code == 404:
            return None
        raise
    return {key: state[key] for key in ('asset_id', 'group_revision')}
