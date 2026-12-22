"""Check the S3 replacements in analyzers.technical / analyzers.image_cache on real photos (spec S3, SC5).

usage: verify_technical_exact.py [--photos DIR] [--expect N] [--reps N] [--base DIR]
env:   PERF_REPO   (required) checkout whose analyzers are checked

For every photo in DIR (default D:\\facet-scratch\\perf2\\photos) decodes it with the repo's
load_image_from_path and compares, against the frozen reference in tests/_technical_reference.py:

* get_dynamic_range, get_noise_estimate, get_contrast_score (cache and no-cache paths): the result
  dicts must be EXACTLY equal (same keys, same types, same bit pattern for every float);
* ImageCache.laplacian_variance: relative difference <= 1e-12 (the one tolerance, spec R5), and the
  get_sharpness_data normalised score equal at 2 decimals.

Then times the four computations together (Laplacian variance + dynamic range + noise + contrast,
grey/HSV already built in both arms) as new/reference over --reps repetitions (default 3, medians of
per-repetition means) and requires ratio <= 0.25.

With --base DIR (another checkout, or any folder holding its analyzers/ package) it also runs every
analyzer call of the scan's analyze stage (technical, composition, form) from both checkouts, on each
photo and on generated files (grey, 16-bit, tiny, odd-sized, flat, extreme aspect), and requires every
returned value to have the same type and the same bytes.

Exit codes: 0 only when `compared N photos` was printed with N >= --expect (default 49), nothing
differed and the ratio is <= 0.25; 1 on any difference or a ratio above 0.25; 2 when fewer than
--expect photos could be compared; 3 when PERF_REPO is not a checkout or the analyzers module is not
under it.
"""
import os
import sys

REPO = os.environ.get('PERF_REPO', '')
if not REPO or not os.path.isfile(os.path.join(REPO, 'processing', 'multi_pass.py')):
    print('verify_technical_exact: PERF_REPO=%r has no processing/multi_pass.py' % REPO, file=sys.stderr)
    sys.exit(3)
REPO = os.path.realpath(REPO)
sys.path.insert(0, REPO)
os.chdir(REPO)

import statistics  # noqa: E402
import struct  # noqa: E402
import time  # noqa: E402

RATIO_LIMIT = 0.25
LAPLACIAN_REL_TOL = 1e-12
STAGE_MODULES = ('image_cache', 'technical', 'composition', 'form_facet')


def _identical(new, old):
    """Return None when the dicts are exactly equal, else a one-line reason."""
    if list(new) != list(old):
        return 'keys %s vs %s' % (list(new), list(old))
    for key, b in old.items():
        a = new[key]
        if type(a) is not type(b):
            return '%s: type %s vs %s' % (key, type(a).__name__, type(b).__name__)
        if isinstance(b, float):
            if struct.pack('<d', float(a)) != struct.pack('<d', float(b)):
                return '%s: %r vs %r' % (key, a, b)
        elif a != b:
            return '%s: %r vs %r' % (key, a, b)
    return None


def _load_analyzers(root):
    """The analyzers package of another checkout, leaving REPO's in ``sys.modules``."""
    import importlib
    ours = {n: m for n, m in sys.modules.items() if n.split('.')[0] == 'analyzers'}
    for name in ours:
        del sys.modules[name]
    sys.path.insert(0, root)
    try:
        loaded = {n: importlib.import_module('analyzers.' + n) for n in STAGE_MODULES}
    finally:
        sys.path.remove(root)
        for name in [n for n in sys.modules if n.split('.')[0] == 'analyzers']:
            del sys.modules[name]
        sys.modules.update(ours)
    for module in loaded.values():
        if os.path.commonpath([os.path.realpath(module.__file__), os.path.realpath(root)]) != os.path.realpath(root):
            raise SystemExit('module %s is not under --base %s' % (module.__file__, root))
    return loaded


def _analyze(modules, pil, img):
    """The analyzer calls of ``_load_one_untimed`` (processing/multi_pass.py), in its order."""
    tech = modules['technical'].TechnicalAnalyzer()
    composition = modules['composition'].CompositionAnalyzer
    height, width = img.shape[:2]
    cache = modules['image_cache'].ImageCache(img)
    return {
        'laplacian_variance': cache.laplacian_variance,
        'sharpness': tech.get_sharpness_data(img, cache=cache),
        'color': tech.get_color_harmony_data(img, cache=cache),
        'histogram': tech.get_histogram_data(img, cache=cache),
        'mono': tech.detect_monochrome(img, cache=cache),
        'dynamic_range': tech.get_dynamic_range(img, cache=cache),
        'noise': tech.get_noise_estimate(img, cache=cache),
        'contrast': tech.get_contrast_score(img, cache=cache),
        'subject_region': composition.detect_subject_region(img, cache=cache),
        'placement': composition.get_placement_data(None, width, height, None, img, cache=cache),
        'leading_lines': composition.detect_leading_lines(img, cache=cache),
        'form': modules['form_facet'].compute_form_metrics(pil),
    }


