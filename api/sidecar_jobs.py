"""One admitted sidecar export per library, with cross-worker private receipts.

The existing OS library lock owns admission and crash recovery. JSON receipts
are diagnostic state, not a second source of lock ownership. Plans and receipts stay private in the library cache; request credentials
are never persisted; cancellation stops between complete files.
"""
from contextlib import suppress
import json
import logging
import os
import re
from pathlib import Path
import tempfile
import threading
import time
from typing import Final
from uuid import UUID, uuid4

from api.models.sidecar_jobs import SidecarJobPlan, SidecarJobRecord
from processing.xmp_export import UnrestorableDateError

logger = logging.getLogger(__name__)
_KIND = 'sidecar-export:'
_TERMINAL = {'completed', 'cancelled', 'failed', 'interrupted'}
METADATA_REPAIR_MESSAGE = 'Existing metadata needs repair before exporting'
WRITE_FAILURE_MESSAGE = 'Failed to write metadata; check server logs'
EXIFTOOL_UPGRADE_MESSAGE = 'ExifTool 13.23 to 13.27 corrupts XMP sidecars; upgrade to 13.28 or newer'
_STOPPED_MESSAGE = 'Export stopped unexpectedly; inspect server logs and retry remaining photos'
PREVIEW_CHANGED_MESSAGE = 'Export conditions changed; inspect a new preview before continuing'
# Stable codes the client maps to translated text; the English messages stay for API and agent callers.
METADATA_REPAIR_CODE: Final = 'metadata_repair'
_ERROR_CODES = {METADATA_REPAIR_MESSAGE: METADATA_REPAIR_CODE, WRITE_FAILURE_MESSAGE: 'write_failed',
                EXIFTOOL_UPGRADE_MESSAGE: 'exiftool_upgrade', _STOPPED_MESSAGE: 'stopped',
                PREVIEW_CHANGED_MESSAGE: 'preview_changed'}
UNRESTORABLE_DATE_CODE: Final = 'unrestorable_date'
_UNRESTORABLE_DATE_MESSAGE = '{name}: ' + UnrestorableDateError.MESSAGE
_UNRESTORABLE_DATE = re.compile(re.escape(_UNRESTORABLE_DATE_MESSAGE).replace(r'\{name\}', '(?P<name>.*)')
                                .replace(r'\{value\}', '(?P<value>.*)'), re.DOTALL)
# Room for that sentence with the longest date and file name (255 characters).
_MAX_ERROR_LENGTH = 500


_RECEIPT_RETRY_SECONDS = 0.01
_RECEIPT_MISSING_SECONDS = 0.04
_RECEIPT_LOCKED_SECONDS = 2.0
# ERROR_SHARING_VIOLATION, and ERROR_UNABLE_TO_REMOVE_REPLACED: the receipt could not be replaced and is unchanged.
_RECEIPT_HELD_ERRORS = (32, 1175)


class JobNotFound(LookupError):
    """No export job or plan with this ID belongs to the caller."""


class ReceiptBusy(Exception):
    """Another program holds the receipt open; the job may well exist, so ask again."""


class ExportConditionsChanged(RuntimeError):
    """A confirmed job must stop before writing another changed file."""


class ExportCancelled(RuntimeError):
    """Cooperative validation cancellation, before writing the next file."""


class ConfirmationRequired(ValueError):
    """Confirmed operations require a fresh preview, never legacy blind retry."""


def unrestorable_date_message(ex: UnrestorableDateError, name: str) -> str:
    """The refusal of the photo with the file name ``name``, as an answer or a receipt gives it."""
    return _UNRESTORABLE_DATE_MESSAGE.format(name=name, value=ex.value)


def _directory(db_path):
    from facet import _library_lock_path
    directory = Path(_library_lock_path(db_path)).parent / 'sidecar-jobs'
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    return directory


