"""
Deliberate multi-frame sequence detection (exposure brackets).

A bracket is one subject captured at several exposures to cover a scene's
dynamic range. Burst detection cannot tell it apart from a run of competing
takes -- same subject, same second, near-identical framing -- so it groups the
set and promotes whichever frame happens to score highest, which for a bracket
is arbitrary: the under- and over-exposed frames were never candidates for
"best", they exist to be merged later. With the shipped `hide_bursts` default
that also means two frames in three vanish behind a representative chosen on the
wrong criterion.

This pass names those sets. The signal is the exposure ladder itself, derived
from values already stored per photo:

    EV = log2(N^2 / t) - log2(ISO / 100)

so an existing library is labelled by arithmetic over columns it already has.
The one input a scan has to have stored is the camera's own auto bracket flag
(EXIF ExposureMode), which lets a blown frame into its set. A run qualifies as a bracket when it
is long enough and its EVs -- sorted ascending, not taken in capture order,
since cameras commonly shoot the base exposure first -- form a ladder of
distinct exposures that spans a real difference and is evenly sized: a hand-held sequence through
changing light drifts, it does not step by a clean 1 or 2 stops each time.

`min_frames` defaults to 3 because two of those tests are vacuous on a pair:
sorted, a single step is trivially "one direction" and trivially even,
leaving only "two frames, moments apart, framed alike, a stop or more apart"
-- which is equally the description of a photographer dialling in a
correction and shooting again. See docs/CONFIGURATION.md for the current
measurements behind that default and the setting is left configurable for
libraries shot on 2-frame AEB.

Panoramas are detected separately, in `utils.panorama`, on geometric evidence
rather than on exposure. Both passes share the `sequence_*` columns but own
disjoint sets of rows: each makes the labels of its own `sequence_kind`s match
its result (`write_labels`) and numbers its own sets from 1 -- so the identity of a
set is the pair `(sequence_kind, sequence_group_id)`, and every reader must
filter by kind before grouping by id.
"""

import logging
import math
import sqlite3
from collections import defaultdict
from collections.abc import Iterable, Iterator, Set
from datetime import datetime
from itertools import chain, groupby

from db.connection import accounts_in_use, apply_pragmas
from db.made_from import leave_all_groups, stands_alone_paths
from db.sequence_overrides import get_sequence_overrides
from utils.date_utils import parse_date
from utils.selection import lead_columns_sql, pick_burst_lead

logger = logging.getLogger("facet.sequence")

BRACKET = 'bracket'

# EXIF ExposureMode of a frame the camera shot as part of an auto bracket.
AUTO_BRACKET_EXPOSURE_MODE = 2
# Index-only through `idx_exposure_mode` (db/schema.py).
_AUTO_BRACKET_PATHS_SQL = "SELECT path FROM photos WHERE exposure_mode = ?"

# HAVING condition over a group of photos: they are exactly one bracket.
ONE_WHOLE_BRACKET_SQL = f"MIN(sequence_kind IS '{BRACKET}') = 1 AND COUNT(DISTINCT sequence_group_id) = 1"

DEFAULTS = {
    'enabled': True,
    'max_gap_seconds': 3.0,
    'max_hamming': 10,
    'min_frames': 3,
    'min_step_stops': 0.5,
    'min_span_stops': 1.0,
    'step_tolerance_stops': 0.34,
}


def _compensation_offset(base_ev, frame_ev):
    """Stops of exposure compensation a frame sits at, relative to the base.

    Negated against raw EV on purpose. Photometric EV runs the other way -- a
    higher EV is a smaller aperture or faster shutter, so a *darker* frame --
    while every photographer reads a bracket the way the camera labels it, with
    -2 the dark frame and +2 the bright one. Storing the photometric sign put a
    "+1 EV" badge on the darker picture.
    """
    return round(base_ev - frame_ev, 2)


