"""
ExifTool Batch Module

Provides batch EXIF extraction using ExifTool with chunked subprocess calls.
Processes files in chunks of 50 to avoid command-line limits and enable timeout handling.
"""

import atexit
import json
import logging
import math
import re
import subprocess
import threading

from int_affinity import storable_int
from utils.capture_dates import format_capture_date, is_same_walltime, parse_capture_date
from utils.exiftool_process import fits_argument_line, run_exiftool_once
from utils.path_cache import cached_resolve
from utils.prepare_ahead import note_error

logger = logging.getLogger("facet.exiftool")

STAY_OPEN_TIMEOUT_SECONDS = 30

# Reads every tag but the XMP DateTimeOriginal, which is where an embed puts a corrected time.
WITHOUT_XMP_DATE_ARGS = ('--XMP-exif:DateTimeOriginal',)

# ExifTool prints these letters of a file name as ``?``, which can be the name of another photo.
_NOT_PRINTED_RE = re.compile('[\ud800-\udfff\ufffe\uffff]')


def _first_key_wins(pairs):
    """Keeps ExifTool's own ``SourceFile``: a photo can hold a tag of that name, printed after it."""
    return dict(reversed(pairs))


class ExifToolBatch:
    """
    Persistent ExifTool process using -stay_open mode.

    Avoids subprocess spawn overhead per image by keeping ExifTool running.
    Commands are sent via stdin, results read from stdout.
    """

    def __init__(self):
        self.process = None
        self._lock = threading.Lock()
        self._start_process()
        atexit.register(self.close)

    def _start_process(self):
        """Start the persistent ExifTool process."""
        try:
            self.process = subprocess.Popen(
                ['exiftool', '-stay_open', 'True', '-@', '-'],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                encoding='utf-8',
                errors='replace'
            )
        except FileNotFoundError:
            # ExifTool not installed
            self.process = None

    def close(self):
        """Terminate the ExifTool process."""
        if self.process is not None:
            try:
                self.process.stdin.write('-stay_open\nFalse\n')
                self.process.stdin.flush()
                self.process.wait(timeout=5)
            except Exception:
                self.process.kill()
            self.process = None

    def _kill_process(self):
        """Kill the current persistent process (used as the read watchdog)."""
        proc = self.process
        if proc is not None:
            try:
                proc.kill()
            except OSError:
                pass

    def _restart(self):
        """Kill and re-spawn the persistent process after a failed round-trip."""
        self._kill_process()
        self.process = None
        self._start_process()

    def get_metadata(self, image_path, extra_args=()):
        """
        Get EXIF metadata for a single image.

        Serializes the stdin write and stdout read of the shared persistent
        process behind a lock so concurrent loader threads can never consume
        each other's response (cross-photo EXIF corruption). A watchdog timer
        kills a dead or stalled process so the response loop can never hang;
        on any failure an empty dict is returned so the caller falls back to a
        fresh subprocess.

        Args:
            image_path: Path to the image file
            extra_args: Further exiftool arguments for this read

        Returns:
            Dict with EXIF fields, or empty dict on failure and for a file name the
            persistent process cannot take (see ``fits_argument_line``)
        """
        if self.process is None or not fits_argument_line(str(image_path)):
            return {}

        with self._lock:
            timer = threading.Timer(STAY_OPEN_TIMEOUT_SECONDS, self._kill_process)
            try:
                # ExifTool before 13.01 reads a name on Windows as UTF-8 only when told so.
                self.process.stdin.write('\n'.join((
                    '-charset', 'filename=UTF8', '-j', '-n', *extra_args, str(image_path), '-execute')) + '\n')
                self.process.stdin.flush()
                timer.start()

                output_lines = []
                while True:
                    line = self.process.stdout.readline()
                    if line == '':
                        timer.cancel()
                        self._restart()
                        return {}
                    if line.strip() == '{ready}':
                        break
                    output_lines.append(line)

                timer.cancel()
                if output_lines:
                    data = json.loads(''.join(output_lines))
                    if data:
                        return data[0]
                return {}
            except json.JSONDecodeError:
                # More specific than the ValueError branch below (JSONDecodeError
                # subclasses ValueError) — must be listed first or it is
                # unreachable. The process answered, just with unparsable
                # output, so there is no need to restart it.
                timer.cancel()
                return {}
            except (BrokenPipeError, OSError, ValueError):
                timer.cancel()
                self._restart()
                return {}

    def get_metadata_batch(self, image_paths, chunk_size=50, timeout_per_chunk=30, stop_event=None, extra_args=()):
        """
        Get EXIF metadata for multiple images, processing in chunks.

        Uses subprocess.run() per chunk for reliability instead of persistent process.
        Includes retry logic for failed chunks with doubled timeout.

        Args:
            image_paths: List of paths to image files
            chunk_size: Number of files to process per ExifTool call
            timeout_per_chunk: Seconds to wait per chunk before giving up
            stop_event: Optional ``threading.Event``. It is checked before every
                chunk and every attempt, so once it is set no further exiftool
                process is started (a killed child exits nonzero without raising,
                which would otherwise be retried); what was gathered so far is
                returned. At most one already-running ``subprocess.run`` outlives it.
            extra_args: Further exiftool arguments for these reads

        Returns:
            Dict mapping path -> EXIF dict, without the photos ExifTool cannot read and
            those whose name it cannot print back (see ``_NOT_PRINTED_RE``)
        """
        if not image_paths:
            return {}

        def stopped():
            return stop_event is not None and stop_event.is_set()

        results = {}
        paths_list = [path for path in map(str, image_paths) if not _NOT_PRINTED_RE.search(path)]
        total_chunks = (len(paths_list) + chunk_size - 1) // chunk_size
        success_chunks = 0
        failed_chunks = 0

        # Process in chunks using subprocess.run() for reliability
        for i in range(0, len(paths_list), chunk_size):
            chunk = paths_list[i:i + chunk_size]
            chunk_idx = i // chunk_size + 1
            chunk_success = False
            if stopped():
                return results

            # Try up to 2 times: first with normal timeout, then with doubled timeout
            for attempt in range(2):
                if stopped():
                    return results
                current_timeout = timeout_per_chunk if attempt == 0 else timeout_per_chunk * 2
                try:
                    # Run exiftool as a subprocess for this chunk
                    result = run_exiftool_once('exiftool', ['-j', '-n', *extra_args], chunk, timeout=current_timeout)
                    stdout = result.stdout.decode('utf-8', errors='replace')

                    # Exit 1 means some files in the chunk could not be read; exiftool
                    # still prints JSON for the rest, with an 'Error' item per bad file.
                    if result.returncode in (0, 1) and stdout.strip():
                        data = json.loads(stdout, object_pairs_hook=_first_key_wins)
                        for item in data:
                            source = item.get('SourceFile')
                            if source and 'Error' not in item:
                                results[cached_resolve(source)] = item
                        chunk_success = True
                        break  # Success, no retry needed

                except subprocess.TimeoutExpired:
                    if attempt == 0:
                        logger.warning("EXIF chunk %d/%d timed out (%d files), retrying with %ds timeout...", chunk_idx, total_chunks, len(chunk), current_timeout * 2)
                    else:
                        logger.error("EXIF chunk %d/%d failed after retry (%d files)", chunk_idx, total_chunks, len(chunk))
                    continue
                except Exception as e:
                    note_error(e)
                    if attempt == 1:
                        logger.error("EXIF chunk %d/%d error: %s", chunk_idx, total_chunks, e)
                    continue

            if chunk_success:
                success_chunks += 1
            else:
                failed_chunks += 1

        # Print summary if there were any failures
        if failed_chunks > 0:
            success_rate = (success_chunks / total_chunks) * 100 if total_chunks > 0 else 0
            logger.warning("EXIF batch complete: %d/%d chunks succeeded (%.0f%%)", success_chunks, total_chunks, success_rate)

        return results