def _path(db_path, job_id):
    try:
        if str(UUID(job_id)) != job_id:
            raise ValueError('invalid job ID')
    except (ValueError, TypeError, AttributeError) as ex:
        raise JobNotFound('Export job not found') from ex
    return _directory(db_path) / (job_id + '.json')


def _write(path, state, held_wait=None):
    # NamedTemporaryFile is closed before replace for Windows. Both files are
    # confined to the app-owned cache folder; the mode keeps receipts private.
    fd, temporary = tempfile.mkstemp(dir=path.parent, suffix='.tmp')
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as handle:
            json.dump(state, handle, ensure_ascii=False)
        _replace_receipt(temporary, path, held_wait)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def _write_progress(path, state):
    """A held receipt neither stops nor delays an export: the next write brings it up to date."""
    try:
        _write(path, state, held_wait=[0])
    except OSError as ex:
        if getattr(ex, 'winerror', None) not in _RECEIPT_HELD_ERRORS:
            raise


def _wait_for_receipt(attempt, held_wait=None):
    """``attempt()``, again and again while Windows says that the receipt is missing or in use.

    While progress is published its name can be missing for an instant, so a reader must
    not call the job unknown at once. A virus scanner or a backup can hold it for longer.
    ``held_wait`` is a list with the seconds left for held receipts, which several calls can share.
    """
    held = held_wait or [_RECEIPT_LOCKED_SECONDS]
    left = {2: [_RECEIPT_MISSING_SECONDS]} | dict.fromkeys(_RECEIPT_HELD_ERRORS, held)
    while True:
        try:
            return attempt()
        except OSError as ex:
            wait = left.get(getattr(ex, 'winerror', None), [0])
            if wait[0] <= 0:
                raise
            time.sleep(_RECEIPT_RETRY_SECONDS)
            wait[0] -= _RECEIPT_RETRY_SECONDS


def _replace_receipt(temporary, path, held_wait=None):
    if os.name != 'nt':
        os.replace(temporary, path)
        return
    import ctypes
    from ctypes import wintypes

    # MoveFileEx (os.replace) can refuse an existing destination held open by
    # a status reader. ReplaceFile opens that destination with delete sharing
    # and preserves its private ACL while publishing the replacement snapshot.
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    replace = kernel.ReplaceFileW
    replace.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.LPCWSTR,
                        wintypes.DWORD, wintypes.LPVOID, wintypes.LPVOID]
    replace.restype = wintypes.BOOL

    def publish():
        if replace(str(path), str(temporary), None, 0, None, None):
            return
        error = ctypes.get_last_error()
        # ERROR_FILE_NOT_FOUND: initial publication has no destination.
        # ERROR_UNABLE_TO_MOVE_REPLACEMENT(_2): without a backup name the old
        # receipt has already left its name, so only the temporary holds the data.
        if error not in (2, 1176, 1177):
            raise ctypes.WinError(error)
        os.replace(temporary, path)

    _wait_for_receipt(publish, held_wait)


def _open_receipt(path, held_wait=None):
    """Read an immutable receipt snapshot without blocking atomic replacement."""
    if os.name != 'nt':
        return path.open(encoding='utf-8')
    import ctypes
    from ctypes import wintypes
    import msvcrt

    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    create = kernel.CreateFileW
    create.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                       wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    create.restype = wintypes.HANDLE
    close = kernel.CloseHandle
    close.argtypes = [wintypes.HANDLE]
    close.restype = wintypes.BOOL
    # GENERIC_READ; SHARE_READ | SHARE_WRITE | SHARE_DELETE; OPEN_EXISTING.
    # Python's ordinary Windows open omits SHARE_DELETE, so a concurrent poll
    # can otherwise prevent the worker's os.replace from publishing progress.
    def open_existing():
        handle = create(str(path), 0x80000000, 0x7, None, 3, 0x80, None)
        if handle == wintypes.HANDLE(-1).value:
            raise ctypes.WinError(ctypes.get_last_error())
        return handle

    handle = _wait_for_receipt(open_existing, held_wait)
    try:
        fd = msvcrt.open_osfhandle(handle, os.O_RDONLY)
    except BaseException:
        close(handle)
        raise
    # open_osfhandle transfers ownership; the stream now closes the OS handle.
    try:
        return os.fdopen(fd, encoding='utf-8')
    except BaseException:
        os.close(fd)
        raise