def exposure_value(f_stop, shutter_speed, iso):
    """EV for a frame, or None when any of the three values is unusable.

    `shutter_speed` is stored as TEXT holding decimal seconds ('0.0015625'), and
    every one of the three is nullable, so each conversion is guarded rather
    than assumed.
    """
    try:
        aperture = float(f_stop)
        seconds = float(shutter_speed)
        sensitivity = float(iso)
    except (TypeError, ValueError):
        return None
    if aperture <= 0 or seconds <= 0 or sensitivity <= 0:
        return None
    return math.log2(aperture * aperture / seconds) - math.log2(sensitivity / 100.0)


def ladder_gate_error(evs):
    """Whether ``evs`` can form a *forced* bracket, or the reason it cannot.

    Shared by the API's mark-as-bracket endpoint and this pass's own defensive
    re-check of a forced set (#162 finding B4): a forced bracket must never
    carry an EV-less member, so every candidate member's EV must already be
    resolved (``None`` filtered out or present as `None` in ``evs``) before this
    is called -- unlike the detected-run path, which tolerates gaps because
    `_load_photos` never admits an EV-less photo in the first place. Requiring
    *every* frame to have a usable, distinct EV keeps "every member of a
    bracket has an offset" true unconditionally, which the export/culling code
    already assumes.

    Rounding the raw EVs to 2dp is not enough: `_compensation_offset` rounds
    the *difference* between a frame and the base, so two EVs that are
    distinct at 2dp (10.0049, 10.0051) can still round to the same stored
    offset once the base is subtracted. On an odd ladder `_base_frame` always
    centres on the single middle rung, but on an even ladder it can pick
    *either* rung adjacent to the centre (clipping and, failing that, capture
    order decide) -- so this checks the offsets that would result from both
    candidates and rejects a collision against either, since either is what
    the pass might actually write.
    """
    if len(evs) < 2:
        return 'need at least 2 frames'
    if any(ev is None for ev in evs):
        return 'every frame needs exposure metadata to form a ladder'
    if len({round(ev, 2) for ev in evs}) != len(evs):
        return 'frames share one exposure — not a bracket'
    ladder = sorted(evs)
    middle = len(ladder) // 2
    base_candidates = (ladder[middle],) if len(ladder) % 2 else \
        (ladder[middle - 1], ladder[middle])
    for base_ev in base_candidates:
        offsets = {_compensation_offset(base_ev, ev) for ev in evs}
        if len(offsets) != len(evs):
            return 'frames would collide on the same offset once written'
    return None


def _hamming(hash_a, hash_b):
    """Bit distance between two hex pHash strings; a large value when either is missing."""
    if not hash_a or not hash_b:
        return 999
    try:
        return bin(int(hash_a, 16) ^ int(hash_b, 16)).count('1')
    except ValueError:
        return 999


def _framed_alike(previous, candidate, settings, marked):
    """Whether `candidate` shows what the run `previous` ends shows.

    `marked` holds the run's frames the camera marked as auto bracket. Between two
    such frames the pHash of a frame several stops over says nothing: it is as far
    from the base frame's as an unrelated photo's. So a marked frame may match any
    marked frame of the run, and two cases pass without a match:

    - a frame with blown highlights, brighter than every marked frame before it;
    - a frame darker than every marked frame before it, when all of those are blown
      (a set shot bright-first has nothing to compare with yet).

    The exposure has to agree because `highlight_clipped` alone is weak evidence: a
    bright sky sets it too, on the first frame of another scene's set.
    """
    limit = settings['max_hamming']
    if _hamming(previous['phash'], candidate['phash']) <= limit:
        return True
    if not (previous['auto_bracket'] and candidate['auto_bracket']):
        return False
    if any(_hamming(frame['phash'], candidate['phash']) <= limit for frame in marked):
        return True
    if candidate['highlight_clipped'] and all(candidate['ev'] < frame['ev'] for frame in marked):
        return True
    return all(frame['highlight_clipped'] and candidate['ev'] > frame['ev'] for frame in marked)