# Module-level singleton instance
_exiftool_instance = None
_exiftool_lock = threading.Lock()


def get_exiftool():
    """Get or create the singleton ExifToolBatch instance (thread-safe).

    The scan's EXIF prefetch thread and a decode worker's per-photo fallback can
    both reach this first, and each would otherwise start its own stay-open process.
    """
    global _exiftool_instance
    if _exiftool_instance is None:
        with _exiftool_lock:
            if _exiftool_instance is None:
                _exiftool_instance = ExifToolBatch()
    return _exiftool_instance


EXIF_META_COLUMNS = (
    'file_size', 'exposure_compensation', 'flash', 'white_balance', 'metering_mode',
    'exposure_mode', 'artist', 'copyright',
)
"""The file and exposure fields every EXIF reader (exiftool, exifread, Pillow) fills."""

EXIF_CODE_DOMAINS = {
    'flash': range(0, 128),
    'white_balance': (0, 1),
    'metering_mode': (0, 1, 2, 3, 4, 5, 6, 255),
    'exposure_mode': (0, 1, 2),
}
"""Standard EXIF code domains; a value outside one is a MakerNotes collision and is stored as NULL."""

EXPOSURE_COMPENSATION_MAX_EV = 15


def clean_exif_text(val):
    """An EXIF text tag as stored: a list joined, NUL separators as '; ', blank as None."""
    if val is None:
        return None
    if isinstance(val, (list, tuple)):
        val = ', '.join(str(v) for v in val)
    text = str(val).replace('\x00', '; ').strip()
    return text or None