def _values(result, prefix=''):
    """Flatten nested dicts to ``{name: (type, exact bytes)}``."""
    flat = {}
    for key, value in result.items():
        if isinstance(value, dict):
            flat.update(_values(value, prefix + key + '.'))
        else:
            exact = struct.pack('<d', float(value)) if isinstance(value, float) else repr(value)
            flat[prefix + key] = (type(value).__name__, exact)
    return flat


def _write_edge_cases(folder):
    """Generated files the photo set does not cover, decoded by the same loader as the photos."""
    import numpy as np
    from PIL import Image
    rng = np.random.default_rng(20261222)

    def noise(height, width):
        return rng.integers(0, 256, (height, width, 3), dtype=np.uint8)

    arrays = {
        'grey_8bit': rng.integers(0, 256, (301, 400), dtype=np.uint8),
        'grey_16bit': rng.integers(0, 65536, (300, 401), dtype=np.uint16),
        'grey_ramp_16bit': np.tile(np.linspace(0, 65535, 640).astype(np.uint16), (480, 1)),
        'aspect_3000x7': noise(7, 3000), 'aspect_5x2500': noise(2500, 5),
        'two_colours': np.repeat(np.array([[[200, 30, 30]] * 90 + [[20, 60, 220]] * 91], np.uint8), 120, axis=0),
        'form_size_512x512': noise(512, 512), 'form_size_512x341': noise(341, 512),
    }
    for height, width in ((1, 1), (1, 2), (2, 1), (2, 2), (3, 3), (5, 5), (1, 64), (64, 1), (2, 31), (17, 23),
                          (37, 53), (64, 64), (333, 211), (767, 1025)):
        arrays['noise_%dx%d' % (width, height)] = noise(height, width)
    for name, colour in (('black', (0, 0, 0)), ('white', (255, 255, 255)), ('grey', (128, 128, 128)),
                         ('red', (255, 0, 0)), ('teal', (10, 130, 120))):
        arrays['flat_' + name] = np.full((240, 321, 3), colour, np.uint8)
    # Above 2**24 pixels in one histogram bin, where calcHist's float32 counts stop being exact.
    arrays['flat_teal_17mp'] = np.full((4111, 4111, 3), (10, 130, 120), np.uint8)
    arrays['flat_grey_17mp'] = np.full((4111, 4111, 3), 90, np.uint8)
    for name, array in arrays.items():
        Image.fromarray(array).save(os.path.join(folder, name + '.png'), compress_level=1)
    return sorted(arrays)


def _compare_with_base(base, photos, names):
    """Print and return the differences between the analyzers of ``base`` and of REPO."""
    import importlib
    import tempfile
    import numpy as np
    from utils import load_image_from_path
    ours = {n: importlib.import_module('analyzers.' + n) for n in STAGE_MODULES}
    theirs = _load_analyzers(os.path.abspath(base))
    failures, compared, values = [], 0, 0
    with tempfile.TemporaryDirectory() as folder:
        edge = _write_edge_cases(folder)
        files = [os.path.join(photos, n) for n in names] + [os.path.join(folder, n + '.png') for n in edge]
        for path in files:
            pil, img = load_image_from_path(path)
            if img is None:
                failures.append('%s: could not be decoded' % os.path.basename(path))
                continue
            with np.errstate(all='ignore'):
                new, old = _values(_analyze(ours, pil, img)), _values(_analyze(theirs, pil, img))
            failures += ['%s %s: %s vs %s' % (os.path.basename(path), key, new.get(key), old.get(key))
                         for key in sorted(new.keys() | old.keys()) if new.get(key) != old.get(key)]
            compared += 1
            values += len(old)
    print('compared the whole stage with %s: %d photos, %d generated files, %d values, %d differ'
          % (base, len(names), len(edge), values, len(failures)))
    return failures