def _extends_run(previous, candidate, settings, marked):
    """Whether `candidate` continues the run `previous` ends.

    Same body, taken moments later, framed the same, at a materially different
    exposure. The exposure change is what separates a bracket from a burst: two
    frames of a burst sit at the same EV.
    """
    if candidate['camera_model'] != previous['camera_model']:
        return False
    if previous['captured_at'] is None or candidate['captured_at'] is None:
        return False
    gap = (candidate['captured_at'] - previous['captured_at']).total_seconds()
    if gap < 0 or gap > settings['max_gap_seconds']:
        return False
    if not _framed_alike(previous, candidate, settings, marked):
        return False
    return abs(candidate['ev'] - previous['ev']) >= settings['min_step_stops']


def _starts_next_set(previous, candidate, marked, settings):
    """Whether `candidate` opens a second auto bracket shot straight after the first.

    Two sets of one scene shot within `max_gap_seconds` are framed alike, so only
    the exposure can separate them. A frame less than one minimum step from a rung
    already shot is not a new rung of this ladder. Only the `marked` frames of the
    run count: a plain shot taken before the set is not one of its rungs.
    """
    if not (previous['auto_bracket'] and candidate['auto_bracket']):
        return False
    return any(abs(candidate['ev'] - frame['ev']) < settings['min_step_stops'] for frame in marked)


def _is_bracket(run, settings):
    """Whether a run's exposure ladder looks deliberate rather than incidental.

    Judged on the EVs sorted ascending, not on capture order: cameras commonly
    shoot the base exposure first (Sony's "Bracket order 0->-->+", also offered
    by Canon and Nikon), so a 0/-1/+1 set arrives as steps [-1, +2] in capture
    order and would be rejected as non-monotonic even though it is a clean
    ladder. Sorting first makes the test order-independent; a repeated EV (two
    frames at one exposure plus a distinct rung) still fails it, because a
    sorted step of zero is neither a positive step nor a distinct rung.
    """
    if len(run) < settings['min_frames']:
        return False
    evs = sorted(p['ev'] for p in run)
    steps = [b - a for a, b in zip(evs, evs[1:])]
    if not all(s >= settings['min_step_stops'] for s in steps):
        return False
    if evs[-1] - evs[0] < settings['min_span_stops']:
        return False
    return max(steps) - min(steps) <= settings['step_tolerance_stops']


def _find_bracket_runs(photos: Iterable[dict], settings: dict) -> Iterator[list[dict]]:
    """Yield qualifying runs without keeping the rest of the library."""
    current: list[dict] | None = []
    previous = None
    exposures: set[float] = set()
    marked: list[dict] = []  # this run's frames the camera marked as auto bracket
    for photo in photos:
        if previous is not None and (not _extends_run(previous, photo, settings, marked)
                                     or _starts_next_set(previous, photo, marked, settings)):
            if current and _is_bracket(current, settings):
                yield current
            current = []
            exposures.clear()
            marked.clear()
        previous = photo
        if photo['auto_bracket']:
            marked.append(photo)
        if current is None:
            continue
        if photo['ev'] in exposures and settings['min_step_stops'] > 0:
            # A repeated exposure makes this entire ladder impossible. Keep
            # checking adjacent frames until its real boundary; its tail is
            # not a new bracket, even if the last few exposures are distinct.
            current = None
            exposures.clear()
            continue
        exposures.add(photo['ev'])
        current.append(photo)
    if current and _is_bracket(current, settings):
        yield current


def _offsets(run: list[dict]) -> dict[str, float]:
    """Keep only the labels to write once a ladder has been resolved."""
    base_ev = _base_frame(run)['ev']
    return {p['path']: _compensation_offset(base_ev, p['ev']) for p in run}


def _clipped_ends(photo):
    """How many of the two histogram ends a frame has blown, or None if unmeasured.

    A frame the technical pass never saw carries NULL in both columns, which is
    not the same as a clean histogram: counting that as zero would let an
    unanalysed frame out-rank a measured one on evidence it does not have.
    """
    shadow, highlight = photo['shadow_clipped'], photo['highlight_clipped']
    if shadow is None and highlight is None:
        return None
    return (shadow or 0) + (highlight or 0)