def _public(state, *, cancel_requested):
    result = {key: value for key, value in state.items() if key not in {'owner', 'retry'}}
    # Older receipts can contain raw exception text, including server paths.
    # An unrestorable-date refusal is a fixed sentence with the file name and the date in it.
    refused_date = _UNRESTORABLE_DATE.fullmatch(result.get('first_error') or '')
    if result.get('first_error') and not refused_date and result['first_error'] not in _ERROR_CODES:
        result['first_error'] = WRITE_FAILURE_MESSAGE
    code = UNRESTORABLE_DATE_CODE if refused_date else _ERROR_CODES.get(result.get('first_error'))
    return result | {'first_error_code': code, 'first_error_value': refused_date['value'] if refused_date else None,
                     'first_error_source_name': refused_date['name'] if refused_date else None,
                     'cancel_requested': cancel_requested}


def _read(path, held_wait=None):
    try:
        with _open_receipt(path, held_wait) as handle:
            state = json.load(handle)
        if not isinstance(state, dict):
            raise ValueError('invalid job record')
        return state
    except (OSError, ValueError) as ex:
        if getattr(ex, 'winerror', None) in _RECEIPT_HELD_ERRORS:
            raise ReceiptBusy('Export receipt is in use by another program') from ex
        raise JobNotFound('Export job not found') from ex


def _record(path, held_wait=None):
    """One strict receipt boundary for status, history, pruning and retries."""
    try:
        state = SidecarJobRecord.model_validate(_read(path, held_wait)).model_dump()
        if state['id'] != path.stem:
            raise ValueError('Receipt ID does not match its filename')
        return state
    except ValueError as ex:
        raise JobNotFound('Export job not found') from ex


def _owned(db_path, job_id, owner):
    path = _path(db_path, job_id)
    state = _record(path)
    if state['owner'] != owner:
        raise JobNotFound('Export job not found')
    return path, state


def status(db_path, job_id, owner):
    from facet import library_job_holder
    path, state = _owned(db_path, job_id, owner)
    if state['state'] not in _TERMINAL:
        holder = library_job_holder(db_path)
        if not holder or holder.get('kind') != _KIND + job_id:
            # Reread after probing: the worker may have just published its
            # terminal receipt and released the lock. Never overwrite it here.
            _, state = _owned(db_path, job_id, owner)
            if state['state'] not in _TERMINAL:
                state['state'] = 'interrupted'
    return _public(state, cancel_requested=path.with_suffix('.cancel').exists())


def cancel(db_path, job_id, owner):
    path, state = _owned(db_path, job_id, owner)
    if state['state'] not in _TERMINAL:
        fd = os.open(path.with_suffix('.cancel'), os.O_WRONLY | os.O_CREAT, 0o600)
        os.close(fd)
    return status(db_path, job_id, owner)


def _owned_receipts(db_path, owner):
    """This principal's receipts, newest first, without the malformed ones and those another program holds."""
    receipts, held_wait = [], [_RECEIPT_LOCKED_SECONDS]
    for path in _directory(db_path).glob('*.json'):
        try:
            state = _record(path, held_wait)
        except (JobNotFound, ReceiptBusy):
            continue
        if state['owner'] == owner:
            receipts.append((state['started_at'], path))
    return [path for _, path in sorted(receipts, reverse=True)]