def _safe_numeric(val):
    """Convert EXIF value to float, handling strings and rejecting non-finite values.

    A lens without electronic contacts (e.g. on a Canon EOS 600D) reports
    FNumber as N/0, which ExifTool surfaces as 'inf'. Storing that poisons
    downstream MIN/MAX aggregates (np.histogram rejects a non-finite range),
    so non-finite parses are dropped to None here.
    """
    if val is None:
        return None
    if isinstance(val, (int, float)):
        f = float(val)
    elif isinstance(val, str):
        try:
            f = float(val)
        except ValueError:
            return None
    else:
        return None
    return f if math.isfinite(f) else None


def _safe_int(val):
    """Convert EXIF value to int for an INTEGER-affinity column (#142).

    A fractional value (e.g. an Immich-sourced exposure index such as
    63.4525478595867) stays REAL under SQLite's INTEGER affinity because
    the conversion only happens when it is lossless, and the response
    model then rejects the row. Rounding here keeps the write path
    producing what the column actually stores.

    ``storable_int`` and not a bare ``round``: an ISO beyond int64
    rounds to an int SQLite cannot bind at all, and the INSERT that
    raises is inside a 50-photo batch, so a bare round would trade one
    odd value for a lost batch and a dead scan.
    """
    number = _safe_numeric(val)
    return None if number is None else storable_int(number)


def coded_exif_int(val, allowed):
    """An EXIF code only inside the standard domain, else None.

    Ungrouped ``-j -n`` output can carry a MakerNotes value under the same
    name (a NEF ``WhiteBalance`` of ``"PRESET0"``, a Sony ``MeteringMode``).
    """
    if isinstance(val, bool):
        return None
    number = _safe_numeric(val)
    if number is None or number != int(number):
        return None
    return int(number) if int(number) in allowed else None


def exif_exposure_compensation(val):
    """An exposure bias in EV, or None beyond +/- EXPOSURE_COMPENSATION_MAX_EV."""
    number = _safe_numeric(val)
    limit = EXPOSURE_COMPENSATION_MAX_EV
    return number if number is not None and -limit <= number <= limit else None


def exif_focal_length_35mm(val):
    """A 35mm-equivalent focal length, or None: EXIF stores 0 for "unknown"."""
    number = _safe_numeric(val)
    return number if number is not None and number > 0 else None


def clamp_exif_domains(exif_data):
    """Apply parse_exif_data's domain rules in place to an already-read EXIF dict.

    For the exifread / Pillow readers, which fill the same keys without going
    through parse_exif_data.
    """
    for key, allowed in EXIF_CODE_DOMAINS.items():
        exif_data[key] = coded_exif_int(exif_data.get(key), allowed)
    exif_data['exposure_compensation'] = exif_exposure_compensation(exif_data.get('exposure_compensation'))
    exif_data['focal_length_35mm'] = exif_focal_length_35mm(exif_data.get('focal_length_35mm'))
    return exif_data


def _carries_facet_date(raw_data):
    """Whether the file's XMP holds a hand-corrected time Facet embedded (``facet:DateState``)."""
    return raw_data.get('DateState') == 'set'


def _date_may_be_facets(raw_data):
    """``facet:DateTimeOriginalWritten`` repeats the date Facet embedded: another value is the camera's own
    EXIF date, or one an editor set afterwards. Without that record any date can be Facet's."""
    date, written = raw_data.get('DateTimeOriginal'), raw_data.get('DateTimeOriginalWritten')
    return (_carries_facet_date(raw_data) and bool(date)
            and (not written or is_same_walltime(date, written)))


def without_facet_date(raw_data, reread):
    """``raw_data`` with a ``DateTimeOriginal`` that is the file's own, never Facet's embedded correction.

    An embed ("Write metadata to file") puts the corrected time in the XMP ``DateTimeOriginal``.
    Ungrouped output shows it for a file without an EXIF one, and cannot say which of the two it
    is. ``reread()`` reads such a file again with ``WITHOUT_XMP_DATE_ARGS``; ``None`` when that
    read fails, so a correction is never taken for the file's date.
    """
    return (reread() or None) if _date_may_be_facets(raw_data) else raw_data


def _file_date(raw_data):
    """The file's own capture time from ``without_facet_date`` output.

    Behind an embedded correction ``facet:DateTimeOriginalReplaced`` is the XMP ``DateTimeOriginal``
    the embed replaced, and ``facet:CameraDateTimeOriginal`` the camera time Facet recorded; both
    come before ``CreateDate``.
    """
    date = raw_data.get('DateTimeOriginal')
    if not date and _carries_facet_date(raw_data):
        date = raw_data.get('DateTimeOriginalReplaced')
        if not date:
            date = raw_data.get('CameraDateTimeOriginal')
            walltime = parse_capture_date(date)
            date = format_capture_date(walltime) if walltime else date
    return date or raw_data.get('CreateDate')