def _metered_frame(brighter, darker):
    """Which of two equally central rungs the set was metered on.

    An even ladder has no middle rung, so position cannot answer this and the
    frames themselves have to. The base exposure is the one that holds the
    scene; the rungs either side of it are the ones pushed far enough to blow an
    end of the histogram. Where either frame was never measured, or both blew as
    many ends as the other, capture order decides -- a camera fires the metered
    frame first.

    Only ever a heuristic: which rung of a two-frame set the camera metered is
    not recorded anywhere in the stored EXIF, so this reads the outcome rather
    than the intent. See `min_frames` in docs/CONFIGURATION.md.
    """
    bright_clipping = _clipped_ends(brighter)
    dark_clipping = _clipped_ends(darker)
    if None not in (bright_clipping, dark_clipping) and bright_clipping != dark_clipping:
        return brighter if bright_clipping < dark_clipping else darker
    return min((brighter, darker), key=lambda p: (p['captured_at'], p['path']))


def _base_frame(run):
    """The frame a bracket is centred on: the rung its EV offsets are measured from.

    Chosen by where a frame sits on the ladder rather than by how it scored. The
    base is a property of how the set was shot, not of how the frames came out
    -- picking the best-scoring one would reintroduce exactly the arbitrariness
    this pass exists to remove.

    An odd ladder has one middle rung and that is the base, unconditionally: a
    symmetric (-2, 0, +2) set still centres on its middle frame. An even ladder
    has two rungs equally far from centre, and taking the higher photometric EV
    of them -- which is the *darker* frame -- put offset zero on the wrong one.
    A pair shot as (-3, 0) came out labelled base at -3 and "+3" on the metered
    frame, while the same pair shot as (0, +3) came out right, so the rule was
    correct in one direction and inverted in the other.
    """
    ladder = sorted(run, key=lambda p: p['ev'])
    middle = len(ladder) // 2
    if len(ladder) % 2:
        return ladder[middle]
    return _metered_frame(ladder[middle - 1], ladder[middle])


# A module constant so a test can plan the real statement. Every column it names is in
# `idx_date_asc_cover` (db/schema.py), whose leading pair is `(date_taken, path)`, so the
# read is index-only and the ORDER BY needs no sorter. The ORDER BY is a total order
# (`path` is unique), so the result never depends on which plan SQLite picks.
_PHOTO_COLUMNS_SQL = (
    "SELECT path, date_taken, camera_model, f_stop, shutter_speed, iso, phash, "
    "shadow_clipped, highlight_clipped "
    "FROM photos"
)
_LOAD_PHOTOS_SQL = _PHOTO_COLUMNS_SQL + " WHERE date_taken IS NOT NULL ORDER BY date_taken, path"


def _load_photos(conn: sqlite3.Connection, *, forced_only: bool = False) -> Iterator[dict]:
    """Photos with usable EV and time. Only the detector needs capture order."""
    # Corrections are read after detection. Revisit only those paths by key,
    # including forced sets the chronological detector missed entirely.
    alone = set()
    auto_bracket = {row['path'] for row in conn.execute(_AUTO_BRACKET_PATHS_SQL, (AUTO_BRACKET_EXPOSURE_MODE,))}
    if forced_only:
        rows = conn.execute(
            _PHOTO_COLUMNS_SQL + " WHERE path IN "
            "(SELECT photo_path FROM photo_sequence_overrides WHERE sequence_kind = ?)",
            (BRACKET,))
    else:
        # A photo made from a bracket would be a step of it. One the user put in a set by hand stays there.
        alone = stands_alone_paths(conn)
        rows = conn.execute(_LOAD_PHOTOS_SQL)
    for row in rows:
        if row['path'] in alone:
            continue
        ev = exposure_value(row['f_stop'], row['shutter_speed'], row['iso'])
        if ev is None:
            continue
        captured_at = parse_date(row['date_taken'])
        if captured_at is None:
            continue
        yield {
            'path': row['path'],
            'camera_model': row['camera_model'],
            'phash': row['phash'],
            'captured_at': captured_at,
            'ev': ev,
            'auto_bracket': row['path'] in auto_bracket,
            'shadow_clipped': row['shadow_clipped'],
            'highlight_clipped': row['highlight_clipped'],
        }


