"""Where a page of the culling feed ended, so that the next one starts there.

A page number counts groups in a list that shrinks with every confirm. A position belongs to one group,
``(key, tie)``: the value the feed ranks it by, then a value that orders equal keys. Neither rests on an id
a scan renumbers, so any process can resume a feed from it, on a list it computed itself.
"""

import base64
import hashlib
import json
from bisect import bisect_left
from typing import NamedTuple, Optional

NUMBER = (int, float)
_TIE_TYPES = ((int,), (str,), (str,))


class Position(NamedTuple):
    key: tuple
    tie: tuple


class InvalidCursor(ValueError):
    """The text is not a cursor this feed handed out."""


def digest(*parts):
    return hashlib.sha256(json.dumps(parts).encode()).hexdigest()


def stable_group_id(*parts):
    """48 bits of the digest: an integer JavaScript holds exactly."""
    return int(digest(*parts)[:12], 16)


def rank(positioned, reverse):
    """Sort ``(position, group)`` pairs in place. The direction is the key's alone: ties always run forward."""
    positioned.sort(key=lambda item: item[0].tie)
    positioned.sort(key=lambda item: item[0].key, reverse=reverse)


def _is_after(position, mark, reverse):
    if position.key != mark.key:
        return position.key < mark.key if reverse else position.key > mark.key
    return position.tie > mark.tie


def first_after(ranked, mark, reverse):
    """The index in a ranked list of the first group past ``mark``; None is its start."""
    if mark is None:
        return 0
    return bisect_left(ranked, True, key=lambda item: _is_after(item[0], mark, reverse))


def encode(position, feed, needs):
    """``needs`` is what a ``needs_comparisons`` list was ranked with, ``(needs by category, default)``, else None."""
    text = json.dumps({'feed': feed, 'key': position.key, 'tie': position.tie, 'needs': needs}, separators=(',', ':'))
    return base64.urlsafe_b64encode(text.encode()).decode()


def _typed(values, types):
    """``values`` as a tuple when it is a list of exactly these types (a bool is no number)."""
    if (not isinstance(values, list) or len(values) != len(types)
            or any(isinstance(value, bool) or not isinstance(value, kinds) for value, kinds in zip(values, types))):
        raise InvalidCursor('unexpected cursor content')
    return tuple(values)


def _refuse_constant(name):
    raise InvalidCursor(f'{name} is not a cursor value')


def decode(text, feed, key_types, has_needs) -> tuple[Position, Optional[tuple]]:
    """``(position, needs)`` of a cursor made for ``feed``. Raises ``InvalidCursor`` for anything else."""
    try:
        content = json.loads(base64.b64decode(text, altchars=b'-_', validate=True), parse_constant=_refuse_constant)
    except (ValueError, RecursionError) as ex:
        raise InvalidCursor('not a cursor') from ex
    if not isinstance(content, dict) or content.get('feed') != feed:
        raise InvalidCursor('the cursor belongs to another feed')
    position = Position(_typed(content.get('key'), key_types), _typed(content.get('tie'), _TIE_TYPES))
    if not has_needs:
        return position, None
    by_category, default = _typed(content.get('needs'), ((dict,), NUMBER))
    _typed(list(by_category.values()), (NUMBER,) * len(by_category))
    return position, (by_category, default)