def _prune(db_path, owner):
    # Keep the latest 20 receipts per principal. A newly admitted job holds the
    # sole library lock, so older nonterminal ones belong to interrupted jobs.
    for path in _owned_receipts(db_path, owner)[19:]:
        # The receipt goes last: a held one stays, and a later export removes it.
        with suppress(PermissionError):
            for suffix in ('.cancel', '.plan', '.json'):
                path.with_suffix(suffix).unlink(missing_ok=True)
    # A progress write that met a held file leaves its temporary behind.
    for temporary in _directory(db_path).glob('*.tmp'):
        with suppress(PermissionError):
            temporary.unlink(missing_ok=True)


def confirmed_status(db_path, job_id, owner, digest):
    """Read recovery only for the exact signed confirmation, not another job."""
    path, _ = _owned(db_path, job_id, owner)
    try:
        plan = SidecarJobPlan.model_validate(_read(path.with_suffix('.plan')))
    except ValueError as ex:
        raise JobNotFound('Confirmed export not found') from ex
    if plan.owner != owner or plan.confirmation_digest != digest:
        raise JobNotFound('Confirmed export not found')
    return status(db_path, job_id, owner)


def start(db_path, owner, paths, work, *, overwrite=False, job_id=None,
          confirmation_digest=None, operation='sidecars', preflight=None, request=None):
    """Admit one bounded job; ``work(path)`` rechecks live visibility each time."""
    from facet import LibraryLock
    job_id = job_id or str(uuid4())
    state = {'id': job_id, 'owner': owner, 'state': 'running',
             'operation': operation, 'phase': 'validating' if preflight else 'writing',
             'confirmed': confirmation_digest is not None,
             'started_at': time.time(), 'total': len(paths), 'processed': 0,
             'written': 0, 'unchanged': 0, 'skipped': 0, 'errors': 0, 'first_error': None, 'retry': []}
    SidecarJobRecord.model_validate(state)
    initial = [_public(state, cancel_requested=False)]
    admitted = threading.Event()
    failures = []

    def admit_and_run():
        # Acquire/release on this worker. LibraryLock installs signal cleanup
        # only on the main thread; transferring a main-thread lock would try
        # to restore a signal handler from the worker during release.
        lock = LibraryLock(db_path, _KIND + job_id, origin='viewer')
        path = None
        created = False
        try:
            lock.acquire()
            path = _path(db_path, job_id)
            if path.exists():
                if not path.is_file():
                    raise OSError('Export receipt storage is obstructed')
                if confirmation_digest is None:
                    raise JobNotFound('Export receipt already exists')
                initial[0] = confirmed_status(db_path, job_id, owner, confirmation_digest)
                lock.release()
                return
            _prune(db_path, owner)
            plan = SidecarJobPlan(owner=owner, paths=list(paths), overwrite=overwrite,
                                  confirmation_digest=confirmation_digest, operation=operation, request=request)
            created = True
            _write(path.with_suffix('.plan'), plan.model_dump())
            _write(path, state)
        except BaseException as ex:
            failures.append(ex)  # Record the failure BEFORE fallible cleanup.
            try:
                lock.release()
            except Exception:
                logger.exception('Could not release failed export admission')
            if path is not None and created:
                for leftover in (path, path.with_suffix('.plan')):
                    try:
                        leftover.unlink(missing_ok=True)
                    except OSError:
                        logger.warning('Could not remove failed export receipt %s', leftover, exc_info=True)
        finally:
            # A cleanup failure must never strand the HTTP caller on wait().
            admitted.set()
        if failures:
            return
        _run(path, state, tuple(paths), work, lock, preflight)

    worker = threading.Thread(target=admit_and_run, name='facet-sidecar-export', daemon=True)
    worker.start()
    admitted.wait()  # Only lock admission/receipt IO; never waits for media work.
    if failures:
        raise failures[0]
    return initial[0]