def _wholly_bracketed_groups(conn):
    """Burst groups whose members are exactly one bracket.

    The condition a promotion is made under, so asking it before and after a
    relabel says which groups were centred on a base frame and which still are.
    A group that merely *contains* a bracket was never promoted -- its lead stays
    where scoring put it -- so answering that with "any member is bracketed"
    would demote a group nothing had touched, every re-run.
    """
    return {
        row['burst_group_id'] for row in conn.execute(
            "SELECT burst_group_id FROM photos WHERE burst_group_id IS NOT NULL "
            f"GROUP BY burst_group_id HAVING {ONE_WHOLE_BRACKET_SQL}")
    }


# One id and two copies of the lead path per group, below SQLite's 999-variable floor.
_LEAD_BATCH = 300


def _set_burst_leads(conn: sqlite3.Connection, groups: Set[int], *, promote: bool) -> None:
    """Choose and write one lead per group, without a query per burst.

    Order by the same offset/path pair as the old single-burst lookup. For
    lapsed brackets, capture order breaks ties in pick_burst_lead as in process_bursts.
    The IN predicates use idx_burst_members even when few groups have changed.
    """
    ordered = sorted(groups)
    for start in range(0, len(ordered), _LEAD_BATCH):
        batch = ordered[start:start + _LEAD_BATCH]
        marks = ','.join('?' * len(batch))
        if promote:
            columns = 'burst_group_id, path'
            order = 'ABS(COALESCE(sequence_ev_offset, 0)), path'
        else:
            columns = f'burst_group_id, path, {lead_columns_sql(accounts_in_use())}'
            order = 'date_taken, path'
        members = conn.execute(
            f"SELECT {columns} FROM photos WHERE burst_group_id IN ({marks}) "
            f"ORDER BY burst_group_id, {order}", batch)
        leads = []
        for _, rows in groupby(members, key=lambda row: row['burst_group_id']):
            lead = next(rows) if promote else pick_burst_lead([dict(row) for row in rows])
            leads.append(lead['path'])
        # Paths are unique across bursts. Read the whole batch before changing
        # photos so the SELECT never sees its own writes.
        # A no-op UPDATE still rewrites a photo's inline embeddings. Usually
        # all leads are already correct when detection runs again.
        if leads:
            wanted = "path IN (" + ','.join('?' * len(leads)) + ")"
            conn.execute(
                f"UPDATE photos SET is_burst_lead = ({wanted}) "
                f"WHERE burst_group_id IN ({marks}) AND is_burst_lead IS NOT ({wanted})",
                leads + batch + leads)


def _promote_bracket_leads(conn, previously_promoted=frozenset()):
    """Point `is_burst_lead` at the base frame of every wholly-bracketed burst.

    Only touches burst groups whose members are exactly one bracket. Where a
    burst mixes a bracket with other frames the lead stays where scoring put it:
    there the competing takes are real, and the base frame has no claim to
    represent them.

    A group this pass no longer recognises as a bracket -- corrected EXIF, a
    tightened threshold -- has its scored lead restored. Leaving the earlier
    promotion in place would keep pointing "best of burst" at a frame nothing
    now says is the base, and only a full rescan would ever correct it.
    """
    still_bracketed = _wholly_bracketed_groups(conn)
    lapsed = previously_promoted - still_bracketed
    _set_burst_leads(conn, still_bracketed, promote=True)
    _set_burst_leads(conn, lapsed, promote=False)
    return len(still_bracketed), len(lapsed)