def parse_exif_data(raw_data):
    """
    Parse raw ExifTool output into standardized format.

    Args:
        raw_data: Dict from ExifTool JSON output, passed through ``without_facet_date``

    Returns:
        Dict with standardized EXIF fields
    """
    def _file_size(val):
        number = _safe_numeric(val)
        return storable_int(number) if number is not None and number > 0 else None

    date_taken = _file_date(raw_data)
    return {
        # ExifTool's JSON gives a year alone as a number; the date is compared with stored text.
        'date_taken': str(date_taken) if date_taken else None,
        'camera_model': raw_data.get('Model'),
        'lens_model': raw_data.get('LensModel') or raw_data.get('LensID'),
        'iso': _safe_int(raw_data.get('ISO')),
        'f_stop': _safe_numeric(raw_data.get('Aperture')),
        'shutter_speed': str(raw_data.get('ExposureTime')) if raw_data.get('ExposureTime') else None,
        'focal_length': _safe_numeric(raw_data.get('FocalLength')),
        'focal_length_35mm': exif_focal_length_35mm(raw_data.get('FocalLengthIn35mmFormat')),
        'gps_latitude': _safe_numeric(raw_data.get('GPSLatitude')),
        'gps_longitude': _safe_numeric(raw_data.get('GPSLongitude')),
        'file_size': _file_size(raw_data.get('FileSize')),
        'exposure_compensation': exif_exposure_compensation(raw_data.get('ExposureCompensation')),
        'flash': coded_exif_int(raw_data.get('Flash'), EXIF_CODE_DOMAINS['flash']),
        'white_balance': coded_exif_int(raw_data.get('WhiteBalance'), EXIF_CODE_DOMAINS['white_balance']),
        'metering_mode': coded_exif_int(raw_data.get('MeteringMode'), EXIF_CODE_DOMAINS['metering_mode']),
        'exposure_mode': coded_exif_int(raw_data.get('ExposureMode'), EXIF_CODE_DOMAINS['exposure_mode']),
        'artist': clean_exif_text(raw_data.get('Artist')),
        'copyright': clean_exif_text(raw_data.get('Copyright')),
    }


def get_exif_batch(image_paths, chunk_size=50, timeout_per_chunk=30, stop_event=None):
    """
    Get EXIF data for multiple images using batch ExifTool.

    Args:
        image_paths: List of image paths (strings or Paths)
        chunk_size: Number of files per ExifTool call (default 50, use 500 for NAS)
        timeout_per_chunk: Seconds to wait per chunk (default 30, use 120 for NAS)
        stop_event: Optional ``threading.Event``; once set no further exiftool process
            is started and the partial result is returned (see ``get_metadata_batch``)

    Returns:
        Dict mapping path (as resolved string) -> standardized EXIF dict
    """
    if not image_paths:
        return {}

    # Get raw metadata using chunked subprocess calls
    exiftool = get_exiftool()
    raw_results = exiftool.get_metadata_batch(image_paths, chunk_size=chunk_size, timeout_per_chunk=timeout_per_chunk,
                                              stop_event=stop_event)

    # One more read for the files that carry a time Facet embedded (few or none).
    dated = [path for path, raw_data in raw_results.items() if _date_may_be_facets(raw_data)]
    own = exiftool.get_metadata_batch(dated, chunk_size=chunk_size, timeout_per_chunk=timeout_per_chunk,
                                      stop_event=stop_event, extra_args=WITHOUT_XMP_DATE_ARGS) if dated else {}

    # Parse into standardized format
    results = {}
    for path, raw_data in raw_results.items():
        file_data = without_facet_date(raw_data, lambda path=path: own.get(path))
        if file_data is None:
            logger.warning("Could not read the file's own date of %s; treating it as unread", path)
            continue
        results[path] = parse_exif_data(file_data)

    return results


def get_exif_single(image_path):
    """
    Get EXIF data for a single image using batch ExifTool.

    Args:
        image_path: Path to image file

    Returns:
        Dict with standardized EXIF fields
    """
    exiftool = get_exiftool()
    if exiftool.process is None:
        return {
            'date_taken': None, 'camera_model': None, 'lens_model': None,
            'iso': None, 'f_stop': None, 'shutter_speed': None, 'focal_length': None,
            'focal_length_35mm': None, 'gps_latitude': None, 'gps_longitude': None,
            'file_size': None, 'exposure_compensation': None, 'flash': None,
            'white_balance': None, 'metering_mode': None, 'exposure_mode': None,
            'artist': None, 'copyright': None,
        }

    raw_data = exiftool.get_metadata(str(image_path))
    return parse_exif_data(without_facet_date(
        raw_data, lambda: exiftool.get_metadata(str(image_path), extra_args=WITHOUT_XMP_DATE_ARGS)) or {})