def _run(path, state, paths, work, lock, preflight=None):
    try:
        if preflight:
            confirmation = preflight()
            if confirmation is not None:
                plan_path = path.with_suffix('.plan')
                plan = SidecarJobPlan.model_validate(_read(plan_path))
                plan.confirmation = confirmation
                _write(plan_path, plan.model_dump())
            state['phase'] = 'writing'
            _write_progress(path, state)
        for index, photo in enumerate(paths):
            if path.with_suffix('.cancel').exists():
                state['state'] = 'cancelled'
                break
            result = work(photo)
            for key in ('written', 'unchanged', 'skipped', 'errors'):
                state[key] += result.get(key, 0)
            state['processed'] += 1
            if result['errors'] or result['skipped']:
                state['retry'].append(index)
            if result.get('first_error') and not state['first_error']:
                state['first_error'] = result['first_error'][:_MAX_ERROR_LENGTH]
            _write_progress(path, state)
        else:
            state['state'] = 'completed'
    except ExportCancelled:
        state['state'] = 'cancelled'
    except ExportConditionsChanged:
        state['state'] = 'failed'
        state['first_error'] = PREVIEW_CHANGED_MESSAGE
    except Exception:
        logger.exception('Sidecar export job failed')
        state['state'] = 'failed'
        state['first_error'] = _STOPPED_MESSAGE
    finally:
        state['phase'] = 'finished'
        try:
            _write(path, state)
        finally:
            lock.release()


def recent(db_path, owner):
    """At most twenty private receipts, newest first, recoverable after restart."""
    result = []
    for path in _owned_receipts(db_path, owner)[:20]:
        try:
            result.append(status(db_path, path.stem, owner))
        except (JobNotFound, ReceiptBusy):
            continue
    return result


def _retry_plan(db_path, job_id, owner):
    path, state = _owned(db_path, job_id, owner)
    if status(db_path, job_id, owner)['state'] == 'running':
        raise ValueError('Export is still running')
    # status may have observed completion after our first snapshot. Once it
    # is terminal/interrupted, reread the final confirmed progress for retry.
    path, state = _owned(db_path, job_id, owner)
    try:
        plan = SidecarJobPlan.model_validate(_read(path.with_suffix('.plan')))
    except ValueError as ex:
        raise JobNotFound('Export plan not found') from ex
    if plan.owner != owner or len(plan.paths) != state['total']:
        raise JobNotFound('Export plan not found')
    indices = sorted(set(state['retry']) | set(range(state['processed'], len(plan.paths))))
    return state, plan, indices


def retry_preview_scope(db_path, job_id, owner):
    """Recover exact unfinished file units, never re-expand completed companions."""
    state, plan, indices = _retry_plan(db_path, job_id, owner)
    if not indices:
        raise ValueError('No unfinished files remain')
    if plan.confirmation_digest is None:
        request = {'paths': [plan.paths[index] for index in indices], 'overwrite': plan.overwrite}
        units = None
    else:
        if plan.request is None:
            raise JobNotFound('Export request not found')
        request = dict(plan.request)
        units = None
        if plan.confirmation is not None:
            original = plan.confirmation.get('files', []) + plan.confirmation.get('missing', [])
            if len(original) != state['total']:
                raise JobNotFound('Export file plan not found')
            units = [original[index] for index in indices]
            request['paths'] = sorted({unit['photo_path'] for unit in units})
        elif state['processed']:
            raise JobNotFound('Export file plan not found')
        request.update(filters=None, album_id=None, exclude=[])
    request['source_job'] = job_id
    return {'request': request, 'units': units,
            'photo_sources': plan.confirmation.get('photo_sources', {}) if plan.confirmation else {},
            'progress': [state['processed'], state['retry'], plan.confirmation_digest]}


def remaining(db_path, job_id, owner):
    """Legacy retry; confirmed exports require an inspectable fresh preview."""
    _, plan, indices = _retry_plan(db_path, job_id, owner)
    if plan.confirmation_digest is not None:
        raise ConfirmationRequired('Confirmed exports require a fresh preview')
    return [plan.paths[index] for index in indices], plan.overwrite