def main(argv):
    base = None
    photos = r'D:\facet-scratch\perf2\photos'
    expect = 49
    reps = 3
    i = 0
    while i < len(argv):
        if argv[i] == '--photos':
            photos = argv[i + 1]
        elif argv[i] == '--expect':
            expect = int(argv[i + 1])
        elif argv[i] == '--reps':
            reps = int(argv[i + 1])
        elif argv[i] == '--base':
            base = argv[i + 1]
        else:
            print(__doc__)
            return 2
        i += 2

    import analyzers.technical as technical_module
    f = os.path.realpath(technical_module.__file__)
    if os.path.commonpath([f, REPO]) != REPO:
        print('module %s is not under PERF_REPO %s' % (f, REPO), file=sys.stderr)
        return 3
    import cv2
    import numpy as np
    from analyzers.image_cache import ImageCache, laplacian_variance
    from analyzers.technical import TechnicalAnalyzer
    from tests import _technical_reference as ref
    from utils import load_image_from_path

    names = sorted(n for n in os.listdir(photos) if n.lower().endswith(('.jpg', '.jpeg')))
    tech = TechnicalAnalyzer()
    compared = 0
    failures = []
    inputs = []
    for name in names:
        _pil, img = load_image_from_path(os.path.join(photos, name))
        if img is None:
            print('could not decode %s' % name, file=sys.stderr)
            continue
        cache, old_cache = ImageCache(img), ref.OldImageCache(img)
        with np.errstate(all='ignore'):
            for label, new, old in (
                ('dynamic_range', tech.get_dynamic_range(img, cache=cache), ref.old_dynamic_range(img, cache=old_cache)),
                ('noise', tech.get_noise_estimate(img, cache=cache), ref.old_noise_estimate(img, cache=old_cache)),
                ('contrast', tech.get_contrast_score(img, cache=cache), ref.old_contrast_score(img, cache=old_cache)),
                ('dynamic_range[no cache]', tech.get_dynamic_range(img), ref.old_dynamic_range(img)),
                ('noise[no cache]', tech.get_noise_estimate(img), ref.old_noise_estimate(img)),
                ('contrast[no cache]', tech.get_contrast_score(img), ref.old_contrast_score(img)),
            ):
                why = _identical(new, old)
                if why:
                    failures.append('%s %s: %s' % (name, label, why))
        new_v, old_v = cache.laplacian_variance, old_cache.laplacian_variance
        rel = abs(new_v - old_v) / abs(old_v) if old_v else abs(new_v - old_v)
        if not isinstance(new_v, float) or rel > LAPLACIAN_REL_TOL:
            failures.append('%s laplacian_variance: %r vs %r (rel %.3g)' % (name, new_v, old_v, rel))
        s_new = round(tech.get_sharpness_data(img, cache=cache)['normalized'], 2)
        s_old = round(ref.old_sharpness_data(img, cache=old_cache)['normalized'], 2)
        if s_new != s_old:
            failures.append('%s sharpness normalized: %r vs %r' % (name, s_new, s_old))
        compared += 1
        inputs.append((img, cache, old_cache, rel))

    print('compared %d photos' % compared)
    if inputs:
        print('max laplacian_variance relative difference: %.3g' % max(r for *_x, r in inputs))
    if base:
        failures += _compare_with_base(base, photos, names)
    for line in failures[:20]:
        print('DIFF', line)

    def timed(run):
        means = []
        for _ in range(reps):
            t0 = time.perf_counter()
            for img, cache, old_cache, _rel in inputs:
                run(img, cache, old_cache)
            means.append((time.perf_counter() - t0) / max(len(inputs), 1))
        return statistics.median(means)

    def run_new(img, cache, _old):
        laplacian_variance(cache.gray)
        tech.get_dynamic_range(img, cache=cache)
        tech.get_noise_estimate(img, cache=cache)
        tech.get_contrast_score(img, cache=cache)

    def run_old(img, _cache, old_cache):
        cv2.Laplacian(old_cache.gray, cv2.CV_64F).var()
        ref.old_dynamic_range(img, cache=old_cache)
        ref.old_noise_estimate(img, cache=old_cache)
        ref.old_contrast_score(img, cache=old_cache)

    ratio = None
    if inputs:
        # Warm both arms once so allocator and thread-pool start-up do not land in one of them.
        run_new(*inputs[0][:3])
        run_old(*inputs[0][:3])
        t_old = timed(run_old)
        t_new = timed(run_new)
        ratio = t_new / t_old
        print('technical metrics per photo: reference %.1f ms, new %.1f ms, ratio %.3f (limit %.2f)'
              % (t_old * 1000, t_new * 1000, ratio, RATIO_LIMIT))

    if compared < expect:
        print('only %d of the expected %d photos were compared' % (compared, expect), file=sys.stderr)
        return 2
    if failures:
        print('%d difference(s)' % len(failures))
        return 1
    if ratio is None or ratio > RATIO_LIMIT:
        print('ratio above %.2f' % RATIO_LIMIT)
        return 1
    print('exact')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