def load_overrides(conn):
    """Sticky overrides for this pass: the forced runs by key.

    Reads the one shared reader, `db.sequence_overrides.get_sequence_overrides`,
    and derives its own forced set scoped to this pass's own kind. Unlike
    `utils.panorama.load_overrides`, a generic (`sequence_kind IS NULL`)
    suppression is never read here: that row means "this is not a panorama",
    not "this is not a bracket", so a false HDR panorama the user suppressed
    must stay free to be detected as a bracket. Only this pass's own
    `kind='bracket'` forced rows are read.
    """
    overrides = get_sequence_overrides(conn)
    forced = defaultdict(list)
    for path, row in overrides.items():
        if row['sequence_kind'] == BRACKET:
            forced[row['override_group_key']].append(path)
    return forced


def resolve_runs(runs: list[dict[str, float]], photos_by_path: dict, forced: dict) -> tuple[list[dict[str, float]], set[str]]:
    """Detected path-to-offset maps reconciled with sticky bracket overrides.

    The choke point where the two meet, mirroring `utils.panorama.resolve_segments`:
    a forced set displaces any detected run it overlaps. Unlike that pass,
    there is no suppression to apply here -- see `load_overrides`.

    A forced set is re-validated here with the same ladder gate the API itself
    enforces (finding B4) -- EXIF can change or a member can be deleted between
    the API mark and this pass. `photos_by_path` already excludes any photo
    `_load_photos` could not resolve an EV or a capture time for, so a member
    missing from it is detected explicitly: rather than silently drop that one
    path and gate-check whatever remains (which can still pass the ladder and
    write a partial set), the whole forced set is skipped and every one of its
    original paths -- including the unloadable one -- is reported back as
    evaluated, so the caller stamps `applied_at` on all of them and none stays
    pending forever waiting for a member that no longer exists.
    """
    forced_runs = []
    applied_paths: set[str] = set()
    evaluated_paths: set[str] = set()
    for key in sorted(forced):
        member_paths = forced[key]
        missing = [p for p in member_paths if p not in photos_by_path]
        if missing:
            logger.info(
                "Forced bracket %s skipped: member(s) not loadable: %s",
                key, ', '.join(sorted(missing)))
            evaluated_paths.update(member_paths)
            continue
        run = [photos_by_path[p] for p in member_paths]
        error = ladder_gate_error([p['ev'] for p in run])
        if error:
            logger.info("Forced bracket %s skipped: %s", key, error)
            continue
        run = sorted(run, key=lambda p: p['path'])
        forced_runs.append(_offsets(run))
        applied_paths.update(p['path'] for p in run)

    resolved = [offsets for offsets in runs if applied_paths.isdisjoint(offsets)]
    return resolved + forced_runs, applied_paths | evaluated_paths


def write_labels(conn: sqlite3.Connection, kinds: tuple[str, ...],
                 labels: dict[str, tuple[int | None, str | None, float | None, int]]) -> None:
    """Make ``labels`` the only rows of ``kinds``, writing just the rows that differ.

    The bracket and the panorama pass both write their sets here, each with its own ``kinds``.
    A row of those kinds that is in no set any more loses its whole label, ``is_sequence_lead``
    included, for a bracket too. An UPDATE that changes nothing still rewrites a photo's inline
    embeddings, and nearly every label is already right when a pass runs again. The caller owns
    the transaction, so a stop leaves the labels of the previous run whole.

    Args:
        conn: Connection holding the caller's transaction
        kinds: The ``sequence_kind`` values the calling pass owns
        labels: ``path`` to ``(group id, kind, ev offset, is_sequence_lead)``; the rows that lose
            their label are added to it
    """
    marks = ','.join('?' * len(kinds))
    for (path,) in conn.execute(f"SELECT path FROM photos WHERE sequence_kind IN ({marks})", kinds):
        labels.setdefault(path, (None, None, None, 0))
    written = conn.executemany(
        "UPDATE photos SET sequence_group_id = ?, sequence_kind = ?, sequence_ev_offset = ?, "
        "is_sequence_lead = ? WHERE path = ? AND (sequence_group_id IS NOT ? OR sequence_kind IS NOT ? "
        "OR sequence_ev_offset IS NOT ? OR is_sequence_lead IS NOT ?)",
        ((*label, path, *label) for path, label in labels.items())).rowcount
    logger.info("Sequence labels (%s): %d rows changed", ', '.join(kinds), written)


def detect_sequences(db_path, config_path=None):
    """Label exposure brackets across the library and centre each on its base frame.

    Always a whole-library pass: a run is defined by its chronological
    neighbours, so a photo cannot be classified without them and there is no
    honest incremental form. It is cheap enough not to need one -- pure
    arithmetic over stored columns, no image decode and no model.

    Args:
        db_path: Path to the SQLite database
        config_path: Path to scoring_config.json (optional)
    """
    from config import ScoringConfig

    settings = dict(DEFAULTS)
    settings.update(ScoringConfig(config_path, validate=False).get_sequence_detection_settings())
    if not settings.get('enabled', True):
        logger.info("Sequence detection disabled in config.")
        return

    with sqlite3.connect(db_path) as conn:
        apply_pragmas(conn)
        conn.row_factory = sqlite3.Row
        photos = _load_photos(conn)
        first = next(photos, None)
        if first is None:
            logger.info("No photos with a usable exposure triplet found.")
            return

        logger.info(
            "Sequence detection (gap<=%ss, phash<=%d, >=%d frames, "
            "step>=%.2f stops, span>=%.2f, step spread<=%.2f)...",
            settings['max_gap_seconds'], settings['max_hamming'],
            settings['min_frames'], settings['min_step_stops'],
            settings['min_span_stops'], settings['step_tolerance_stops'],
        )

        runs = [_offsets(run) for run in _find_bracket_runs(chain((first,), photos), settings)]

        # A forced set (#162 "mark as bracket") displaces any detected run it
        # overlaps, the same "manual wins" rule `utils.panorama.resolve_segments`
        # applies to its own two kinds. Re-validated here rather than trusted:
        # see `resolve_runs`.
        # Read before the write lock too, as it was before the lock moved: it scans
        # every burst member, which on a cold cache outlasts the viewer's 5 s busy
        # timeout, and the bracket labels it reads are written only by this pass.
        previously_promoted = _wholly_bracketed_groups(conn)
        # Only take the write lock after the library read. A correction must
        # not be replaced between looking up its members and stamping them.
        conn.execute("BEGIN IMMEDIATE")
        forced = load_overrides(conn)
        forced_photos = {p['path']: p for p in _load_photos(conn, forced_only=True)} if forced else {}
        runs, applied_paths = resolve_runs(runs, forced_photos, forced)

        # Scoped to this pass's own kind. Clearing the rows of every kind would wipe
        # the panorama pass's labels on each bracket run, and vice versa: the two
        # passes share these columns but own disjoint sets of rows.
        # Numbered from 1 within this kind; see the module docstring on why the
        # set identity is (sequence_kind, sequence_group_id) and not the id alone.
        write_labels(conn, (BRACKET,), {
            path: (group_id, BRACKET, offset, 0)
            for group_id, run in enumerate(runs, start=1) for path, offset in run.items()})

        promoted, demoted = _promote_bracket_leads(conn, previously_promoted)
        # Only the forced rows this run actually wrote -- a skipped forced set's
        # override rows stay pending so the next run retries them once the
        # underlying data is fixed. Stamped rather than deleted: the row is what
        # keeps the correction applied on later passes, only its *pending*
        # status ends here (mirrors `utils.panorama.detect_panoramas`).
        if applied_paths:
            now = datetime.now().isoformat()
            conn.executemany(
                "UPDATE photo_sequence_overrides SET applied_at = ? "
                "WHERE photo_path = ? AND applied_at IS NULL",
                [(now, path) for path in applied_paths],
            )
        leave_all_groups(conn)
        conn.commit()

    from db.file_state import reassign_gone_leads
    reassign_gone_leads(db_path)

    framed = sum(len(r) for r in runs)
    logger.info(
        "Found %d bracket sets (%d frames); re-centred %d burst groups on their base frame, "
        "handed %d back to scoring", len(runs), framed, promoted, demoted)
    return {'sets': len(runs), 'frames': framed, 'promoted': promoted, 'demoted': demoted}
