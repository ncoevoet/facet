"""
Facet Scoring Configuration.

Contains ScoringConfig class and helper functions.
"""

import logging
import os
import json
import hashlib

logger = logging.getLogger("facet.config")

from config_resolve import (  # noqa: F401 - default_config_path is re-exported via config/__init__.py
    default_config_path, load_defaults, load_resolved, path_is_named, write_user_config,
)
from config.category_filter import (
    VALID_NUMERIC_FILTERS, VALID_BOOLEAN_FILTERS, VALID_TAG_FILTERS,
    VALID_WEIGHT_COLUMNS,
)

# Tolerance for weight normalization - weights within this range of 100% are not auto-normalized
# This preserves targeted changes from recommendations
NORMALIZATION_TOLERANCE = 5  # +/- 5% tolerance (95-105%)

# Name of the scoring_contexts preset used when no context (or an unknown one) is requested
DEFAULT_CONTEXT_NAME = "default"

# Name of the catch-all category (priority 999, empty filters) — always evaluated last
DEFAULT_CATEGORY_NAME = "default"

# Minimum total unified memory (GB) per profile on Apple Metal, richest first —
# derivation in ScoringConfig.suggest_profile_for_unified_memory
UNIFIED_MEMORY_PROFILE_THRESHOLDS_GB = (
    ('24gb', 48.0),
    ('16gb', 32.0),
    ('8gb', 16.0),
)
UNIFIED_MEMORY_MINIMUM_PROFILE = 'legacy'

# Minimum dedicated VRAM (GiB) per CUDA profile, richest first. The ONE auto-detect
# table: ``suggest_vram_profile``, ``check_vram_profile_compatibility``'s
# requirements, the ``FACET_VRAM_PROFILE`` whitelist and
# ``ModelManager.get_recommended_profile`` all read it. ``12gb`` starts at 11.5 so a
# card reporting 11.7 GiB (a 12 GB card) lands on it while a 1080 Ti (11.0) or a
# 3080 10 GB (~9.8) stays on ``8gb``. The Apple table above has no 12gb tier:
# a Mac has no 12 GB memory configuration.
VRAM_PROFILE_THRESHOLDS_GB = (
    ('24gb', 20.0),
    ('16gb', 14.0),
    ('12gb', 11.5),
    ('8gb', 6.0),
)
VRAM_MINIMUM_PROFILE = 'legacy'

# RAW demosaic and embedded-preview defaults. ``bright`` is a fixed exposure
# gain applied to every frame, replacing LibRaw's per-frame auto-brightness:
# the latter equalises exposure across a bracket, which erases the exposure
# ladder the scoring engine is supposed to measure. Authoritative copy —
# utils/image_loading.py imports this rather than redefining it.
RAW_DECODE_DEFAULTS = {
    'bright': 1.62,
    'prefer_embedded_preview': True,
    'preview_min_sensor_ratio': 0.5,
    'viewer_concurrency': 3,
    'faithful_bracket_render': True,
}

# HDR PQ (SMPTE ST 2084) HEIF still -> SDR sRGB tone-mapping defaults. Only the
# tunable policy lives here; the standard physical constants (PQ M1/M2/C1-C3,
# the BT.2020->sRGB matrix, the Hable A-F coefficients) stay in
# utils/image_loading.py because they are part of the formulas, not knobs.
# Authoritative copy - utils/image_loading.py imports this rather than
# redefining it. See docs/CONFIGURATION.md "HDR PQ Tone Mapping".
HDR_PQ_TONEMAP_DEFAULTS = {
    # Master switch. NCLX transfer-characteristics gating is independent: a
    # non-PQ HEIF (SDR 1/13/17, HLG 18, or no NCLX) always passes through.
    'enabled': True,
    # 'hable' = Hable filmic roll-off (ffmpeg's default HDR->SDR curve);
    # 'clip' = linear normalise + hard clip, kept as a no-shoulder reference.
    'method': 'hable',
    'white_point': {
        # Where the per-image display white is taken from.
        # 'percentile' = a high percentile of the brightest channel (robust to
        #   a handful of hot pixels, e.g. night-scene lights);
        # 'max' = the single brightest pixel (strict ffmpeg signal-peak, which
        #   can darken a whole image when one specular pixel is very hot);
        # 'fixed' = fixed_nits for every image.
        'mode': 'percentile',
        'percentile': 99.99,
        'min_nits': 100.0,
        'max_nits': 1200.0,
        'fixed_nits': 1000.0,
    },
    # 'per_channel' maps each R/G/B channel independently (brighter);
    # 'max_channel' derives one scale from the brightest channel and applies
    # it to all three (ffmpeg's hue-preserving form, slightly darker).
    'chroma_preserve': 'per_channel',
}


# The white-point sub-keys the tone map does arithmetic on, as opposed to
# 'mode', which it only compares.
_HDR_PQ_WHITE_POINT_NUMERIC = frozenset({'percentile', 'min_nits', 'max_nits', 'fixed_nits'})


def merge_hdr_pq_tonemap_settings(block):
    """Merge a user ``hdr_pq_tonemap`` block over the defaults.

    ``white_point`` is nested, so it is merged key-by-key rather than replaced
    wholesale; overriding one sub-key must not drop the others. Its numeric
    leaves are coerced, so a hand-edited null cannot reach the decode path.
    """
    merged = {
        'enabled': HDR_PQ_TONEMAP_DEFAULTS['enabled'],
        'method': HDR_PQ_TONEMAP_DEFAULTS['method'],
        'chroma_preserve': HDR_PQ_TONEMAP_DEFAULTS['chroma_preserve'],
        'white_point': dict(HDR_PQ_TONEMAP_DEFAULTS['white_point']),
    }
    if not isinstance(block, dict):
        return merged
    for key, value in block.items():
        if key == 'white_point':
            # Merge the nested block key-by-key; a non-dict value (e.g. a
            # hand-edited null) is ignored rather than replacing the defaults,
            # since the decode path reads the config without re-validating it.
            if isinstance(value, dict):
                for sub_key, sub_value in value.items():
                    if sub_key not in merged['white_point']:
                        continue
                    if sub_key in _HDR_PQ_WHITE_POINT_NUMERIC:
                        # The same hazard one level down, and a worse one: the
                        # tone map does float() arithmetic on these, so a null
                        # would raise TypeError for every PQ still and make the
                        # whole decode path return None -- silently dropping the
                        # photo from a scan, the gallery and the thumbnailer.
                        try:
                            sub_value = float(sub_value)
                        except (TypeError, ValueError):
                            continue
                    merged['white_point'][sub_key] = sub_value
        elif key in merged:
            merged[key] = value
    return merged


def normalise_percent_weights(weights):
    """A category's raw ``*_percent`` weights as the decimals the scorer multiplies by.

    ``face_quality_percent: 30`` becomes ``face_quality: 0.30``; a key without the suffix is kept as is.
    The percent-keyed weights are divided by their sum when it is not 1.0 within 0.001, so a block that
    does not add up to 100 still scores on a 0-10 scale. ``ScoringConfig.get_weights`` is this plus the
    category's modifiers; the assistant's weight preview calls it directly so it cannot drift from it.
    """
    converted = {}
    weight_keys = []  # Track which keys are weights (for normalization)
    for key, value in weights.items():
        if key.endswith('_percent'):
            base_key = key[:-8]  # Remove '_percent'
            converted[base_key] = value / 100
            weight_keys.append(base_key)
        else:
            converted[key] = value
    if weight_keys:
        total = sum(converted[k] for k in weight_keys)
        if total > 0 and abs(total - 1.0) > 0.001:
            for k in weight_keys:
                converted[k] = converted[k] / total
    return converted


def _calc_stats(values):
    """Calculate statistical summary for a list of values.

    Returns dict with min, max, avg, std, count, and percentiles (p10-p95),
    or None if values is empty.
    """
    import math
    if not values:
        return None
    n = len(values)
    avg = sum(values) / n
    variance = sum((x - avg) ** 2 for x in values) / n if n > 1 else 0
    std = math.sqrt(variance)
    sorted_vals = sorted(values)
    return {
        'count': n,
        'min': sorted_vals[0],
        'max': sorted_vals[-1],
        'avg': avg,
        'std': std,
        'p10': sorted_vals[int(n * 0.10)] if n > 10 else sorted_vals[0],
        'p25': sorted_vals[int(n * 0.25)] if n > 4 else sorted_vals[0],
        'p50': sorted_vals[int(n * 0.50)] if n > 2 else sorted_vals[0],
        'p75': sorted_vals[int(n * 0.75)] if n > 4 else sorted_vals[-1],
        'p90': sorted_vals[int(n * 0.90)] if n > 10 else sorted_vals[-1],
        'p95': sorted_vals[int(n * 0.95)] if n > 20 else sorted_vals[-1],
    }


from config.category_filter import CategoryFilter


def _sanitize_context_names(context_def, field):
    """Coerce a scoring_contexts list field (promote/excluded/suggest_from_moments) to strings.

    Tolerates a hand-edited config where the field is the wrong type, or a
    list with non-string entries, instead of letting callers crash on it.

    Returns:
        Tuple of (clean_names: list of str, problems: list of human-readable
        descriptions of anything dropped). Both empty when the field is absent
        or already well-formed.
    """
    raw = context_def.get(field)
    if raw is None:
        return [], []
    if not isinstance(raw, list):
        return [], [f"'{field}' should be a list, got {type(raw).__name__}"]
    clean = [entry for entry in raw if isinstance(entry, str)]
    problems = [f"{field} entry {entry!r} is not a string" for entry in raw if not isinstance(entry, str)]
    return clean, problems


def _usable_category_name(category):
    """Return a category's name when it is a non-empty string, else None.

    A nameless entry must never reach a context's evaluation order:
    ``determine_category`` returns the matched name verbatim, so an unusable
    one would be persisted as the photo's category instead of failing loudly.
    """
    name = category.get('name')
    return name if isinstance(name, str) and name.strip() else None


_CWD_CONFIG_FILENAME = 'scoring_config.json'


def resolve_scoring_config_path(explicit):
    """Path a caller-less ``ScoringConfig()`` loads: the argument, then
    $FACET_CONFIG, then a config in the working directory, then the install root.

    The working-directory step is a real workflow -- run Facet from a photo
    library that carries its own ``scoring_config.json`` and that config is what
    scores it -- so it is tried FIRST, and only its ABSENCE falls through to
    ``default_config_path()``.

    That fall-through is the fix. This used to return the relative name
    unconditionally, which was harmless while an absent config raised: the
    failure was loud wherever you ran from. Once an absent config became a
    supported state -- an install running purely on the shipped defaults -- the
    unconditional relative name made "no config here" indistinguishable from
    "no config anywhere", so ``python /opt/facet/facet.py`` run from any
    directory without one scored silently on defaults while the operator's real
    config sat unread in the install root. Existence is what separates the two,
    and it is checked here rather than in ``path_is_named``, whose own docstring
    refuses to compare against a cwd-relative name for the same reason.
    """
    named = explicit or os.environ.get('FACET_CONFIG', '').strip()
    if named:
        return named
    if os.path.exists(_CWD_CONFIG_FILENAME):
        return _CWD_CONFIG_FILENAME
    return default_config_path()


def _readable_system_ram_gb():
    """Total memory in GB -- the cgroup limit where one binds -- or None.

    None means no reading at all, which covers both ways that happens: the
    reader raised, or it answered the None ``utils.system_memory.total_gb``
    returns for "nothing could be read". The caller picks a message from the
    absence rather than from a number it would otherwise have to invent.

    The import stays inside the call because ``utils`` reaches back into this
    module for ``RAW_DECODE_DEFAULTS``, so a module-level one would be a cycle.
    """
    try:
        from utils.system_memory import total_gb
        return total_gb()
    except Exception:
        return None


def _gpu_absence_label(mismatch):
    """Name the reason there is no usable GPU, shared by the two profile checks.

    A card the build ships no kernels for is present and reports its VRAM, so
    "No GPU detected" is simply wrong there (issue #119). Both the profile
    suggestion and the compatibility check reach this fork and must word it
    the same way.
    """
    from utils.device import GPU_UNUSABLE_LABEL
    return GPU_UNUSABLE_LABEL if mismatch is not None else "No GPU detected"


def _unusable_cuda_status():
    """The arch-mismatch status when a present GPU cannot run kernels, else None.

    Lets the profile check say "your card is there but this PyTorch build has
    no kernels for it" instead of "No GPU detected", which is simply wrong on
    an RTX 50-series box (issue #119).
    """
    try:
        from utils.device import cuda_arch_mismatch
        return cuda_arch_mismatch()
    except Exception:
        return None


def resolve_qrealign(config, get_profile, policy_=None, weighted=False):
    """Whether ``iqa_extended.qrealign`` resolves on: the one statement of the rule.

    ``true``/``false`` win. ``"auto"`` (the default) is off on ``legacy``; on every
    other profile it is on only where the score is needed: commercial licensing
    mode, or a category with ``qrealign_percent`` above 0.

    Args:
        config: The resolved config dict
        get_profile: Returns the resolved VRAM profile. Called only for ``"auto"``, because
            finding the profile can import torch
        policy_: Licensing policy; the process-wide one when omitted
        weighted: A weight not saved in ``config`` (a preview) needs the score
    """
    import licensing

    raw = config.get('iqa_extended', {}).get('qrealign', 'auto')
    if not (isinstance(raw, str) and raw.strip().lower() == 'auto'):
        return bool(raw)
    if get_profile() == 'legacy':
        return False
    if weighted or licensing.is_commercial(policy_):
        return True
    values = (category['weights'].get('qrealign_percent')
              for category in config.get('categories', [])
              if isinstance(category.get('weights'), dict))
    # A non-numeric value weights nothing, as validate_weights skips it.
    return any(isinstance(value, (int, float)) and value > 0 for value in values)


class ScoringConfig:
    """Loads and manages scoring configuration from JSON file.

    Requires v4.0 category-centric config format. The config file must contain
    a 'categories' array with category definitions sorted by priority.
    """

    def __init__(self, config_path=None, validate=True):
        self.config_path = resolve_scoring_config_path(config_path)
        # Whether a HUMAN chose this path, which decides what an absent file
        # means: a named one that is missing is a typo or a broken mount and
        # must raise, while the inherited default simply being absent is an
        # install running on the shipped defaults. Passing a path is not the
        # same as naming one -- WeightOptimizer, calibrate and the personal
        # ranker all resolve the default themselves and hand it over, so
        # `config_path is not None` would make every one of them fail on a
        # zero-config install.
        self._config_path_is_named = path_is_named(config_path)
        self.config = self._load_config()
        self._context_order_cache = {}
        self.version_hash = self._compute_version_hash()
        if validate:
            for schema_error in self.validate_schema():
                logger.warning("Config schema error: %s", schema_error)
            for message in self.config_notices():
                logger.warning("Config: %s", message)
            self.validate_weights(verbose=True)

    def _load_config(self):
        """Load config from file.

        The file is the operator's OVERRIDE, resolved on top of the defaults
        this package ships — so it may hold three keys, or none, and every
        section it does not mention still has the shipped value. An absent
        file is therefore an empty override rather than an error, but only
        when nobody NAMED it: a path passed as ``config_path`` or through
        $FACET_CONFIG that is not there is a typo or a broken mount, and
        reading that as "no overrides" would silently score with defaults the
        operator never chose.

        Raises:
            FileNotFoundError: If a NAMED config path doesn't exist
            ValueError: If the resolved config is not v4.0 format (no
                'categories' array), which now means the shipped defaults
                themselves are broken
        """
        try:
            config = load_resolved(self.config_path, named=self._config_path_is_named)
        except FileNotFoundError:
            raise
        except Exception as e:
            raise ValueError(f"Could not load config from {self.config_path}: {e}")

        # Validate v4 format
        if 'categories' not in config:
            raise ValueError(
                f"Config file {self.config_path} is not v4.0 format (missing 'categories' array).\n"
                f"Config must have a 'categories' array with category definitions."
            )

        # Environment override for the VRAM profile. Lets a single mounted config
        # serve every Docker profile (legacy/8gb/12gb/16gb/24gb/auto) via an env var
        # instead of editing the JSON — e.g. `FACET_VRAM_PROFILE=8gb`. Invalid
        # values are ignored with a warning so a typo can't silently mis-scan.
        env_profile = os.environ.get('FACET_VRAM_PROFILE', '').strip()
        if env_profile:
            valid_profiles = {'auto', VRAM_MINIMUM_PROFILE,
                              *(name for name, _ in VRAM_PROFILE_THRESHOLDS_GB)}
            if env_profile in valid_profiles:
                # Remember what the FILE said, so :meth:`save_config` can put it
                # back before writing. Without that, any write -- and
                # ``validate_weights`` triggers one whenever it corrects a
                # category -- persists this process's env value into the
                # operator's override, turning a per-container knob into a
                # permanent setting that every other container sharing the
                # mount then inherits. Recorded even when it is absent (None),
                # because "the file did not set this" is exactly what has to be
                # restored for the key to stay out of the delta.
                self._vram_profile_from_file = config.get('models', {}).get('vram_profile')
                self._vram_profile_from_env = env_profile
                config.setdefault('models', {})['vram_profile'] = env_profile
                logger.info("VRAM profile overridden by FACET_VRAM_PROFILE=%s", env_profile)
            else:
                logger.warning(
                    "Ignoring FACET_VRAM_PROFILE=%r (not one of %s)",
                    env_profile, sorted(valid_profiles),
                )

        return config

    def _merge_configs(self, base, override):
        """Deep merge override into base config."""
        result = base.copy()
        for key, value in override.items():
            if key in result and isinstance(result[key], dict) and isinstance(value, dict):
                result[key] = self._merge_configs(result[key], value)
            else:
                result[key] = value
        return result

    def _compute_version_hash(self):
        """Compute a hash of the config for tracking which version was used."""
        config_str = json.dumps(self.config, sort_keys=True)
        # The effective mode (file value after the $FACET_LICENSING_MODE override)
        # changes the scoring weights, so it must change the hash. Default mode
        # appends nothing, which keeps every existing hash unchanged.
        import licensing
        mode = licensing.licensing_block(self.config)['mode']
        if mode != licensing.MODE_DEFAULT:
            config_str += f"|licensing_mode={mode}"
        return hashlib.md5(config_str.encode()).hexdigest()[:12]

    @staticmethod
    def normalize_weights_to_100(weights_dict, skip_within_tolerance=True):
        """Normalize a dict of weights to sum to exactly 100.

        Uses proportional scaling with the last weight getting the remainder
        to ensure the sum is exactly 100 (avoids rounding errors).

        Args:
            weights_dict: Dict of {key: value} where values are percentages
            skip_within_tolerance: If True, skip normalization when total is
                within NORMALIZATION_TOLERANCE of 100%

        Returns:
            Dict of {key: new_value} with values summing to exactly 100,
            or None if weights_dict is empty, sums to 0, or within tolerance
        """
        if not weights_dict:
            return None

        total = sum(weights_dict.values())
        if total == 0:
            return None

        if abs(total - 100) <= 0.01:
            # Already at 100%, no change needed
            return None

        # Skip normalization if within tolerance to preserve targeted changes
        if skip_within_tolerance and abs(total - 100) <= NORMALIZATION_TOLERANCE:
            return None

        scale_factor = 100.0 / total
        new_weights = {}
        running_total = 0

        # Sort by value descending - largest weights get rounded, smallest gets remainder
        sorted_keys = sorted(weights_dict.keys(), key=lambda k: weights_dict[k], reverse=True)

        for i, key in enumerate(sorted_keys):
            old_val = weights_dict[key]
            if i == len(sorted_keys) - 1:
                # Last weight gets remainder to ensure exact 100%
                new_val = max(0, 100 - running_total)
            else:
                new_val = round(old_val * scale_factor)
            running_total += new_val
            new_weights[key] = new_val

        return new_weights

    def validate_weights(self, verbose=True):
        """Validate and auto-correct weight percentages per category.

        Auto-corrections applied:
        1. Convert decimals to percentages (0.30 -> 30)
        2. Clamp negative values to 0
        3. Round floats to integers
        4. Normalize weights to sum to exactly 100%

        Args:
            verbose: If True, print validation results

        Returns:
            Tuple of (is_valid: bool, corrected_categories: list of category names)
        """
        categories = self.config.get('categories', [])
        corrected_categories = []

        for cat in categories:
            category = cat.get('name', 'unnamed')
            cat_weights = cat.get('weights', {})

            if not isinstance(cat_weights, dict):
                continue

            # Collect all *_percent keys and values
            percent_items = {}
            invalid_keys = []
            for key, value in cat_weights.items():
                if key.endswith('_percent') and isinstance(value, (int, float)):
                    # Check if this is a valid weight key
                    base_key = key[:-8]  # Remove '_percent'
                    if base_key in VALID_WEIGHT_COLUMNS:
                        percent_items[key] = value
                    else:
                        invalid_keys.append(key)

            # Skip categories without percentage weights
            if not percent_items:
                continue

            # Snapshot which keys the user actually set, before 0b below zero-pads
            # percent_items out to every valid column — the decimal heuristic in
            # step 1 must judge ambiguity only on what the user provided.
            user_set_keys = set(percent_items)

            corrections = []

            # === 0. Remove invalid weight keys ===
            for key in invalid_keys:
                corrections.append(f"  {key}: removed (not a valid weight)")
                del cat_weights[key]

            # === 0b. Add missing valid weight keys with value 0 ===
            for valid_key in VALID_WEIGHT_COLUMNS:
                key = f"{valid_key}_percent"
                if key not in cat_weights:
                    cat_weights[key] = 0
                    percent_items[key] = 0
                    corrections.append(f"  {key}: added (default 0)")

            # === 1. Convert decimals to percentages ===
            # If all *user-set* values are <= 1 and sum <= 1, assume they're decimals.
            # Must judge only user_set_keys, not the post-0b percent_items: 0b zero-pads
            # every valid column, which would make len(...) > 1 always true and
            # misinterpret a single small user-set value (e.g. {"tech_sharpness_percent": 1})
            # as a decimal fraction and inflate it to 100.
            user_set_items = {k: percent_items[k] for k in user_set_keys}
            all_small = all(v <= 1 for v in user_set_items.values())
            total_small = sum(user_set_items.values()) <= 1.01
            if all_small and total_small and len(user_set_items) > 1:
                for key, value in user_set_items.items():
                    new_value = round(value * 100)
                    if new_value != value:
                        corrections.append(f"  {key}: {value} -> {new_value} (decimal to percent)")
                        cat_weights[key] = new_value
                        percent_items[key] = new_value

            # === 2. Clamp negative values to 0 ===
            for key, value in percent_items.items():
                if value < 0:
                    corrections.append(f"  {key}: {value} -> 0 (negative clamped)")
                    cat_weights[key] = 0
                    percent_items[key] = 0

            # === 3. Round floats to integers ===
            for key, value in percent_items.items():
                if isinstance(value, float) and value != int(value):
                    new_value = round(value)
                    corrections.append(f"  {key}: {value} -> {new_value} (rounded)")
                    cat_weights[key] = new_value
                    percent_items[key] = new_value

            # === 4. Normalize to 100% ===
            new_weights = self.normalize_weights_to_100(percent_items)
            if new_weights:
                old_total = sum(percent_items.values())
                for key in percent_items:
                    if new_weights[key] != percent_items[key]:
                        corrections.append(f"  {key}: {percent_items[key]} -> {new_weights[key]}")
                    cat_weights[key] = new_weights[key]
                if verbose and not corrections:
                    # Only show normalization message if no other corrections
                    logger.info("Normalized '%s' weights from %s%% to 100%%", category, old_total)

            if corrections:
                corrected_categories.append(category)
                if verbose:
                    logger.info("Corrected '%s' weights:", category)
                    for c in corrections:
                        logger.info(c)

        # Save config if any categories were corrected
        if corrected_categories:
            self.save_config()
            self.version_hash = self._compute_version_hash()
            if verbose:
                logger.info("Saved corrected config to %s", self.config_path)

        is_valid = len(corrected_categories) == 0
        if verbose and is_valid:
            logger.info("Config validation passed: all %d categories have valid weight totals", len(categories))

        return is_valid, corrected_categories

    def save_config(self):
        """Save the operator's OVERRIDE back to the config file.

        ``self.config`` is the resolved config -- the shipped defaults with the
        file laid over them -- so writing it verbatim would copy every shipped
        default into a file that is meant to record only what differs.

        The delta is computed BEFORE the file is opened. ``open(path, 'w')``
        truncates immediately, and subtracting the defaults reads them off
        disk -- so computing it inside the ``with`` put a file read between the
        truncation and the write. This is the one config writer that takes no
        backup first, so a raise in that window left the operator's only copy
        of their overrides at zero bytes.

        $FACET_VRAM_PROFILE is put back to whatever the FILE said before the
        delta is computed. ``_load_config`` folds that variable into
        ``self.config`` in place, so writing the resolved dict persisted this
        process's env value: with ``FACET_VRAM_PROFILE=8gb`` set, a single
        ``validate_weights`` correction was enough to leave
        ``{"models": {"vram_profile": "8gb"}}`` in the override. That is the
        opposite of what the variable is documented to do -- let one mounted
        config serve every Docker profile -- because the next container reading
        that mount then inherits 8gb whatever its own variable says.
        """
        env_profile = getattr(self, '_vram_profile_from_env', None)
        models = self.config.get('models')
        restore = (
            env_profile is not None
            and isinstance(models, dict)
            and models.get('vram_profile') == env_profile
        )
        if not restore:
            write_user_config(self.config_path, self.config)
            return
        if self._vram_profile_from_file is None:
            del models['vram_profile']
        else:
            models['vram_profile'] = self._vram_profile_from_file
        try:
            write_user_config(self.config_path, self.config)
        finally:
            # This process keeps running on the profile it loaded with, so the
            # override goes back the moment the file is written -- and on a
            # raise too, or a failed save would silently move the running
            # scorer onto a different profile mid-scan.
            models['vram_profile'] = env_profile

    def get_weights(self, category):
        """Get weights for a scoring category (portrait, human_others, others).

        Converts percentage values (e.g., 'face_quality_percent': 30) to decimals
        (e.g., 'face_quality': 0.30) for backward compatibility with scoring logic.
        Also merges in modifiers (like 'bonus').

        Weights are normalized to sum to 1.0 so scoring works correctly even if
        config percentages don't sum to exactly 100%.
        """
        # Find the category in the categories array
        for cat in self.config.get('categories', []):
            if cat.get('name') == category:
                converted = normalise_percent_weights(cat.get('weights', {}))

                # Merge modifiers (like 'bonus', 'noise_tolerance_multiplier')
                converted.update(cat.get('modifiers', {}))
                return converted

        return {}  # Category not found

    def get_scoring_limits(self):
        """Get scoring range limits and precision."""
        scoring = self.config.get('scoring', {})
        return {
            'score_min': scoring.get('score_min', 0.0),
            'score_max': scoring.get('score_max', 10.0),
            'score_precision': scoring.get('score_precision', 2),
        }

    def get_threshold(self, name):
        """Get a threshold value."""
        return self.config.get('thresholds', {}).get(name, 0)

    def get_composition_weights(self):
        """Get composition analysis weights."""
        return self.config.get('composition', {})

    def get_normalization_settings(self):
        """Get normalization method settings."""
        return self.config.get('normalization', {})

    def get_processing_settings(self):
        """Get unified processing settings.

        Returns settings for both GPU batch processing and RAM chunk processing
        (multi-pass mode). Includes auto-tuning configuration and thumbnail settings.
        """
        return self.config.get('processing', {
            'mode': 'auto',
            'gpu_batch_size': 16,
            'ram_chunk_size': 100,
            'num_workers': 4,
            'auto_tuning': {
                'enabled': True,
                'monitor_interval_seconds': 5,
                'tuning_interval_images': 50,
                'min_processing_workers': 1,
                'max_processing_workers': 24,
                'min_gpu_batch_size': 2,
                'max_gpu_batch_size': 32,
                'min_ram_chunk_size': 10,
                'max_ram_chunk_size': 500,
                'memory_limit_percent': 85,
                'cpu_target_percent': 80,
                'metrics_print_interval_seconds': 30,
            },
            'thumbnails': {
                'photo_size': 640,
                'photo_quality': 80,
                'face_padding_ratio': 0.3,
            }
        })

    def get_raw_decode_settings(self):
        """Get RAW demosaic and embedded-preview settings."""
        block = self.config.get('raw_decode', {})
        if not isinstance(block, dict):
            return dict(RAW_DECODE_DEFAULTS)
        return {**RAW_DECODE_DEFAULTS, **block}

    def get_hdr_pq_tonemap_settings(self):
        """Get HDR PQ (ST 2084) -> SDR sRGB tone-mapping settings for HEIF stills.

        The nested ``white_point`` block is merged key-by-key (see
        :func:`merge_hdr_pq_tonemap_settings`).
        """
        return merge_hdr_pq_tonemap_settings(self.config.get('hdr_pq_tonemap', {}))

    def get_scanning_settings(self):
        """Get directory scanning settings.

        Returns settings for directory traversal during photo scanning,
        including whether to skip hidden directories and which directory
        names (fnmatch globs, e.g. Synology's ``@eaDir``) to prune.
        """
        return self.config.get('scanning', {
            'skip_hidden_directories': True,
            'skip_directories': ['@eaDir', '#recycle', '#snapshot', '@Recycle', '*.photoslibrary'],
            'skip_raw': False,
        })

    def get_exif_adjustments(self):
        """Get EXIF-based scoring adjustment settings."""
        return self.config.get('exif_adjustments', {
            'iso_sharpness_compensation': True,
            'aperture_isolation_boost': True
        })

    def get_exposure_settings(self):
        """Get exposure analysis settings."""
        return self.config.get('exposure', {
            'shadow_clip_threshold_percent': 15,
            'highlight_clip_threshold_percent': 10,
            'silhouette_detection': True
        })

    def get_penalty_settings(self):
        """Get penalty settings for noise, oversaturation, and leading lines blend."""
        return self.config.get('penalties', {
            'noise_sigma_threshold': 4.0,
            'noise_max_penalty_points': 1.5,
            'noise_penalty_per_sigma': 0.3,
            'leading_lines_blend_percent': 30
        })

    def get_analysis_settings(self):
        """Get analysis thresholds for --compute-percentiles recommendations."""
        return self.config.get('analysis', {
            'aesthetic_max_threshold': 9.0,
            'aesthetic_target': 9.5,
            'quality_avg_threshold': 7.5,
            'quality_weight_threshold_percent': 10,
            'correlation_dominant_threshold': 0.5,
            'category_min_samples': 50,
            'category_imbalance_threshold': 0.5,
            'score_clustering_std_threshold': 1.0,
            'top_score_threshold': 8.5,
            'exposure_avg_threshold': 8.0
        })

    def get_face_detection_settings(self):
        """Get face detection settings (confidence threshold, min face size)."""
        return self.config.get('face_detection', {
            'min_confidence_percent': 65,
            'min_face_size': 20
        })

    def get_monochrome_settings(self):
        """Get monochrome/B&W detection settings."""
        return self.config.get('monochrome_detection', {
            'saturation_threshold_percent': 10
        })

    def get_tagging_settings(self):
        """Get general tagging settings (enabled, max_tags).

        Note: Tagging model is configured per-profile in models.profiles.*.tagging_model.
        Use get_model_for_task('tagging') to get the configured model.
        The CLIP/SigLIP tag gate is tag_threshold_percent in the active
        profile's clip block (get_clip_config()); utils.tags.get_tag_params
        reads both.
        """
        return self.config.get('tagging', {
            'enabled': True,
            'max_tags': 5
        })

    def get_burst_detection_settings(self):
        """Get burst detection settings (similarity threshold, time window, rapid burst, cosine gate)."""
        return self.config.get('burst_detection', {
            'similarity_threshold_percent': 70,
            'time_window_minutes': 0.8,
            'rapid_burst_seconds': 0.4,
            'embedding_cosine_threshold': 0.0,
        })

    def get_sequence_detection_settings(self):
        """Get exposure-bracket detection settings.

        Returns only what the config carries; `utils.sequence.DEFAULTS` supplies
        the rest, so a partial block tunes one threshold without having to
        restate the others.
        """
        return self.config.get('sequence_detection', {})

    def get_panorama_detection_settings(self):
        """Get panorama detection settings.

        Returns only what the config carries; `utils.panorama.DEFAULTS` supplies
        the rest, so a partial block tunes one threshold without having to
        restate the others.
        """
        return self.config.get('panorama_detection', {})

    def get_duplicate_detection_settings(self):
        """Get duplicate detection settings.

        Two-stage near-dup keys (with safe defaults when absent):
        - enabled: run global near-duplicate detection at the end of a scan
          (default False).
        - similarity_threshold_percent: strict pHash-only Hamming gate used when
          an embedding is missing for either photo (backward-compatible path).
        - prefilter_hamming: looser Hamming gate for the stage-1 candidate set
          when both photos have embeddings (recall); coerced to be >= the strict
          gate so two-stage is never stricter than pHash-only.
        - embedding_cosine_threshold: stage-2 SigLIP/CLIP cosine gate (precision);
          a loose-pHash candidate only merges if cosine >= this.
        """
        return self.config.get('duplicate_detection', {
            'enabled': False,
            'similarity_threshold_percent': 90,
            'prefilter_hamming': 12,
            'embedding_cosine_threshold': 0.90,
        })

    def get_extended_iqa_settings(self, qrealign_weighted=False):
        """Get the optional extended-IQA tier flags, as plain bools.

        These gate the heavy/experimental scorers that are NEVER a replacement
        for TOPIQ — they add supplementary columns only:
        - qrealign: Q-ReAlign LLM-based IQA (native ``transformers``).
          Tri-state: ``true`` | ``false`` | ``"auto"`` (the default), resolved
          by :func:`resolve_qrealign`. ``qrealign_weighted`` is for a preview
          of a ``qrealign_percent`` weight that is not saved yet.
        - aesthetic_v25: Aesthetic Predictor V2.5 (light SigLIP head, ~2GB).
          Plain bool, OFF by default.
        - deqa: DeQA-Score VLM (very heavy; 16GB+ GPU to validate). Plain bool,
          OFF by default.

        Returns:
            dict of {'qrealign': bool, 'aesthetic_v25': bool, 'deqa': bool} —
            every value is a resolved bool, so callers never re-interpret
            'auto'.
        """
        section = self.config.get('iqa_extended', {})
        qrealign = resolve_qrealign(self.config, self._resolved_vram_profile,
                                    weighted=qrealign_weighted)
        return {
            'qrealign': qrealign,
            'aesthetic_v25': bool(section.get('aesthetic_v25', False)),
            'deqa': bool(section.get('deqa', False)),
        }

    def get_qrealign_size(self):
        """Q-ReAlign size loaded by the native scorer: ``"mini"`` | ``"lite"``."""
        return self.config.get('iqa_extended', {}).get('qrealign_size', 'mini')

    def get_face_clustering_settings(self, embedding_model=None):
        """Get face clustering settings with the thresholds of one embedding model.

        ``auto_merge_distance_percent`` and ``merge_threshold`` are distances and
        similarities in a model's own embedding space, so they live under
        ``face_clustering.thresholds_by_model`` and are flattened into the result
        for ``embedding_model`` (default: the active model). A model with no
        entry raises ``ValueError``: a threshold tuned for another space would
        silently mis-merge people.
        """
        from db.embedding_space import ARCFACE_MODEL, SFACE_MODEL, active_embedding_model
        settings = dict(self.config.get('face_clustering', {
            'enabled': True,
            'min_faces_per_person': 2,
            'min_samples': 2,
            'clustering_algorithm': 'boruvka_balltree',
            'leaf_size': 40,
            'use_gpu': 'auto',
            'thresholds_by_model': {
                ARCFACE_MODEL: {'auto_merge_distance_percent': 0, 'merge_threshold': 0.6},
                SFACE_MODEL: {'auto_merge_distance_percent': 0, 'merge_threshold': 0.65},
            },
        }))
        by_model = settings.pop('thresholds_by_model', {})
        model = embedding_model or active_embedding_model(self)
        if model not in by_model:
            raise ValueError(
                f"face_clustering.thresholds_by_model has no entry for {model!r}")
        settings.update(by_model[model])
        return settings

    def get_face_processing_settings(self):
        """Get face processing settings (thumbnails, crop, parallel workers)."""
        from utils.detection import DEFAULT_FACE_THUMBNAIL_QUALITY  # utils imports this module
        return self.config.get('face_processing', {
            'crop_padding': 0.3,
            'use_db_thumbnails': True,
            'face_thumbnail_size': 640,
            'face_thumbnail_quality': DEFAULT_FACE_THUMBNAIL_QUALITY,
            'extract_workers': 2,
            'extract_batch_size': 16,
            'refill_workers': 4,
            'refill_batch_size': 100,
            'auto_tuning': {
                'enabled': True,
                'memory_limit_percent': 80,
                'min_batch_size': 8,
                'monitor_interval_seconds': 5
            }
        })

    def get_comparison_mode_settings(self):
        """Get pairwise comparison mode settings."""
        return self.config.get('viewer', {}).get('comparison_mode', {
            'enabled': False,
            'min_comparisons_for_optimization': 50,
            'pair_selection_strategy': 'uncertainty',
            'show_current_scores': False
        })

    def get_model_config(self):
        """Get model configuration including VRAM profile and model settings."""
        default_models = {
            'vram_profile': 'legacy',
            'profiles': {
                'legacy': {
                    'aesthetic_model': 'clip-mlp',
                    'composition_model': 'rule-based',
                    'tagging_model': 'clip',
                    'description': 'CLIP+MLP aesthetic, rule-based composition (~2GB VRAM)'
                },
                '8gb': {
                    'aesthetic_model': 'clip-mlp',
                    'composition_model': 'samp-net',
                    'tagging_model': 'clip',
                    'description': 'CLIP+MLP aesthetic, SAMP-Net composition (~2GB VRAM)'
                },
                '12gb': {
                    'aesthetic_model': 'topiq',
                    'composition_model': 'samp-net',
                    'tagging_model': 'qwen3.5-2b',
                    'description': 'TOPIQ aesthetic, SAMP-Net composition (same models as 16gb, 3 passes by default in 11.5-14GB VRAM)'
                },
                '16gb': {
                    'aesthetic_model': 'topiq',
                    'composition_model': 'samp-net',
                    'tagging_model': 'qwen3.5-2b',
                    'description': 'TOPIQ aesthetic, SAMP-Net composition (~14GB VRAM)'
                },
                '24gb': {
                    'aesthetic_model': 'topiq',
                    'composition_model': 'samp-net',
                    'tagging_model': 'qwen3.5-4b',
                    'description': 'TOPIQ aesthetic, SAMP-Net composition (~18GB VRAM)'
                }
            },
            'qwen2_vl': {
                'model_path': 'Qwen/Qwen2-VL-2B-Instruct',
                'torch_dtype': 'bfloat16',
                'max_new_tokens': 256
            },
            'clip': {
                'model_name': 'ViT-L-14',
                'pretrained': 'laion2b_s32b_b82k',
                'search_threshold_percent': 15
            }
        }
        return self._merge_configs(default_models, self.config.get('models', {}))

    def get_clip_config(self):
        """Resolve CLIP/SigLIP model config based on active VRAM profile.

        'auto' is resolved to the detected profile first: read raw, it would
        fall through to the legacy block on every auto install.

        Returns:
            dict with 'model_name', 'pretrained', 'embedding_dim', etc.
        """
        profile_name = self._resolved_vram_profile()
        model_config = self.get_model_config()
        profiles = model_config.get('profiles', {})
        active_profile = profiles.get(profile_name, profiles.get('legacy', {}))
        clip_config_key = active_profile.get('clip_config', 'clip')
        return model_config.get(clip_config_key, model_config.get('clip', {}))

    def get_samp_net_config(self):
        """Get SAMP-Net model configuration for composition scoring."""
        models_config = self.get_model_config()
        return models_config.get('samp_net', {'model_path': 'pretrained_models/samp_net.pth'})

    def _resolved_vram_profile(self) -> str:
        """The active VRAM profile name, with 'auto' resolved to the detected one.

        Single place that turns the configured profile into a concrete one, so
        every profile-conditional feature agrees on the answer. The
        FACET_VRAM_PROFILE env override is already folded into
        models.vram_profile by _load_config, so it is honored here too.
        """
        profile_name = self.get_model_config().get('vram_profile', 'legacy')
        if profile_name == 'auto':
            # Resolve 'auto' to the detected profile (in-memory, once) so the
            # lookup never falls through to the legacy profile.
            self.check_vram_profile_compatibility(verbose=False)
            profile_name = self.get_model_config().get('vram_profile', 'legacy')
        return profile_name

    def get_model_for_task(self, task: str) -> str:
        """Get the model name configured for a specific task (aesthetic, composition, tagging).

        Args:
            task: One of 'aesthetic', 'composition', or 'tagging'

        Returns:
            Model name string (e.g., 'topiq', 'samp-net', 'rule-based')
        """
        models_config = self.get_model_config()
        profile_name = self._resolved_vram_profile()
        profiles = models_config.get('profiles', {})
        profile = profiles.get(profile_name, profiles.get('legacy', {}))

        task_key = f'{task}_model'
        return profile.get(task_key, 'rule-based')

    def is_using_samp_net(self) -> bool:
        """Check if SAMP-Net is configured for composition scoring."""
        return self.get_model_for_task('composition') == 'samp-net'

    @staticmethod
    def detect_gpu_vram_gb():
        """Detect usable GPU VRAM in gigabytes.

        A card whose compute capability this PyTorch build ships no kernels
        for reports its VRAM happily and then dies on the first real op, so
        the sizing goes through utils.device.is_device_available rather than
        torch.cuda.is_available (issue #119).

        Returns:
            Float representing VRAM in GB, or None if no usable GPU
        """
        try:
            import torch

            from utils.device import is_device_available
            if not is_device_available("cuda", torch_module=torch):
                return None
            # Get VRAM of the first GPU (index 0)
            vram_bytes = torch.cuda.get_device_properties(0).total_memory
            vram_gb = vram_bytes / (1024 ** 3)
            return round(vram_gb, 1)
        except Exception:
            return None

    @staticmethod
    def suggest_profile_for_unified_memory(total_memory_gb):
        """Pick a profile for an Apple Metal machine from its total unified memory.

        Metal has no dedicated VRAM, so the CUDA sizing path has no number to
        read there. Unified memory is system RAM: the models share it with
        macOS, the window server and every other running application, and a Mac
        that swaps is far slower than one on a smaller profile. Each threshold
        in UNIFIED_MEMORY_PROFILE_THRESHOLDS_GB therefore asks for about twice
        the profile's model footprint (legacy ~2GB, 8gb ~6GB, 16gb ~14GB (12gb
        has no Mac tier: no Mac ships 12GB of unified memory), 24gb
        ~20GB of weights plus inference), never less than that footprint plus
        8GB left to the rest of the system, rounded up to a memory
        configuration Apple actually ships.

        Args:
            total_memory_gb: Total unified memory in GB

        Returns:
            Profile name: 'legacy', '8gb', '16gb', or '24gb'
        """
        for profile, minimum_gb in UNIFIED_MEMORY_PROFILE_THRESHOLDS_GB:
            if total_memory_gb >= minimum_gb:
                return profile
        return UNIFIED_MEMORY_MINIMUM_PROFILE

    @staticmethod
    def profile_for_vram(vram_gb):
        """The richest CUDA profile whose VRAM_PROFILE_THRESHOLDS_GB minimum ``vram_gb`` reaches.

        The single auto-detect table; ``ModelManager.get_recommended_profile`` calls this.
        """
        for profile, minimum_gb in VRAM_PROFILE_THRESHOLDS_GB:
            if vram_gb >= minimum_gb:
                return profile
        return VRAM_MINIMUM_PROFILE

    @staticmethod
    def suggest_vram_profile(vram_gb=None):
        """Suggest the appropriate VRAM profile based on detected or provided VRAM.

        A CUDA device is sized from its dedicated VRAM. Apple Metal reports no
        such figure, so it is sized from total unified memory instead (see
        suggest_profile_for_unified_memory) and the returned VRAM stays None
        rather than borrowing a number that does not exist there.

        A card this PyTorch build ships no kernels for yields no VRAM either,
        but it is present: the message says so instead of "No GPU detected",
        which would contradict --doctor's own arch diagnosis (issue #119).

        Args:
            vram_gb: VRAM in GB (if None, will auto-detect)

        Returns:
            Tuple of (suggested_profile: str, vram_gb: float or None, message: str)
        """
        if vram_gb is None:
            vram_gb = ScoringConfig.detect_gpu_vram_gb()

        if vram_gb is None:
            try:
                from utils.device import mps_available
                has_mps = mps_available()
            except Exception:
                has_mps = False
            force_cpu = os.environ.get('FACET_DEVICE', 'auto').strip().lower() == 'cpu'
            mismatch = None if has_mps else _unusable_cuda_status()
            no_gpu = _gpu_absence_label(mismatch)
            profile = UNIFIED_MEMORY_MINIMUM_PROFILE
            ram_gb = _readable_system_ram_gb()
            if ram_gb is None:
                msg = (
                    "Apple Metal (MPS) detected, using legacy profile"
                    if has_mps and not force_cpu else
                    f"{no_gpu}, using legacy (CPU-only) profile"
                )
            elif has_mps and not force_cpu:
                profile = ScoringConfig.suggest_profile_for_unified_memory(ram_gb)
                msg = (
                    f"Apple Metal (MPS) detected, {ram_gb:.0f}GB unified memory - "
                    f"{profile} profile (sized from total unified memory; "
                    "Torch models accelerated, InsightFace on CPU)"
                )
            elif has_mps:
                msg = (
                    f"Apple Metal (MPS) available, {ram_gb:.0f}GB RAM - "
                    "legacy profile (FACET_DEVICE=cpu)"
                )
            elif ram_gb >= 8:
                msg = f"{no_gpu}, {ram_gb:.0f}GB RAM - legacy profile (TOPIQ + SAMP-Net on CPU)"
            else:
                msg = f"{no_gpu}, {ram_gb:.0f}GB RAM - legacy profile (limited CPU mode)"
            if mismatch is not None:
                msg += f"\n  {mismatch.reason}"
            msg += "\n  Tip: run 'python facet.py --doctor' for GPU setup diagnostics"
            return profile, None, msg

        # Profile recommendations based on VRAM
        profile = ScoringConfig.profile_for_vram(vram_gb)
        label = {
            'legacy': 'CLIP-MLP + SAMP-Net, CPU',
            '8gb': 'CLIP-MLP + SAMP-Net',
            '12gb': 'TOPIQ + SigLIP 2 + Qwen3.5-2B, 3 passes by default',
            '16gb': 'TOPIQ + SigLIP 2 + Qwen3.5-2B',
            '24gb': 'TOPIQ + SigLIP 2 + Qwen3.5-4B',
        }[profile]
        msg = f"Detected {vram_gb:.1f}GB VRAM - recommended profile: {profile} ({label})"

        return profile, vram_gb, msg

    def check_vram_profile_compatibility(self, verbose=True):
        """Check if the configured VRAM profile is compatible with available hardware.

        If vram_profile is "auto", automatically selects the best profile based on
        detected VRAM and updates the config in memory.

        Args:
            verbose: If True, print warnings/suggestions

        Returns:
            Tuple of (is_compatible: bool, suggested_profile: str, message: str)
        """
        current_profile = self.get_model_config().get('vram_profile', 'legacy')
        suggested_profile, vram_gb, msg = self.suggest_vram_profile()

        # Handle "auto" profile - automatically select best profile
        if current_profile == 'auto':
            if verbose:
                logger.info("Auto-detecting VRAM profile: %s", msg)

            # Update config in memory to use the resolved profile
            if 'models' in self.config:
                self.config['models']['vram_profile'] = suggested_profile
            current_profile = suggested_profile

            return True, suggested_profile, msg

        if vram_gb is None:
            try:
                from utils.device import mps_available
                has_mps = (
                    mps_available()
                    and os.environ.get('FACET_DEVICE', 'auto').strip().lower() != 'cpu'
                )
            except Exception:
                has_mps = False
            if current_profile != 'legacy':
                if has_mps:
                    if verbose:
                        logger.info(
                            "Profile '%s' on Metal: unified memory is not dedicated VRAM, so the "
                            "profile is taken as configured rather than sized automatically",
                            current_profile)
                        logger.info("  Set vram_profile to 'auto' to size it from total unified memory instead")
                    return True, current_profile, "OK (MPS mode, profile as configured)"
                mismatch = _unusable_cuda_status()
                if verbose:
                    if mismatch is not None:
                        logger.warning(
                            "GPU present but unusable by this PyTorch build, so profile '%s' "
                            "cannot run: %s", current_profile, mismatch.reason)
                    else:
                        logger.warning("No GPU does not support VRAM profile '%s'", current_profile)
                    logger.warning("  Consider setting vram_profile to 'legacy' or 'auto' in scoring_config.json")
                    logger.warning("  Tip: run 'python facet.py --doctor' for GPU setup diagnostics")
                if mismatch is not None:
                    return False, 'legacy', f"{_gpu_absence_label(mismatch)}: {mismatch.reason}"
                return False, 'legacy', _gpu_absence_label(mismatch)
            return True, current_profile, "OK (MPS mode)" if has_mps else "OK (CPU mode)"

        # Define VRAM requirements for each profile
        profile_requirements = {
            VRAM_MINIMUM_PROFILE: 2,
            **{name: minimum for name, minimum in VRAM_PROFILE_THRESHOLDS_GB},
        }

        required_vram = profile_requirements.get(current_profile, 0)

        if vram_gb < required_vram:
            if verbose:
                logger.warning("Profile '%s' requires ~%.1fGB VRAM, but only %.1fGB detected", current_profile, required_vram, vram_gb)
                logger.warning("  %s", msg)
                logger.warning("  Consider setting vram_profile to '%s' or 'auto' in scoring_config.json", suggested_profile)
            return False, suggested_profile, f"Insufficient VRAM for {current_profile}"

        if verbose and current_profile != suggested_profile:
            # Profile is compatible but could use a better one
            logger.info("Note: %s", msg)

        return True, current_profile, "OK"

    def _tag_vocabulary_collisions(self):
        """Find tag names redefined with a *different* synonym list.

        Used by get_tag_vocabulary() to warn instead of silently overwriting
        — plain dict.update() has no collision check on its own, so two
        categories (or a category and standalone_tags) claiming the same tag
        name would otherwise drop a synonym list library-wide without a trace.

        Returns:
            List of human-readable collision descriptions.
        """
        vocabulary = {}
        collisions = []
        for cat in self.config.get('categories', []):
            tags = cat.get('tags', {})
            if not isinstance(tags, dict):
                continue
            for tag_name, synonyms in tags.items():
                if tag_name in vocabulary and vocabulary[tag_name] != synonyms:
                    collisions.append(
                        f"tag '{tag_name}': category '{cat.get('name', 'unnamed')}' "
                        f"redefines synonyms {vocabulary[tag_name]!r} -> {synonyms!r}"
                    )
                vocabulary[tag_name] = synonyms
        standalone = self.config.get('standalone_tags', {})
        if isinstance(standalone, dict):
            for tag_name, synonyms in standalone.items():
                if tag_name in vocabulary and vocabulary[tag_name] != synonyms:
                    collisions.append(
                        f"tag '{tag_name}': standalone_tags redefines synonyms "
                        f"{vocabulary[tag_name]!r} -> {synonyms!r}"
                    )
                vocabulary[tag_name] = synonyms
        return collisions

    def get_tag_vocabulary(self):
        """Build tag vocabulary from all category tags and standalone tags.

        Returns dict: {tag_name: [synonyms]} aggregated from all categories
        plus any standalone_tags defined at the top level. When two entries
        claim the same tag name with different synonyms, the last one
        encountered wins (dict.update() semantics) and a warning is logged —
        see _tag_vocabulary_collisions().
        """
        for collision in self._tag_vocabulary_collisions():
            logger.warning("get_tag_vocabulary: %s (last definition wins)", collision)
        vocabulary = {}
        # Add tags from categories
        for cat in self.config.get('categories', []):
            tags = cat.get('tags', {})
            if isinstance(tags, dict):
                vocabulary.update(tags)
        # Add standalone tags (detection-only, no category)
        standalone = self.config.get('standalone_tags', {})
        if isinstance(standalone, dict):
            vocabulary.update(standalone)
        return vocabulary

    def get_art_tags(self):
        """Get set of tags that indicate artwork."""
        return set(self.get_category_tags('art'))

    def get_narrative_moments_config(self):
        """Return the narrative_moments config block (empty/disabled if absent)."""
        nm = self.config.get('narrative_moments', {})
        if not isinstance(nm, dict):
            return {'enabled': False}
        return nm

    def get_active_event_type(self):
        """Return the configured default event type (e.g. 'general')."""
        return self.get_narrative_moments_config().get('default_event_type', 'general')

    def get_narrative_moment_vocabulary(self, event_type=None):
        """Return ``{moment: [prompt synonyms]}`` for the active/given event type.

        The narrative-moment analog of ``get_tag_vocabulary()``. Insertion order
        of the moments is the canonical chronological order used by L2 smoothing.
        """
        nm = self.get_narrative_moments_config()
        event_types = nm.get('event_types', {})
        et = event_type or nm.get('default_event_type', 'general')
        vocab = event_types.get(et, {})
        return vocab if isinstance(vocab, dict) else {}

    def get_moment_transitions(self, event_type=None):
        """Return the L2 transition params plus the canonical moment order."""
        nm = self.get_narrative_moments_config()
        transitions = dict(nm.get('transitions', {}))
        transitions['order'] = list(self.get_narrative_moment_vocabulary(event_type).keys())
        return transitions

    def get_moment_priors(self, event_type=None):
        """Return the L1 prior settings + resolved rule list for an event type.

        Per-event-type ``priors.event_types.<et>.rules`` overrides the global
        ``priors.rules`` when present, so the shared list stays vocabulary-clean
        while a custom vocab (e.g. ``wedding``) can ship its own boosts. Each
        rule is ``{kind, when, boost}`` (see ``MomentClassifier._prior_logits``).
        """
        nm = self.get_narrative_moments_config()
        priors = nm.get('priors', {}) or {}
        et = event_type or nm.get('default_event_type', 'general')
        per_et = (priors.get('event_types', {}) or {}).get(et, {})
        rules = per_et.get('rules')
        if rules is None:
            rules = priors.get('rules', [])
        return {
            'enabled': bool(priors.get('enabled', True)),
            'weight': float(priors.get('weight', 0.04)),
            'caption_tag_scale': float(priors.get('caption_tag_scale', 0.25)),
            'rules': rules if isinstance(rules, list) else [],
        }

    def get_moment_thresholds(self, signal):
        """Return the per-backend ``other``-gate thresholds for a moment signal.

        ``signal`` is ``'caption'`` (matched against the stored caption text
        embedding) or ``'image'`` (the stored image embedding). Caption cosines
        run ~2.4x higher than image cosines, so each signal carries its own
        ``{backend: {min_confidence, min_margin}}`` set.
        """
        thresholds = self.get_narrative_moments_config().get('thresholds', {})
        return thresholds.get(signal, {})

    def get_moment_vlm_tiebreak(self):
        """Return the L3 VLM tie-break settings for narrative-moment labelling.

        ``{enabled, min_confidence, min_margin}``. Only frames whose smoothed
        posterior falls below ``min_confidence`` *or* whose L0+L1 top-1/top-2
        probability margin falls below ``min_margin`` are re-classified by the
        VLM (12gb/16gb/24gb profiles only). Disabled by default — a config-only stub
        until enabled.
        """
        vt = self.get_narrative_moments_config().get('vlm_tiebreak', {}) or {}
        return {
            'enabled': bool(vt.get('enabled', False)),
            'min_confidence': float(vt.get('min_confidence', 0.0)),
            'min_margin': float(vt.get('min_margin', 0.04)),
        }

    def get_caption_min_confidence(self):
        """Min narrative-moment posterior required to auto-caption a photo (F5).

        ``0`` (default) disables the gate — every uncaptioned photo is eligible.
        When > 0, ``--generate-captions`` and the on-demand caption endpoint skip
        photos that are unlabelled, labelled ``other``, or below this confidence.
        """
        return float(self.get_narrative_moments_config().get('caption_min_confidence', 0.0))

    def get_ocr_config(self):
        """Return the ocr config block (empty/disabled if absent)."""
        block = self.config.get('ocr', {})
        if not isinstance(block, dict):
            return {'enabled': False}
        return block

    def get_junk_sweep_config(self):
        """Return the junk_sweep config block (empty/disabled if absent)."""
        js = self.config.get('junk_sweep', {})
        if not isinstance(js, dict):
            return {'enabled': False}
        return js

    def get_junk_kinds(self):
        """Return ``{kind: [prompt synonyms]}`` for zero-shot junk detection."""
        kinds = self.get_junk_sweep_config().get('kinds', {})
        return kinds if isinstance(kinds, dict) else {}

    def get_junk_not_junk_prompts(self):
        """Return the contrast ``not_junk`` prompts that gate real photographs."""
        prompts = self.get_junk_sweep_config().get('not_junk_prompts', [])
        return prompts if isinstance(prompts, list) else []

    def get_junk_thresholds(self):
        """Return per-backend junk-gate thresholds ``{backend: {min_confidence, min_margin}}``.

        Backend is ``open_clip`` (CLIP, lower cosines) or ``transformers``
        (SigLIP, higher cosines), so each carries its own confidence/margin.
        """
        thresholds = self.get_junk_sweep_config().get('thresholds', {})
        return thresholds if isinstance(thresholds, dict) else {}

    def get_category_tags(self, category):
        """Get trigger tags for a category.

        Args:
            category: Category name (e.g., 'astro', 'concert', 'wildlife')

        Returns:
            List of tag names (keys from tags dict) for the category
        """
        for cat in self.config.get('categories', []):
            if cat.get('name') == category:
                tags = cat.get('tags', {})
                if isinstance(tags, dict):
                    return list(tags.keys())
        return []

    def get_category_config(self, category):
        """Get full config for a category.

        Args:
            category: Category name (e.g., 'street')

        Returns:
            Dict with category configuration (name, priority, filters, weights, modifiers, tags)
        """
        for cat in self.config.get('categories', []):
            if cat.get('name') == category:
                return cat
        return {}

    def _priority_sorted_categories(self):
        """Get list of category configurations sorted by priority.

        Returns:
            List of category config dicts sorted by priority (lower = higher priority).
            Each dict contains: 'name', 'priority', 'filters', 'weights', 'modifiers', 'tags'
        """
        categories = self.config.get('categories', [])
        return sorted(categories, key=lambda c: c.get('priority', 100))

    def get_categories(self, context=None):
        """Get category configurations, optionally reordered by a scoring context.

        Args:
            context: Scoring context name (see ``get_scoring_contexts``), or None
                for the plain global priority order.

        Returns:
            List of category config dicts. With no context, sorted by priority
            (lower = higher priority) — identical to prior behaviour. With a
            context, the delta-adjusted order from ``resolve_context_order``.
        """
        if context is None:
            return self._priority_sorted_categories()
        return [self.get_category_config(name) for name, _ in self.resolve_context_order(context)]

    def get_scoring_contexts(self):
        """Return the ``scoring_contexts`` config block.

        Returns:
            Dict mapping context name to ``{label_key, promote, excluded,
            suggest_from_moments}``. Empty dict when the block is absent.
        """
        contexts = self.config.get('scoring_contexts', {})
        return contexts if isinstance(contexts, dict) else {}

    def resolve_context_order(self, context=None):
        """Resolve the memoized, delta-adjusted category evaluation order for a context.

        Effective order = the context's ``promote`` names (in the order given)
        → the global priority order minus promoted and excluded names →
        ``default`` last (untouched by promote/excluded). An unknown or
        unconfigured context name falls back to the ``default`` preset and logs
        a warning. Result is memoized per context name for the lifetime of this
        instance.

        Args:
            context: Scoring context name, or None for the ``default`` preset.

        Returns:
            List of ``(category_name, CategoryFilter)`` tuples.
        """
        cache_key = context or DEFAULT_CONTEXT_NAME
        if cache_key in self._context_order_cache:
            return self._context_order_cache[cache_key]

        contexts = self.get_scoring_contexts()
        context_def = contexts.get(context)
        if context_def is None:
            if context:
                logger.warning("Unknown scoring context %r, falling back to default order", context)
            context_def = contexts.get(DEFAULT_CONTEXT_NAME, {})
        if not isinstance(context_def, dict):
            logger.warning(
                "Malformed scoring context %r (expected object, got %s), falling back to default order",
                context or DEFAULT_CONTEXT_NAME, type(context_def).__name__,
            )
            context_def = {}

        promote, promote_problems = _sanitize_context_names(context_def, 'promote')
        excluded_names, excluded_problems = _sanitize_context_names(context_def, 'excluded')
        excluded = set(excluded_names)
        for problem in promote_problems + excluded_problems:
            logger.warning("scoring_contexts.%s: %s", cache_key, problem)

        by_name = {}
        for category in self.config.get('categories', []):
            name = _usable_category_name(category)
            if name is None:
                logger.warning(
                    "categories: entry with priority %r has no usable 'name' (%r), skipping it",
                    category.get('priority'), category.get('name'),
                )
                continue
            by_name[name] = category

        ordered = []
        seen = set()
        for name in promote:
            category = by_name.get(name)
            if category is None or name == DEFAULT_CATEGORY_NAME or name in excluded or name in seen:
                continue
            ordered.append(category)
            seen.add(name)

        for category in self._priority_sorted_categories():
            name = _usable_category_name(category)
            if name is None or name == DEFAULT_CATEGORY_NAME or name in excluded or name in seen:
                continue
            ordered.append(category)
            seen.add(name)

        default_category = by_name.get(DEFAULT_CATEGORY_NAME)
        if default_category is not None:
            ordered.append(default_category)

        result = [(c.get('name'), CategoryFilter(c.get('filters', {}))) for c in ordered]
        self._context_order_cache[cache_key] = result
        return result

    def determine_category(self, photo_data: dict, context: str | None = None) -> str:
        """Determine which category a photo belongs to using config-driven filters.

        Evaluates categories in the context's effective order, returns first match.

        Args:
            photo_data: Dict with photo metrics. Expected keys:
                - tags: comma-separated string
                - face_count, face_ratio, is_silhouette, is_group_portrait, is_monochrome
                - mean_luminance, iso, shutter_speed, focal_length, f_stop
            context: Scoring context name, or None for the global priority order.

        Returns:
            Category name string (e.g., 'portrait', 'default')
        """
        for name, category_filter in self.resolve_context_order(context):
            if category_filter.matches(photo_data):
                return name

        return self.config.get('viewer', {}).get('default_category', 'default')

    # face_clustering keys that moved under thresholds_by_model.<model>; a similarity
    # threshold only means something in one model's embedding space.
    _MOVED_FACE_CLUSTERING_KEYS = ('merge_threshold', 'auto_merge_distance_percent')

    def validate_moved_face_clustering_keys(self):
        """Warnings for a config still setting the old flat clustering thresholds.

        They are ignored (there is no alias, by design), so an install that tuned
        them would silently change its clustering on upgrade; name the new home.
        """
        block = self.config.get('face_clustering')
        if not isinstance(block, dict):
            return []
        return [
            f"face_clustering.{key} is no longer read and is ignored; set it per "
            f"embedding model under face_clustering.thresholds_by_model.<model>.{key} "
            "(models: arcface_buffalo_l, sface)"
            for key in self._MOVED_FACE_CLUSTERING_KEYS if key in block
        ]

    # The clip blocks whose old tag-gate key was renamed to tag_threshold_percent.
    _CLIP_TAG_GATE_BLOCKS = ('clip', 'clip_legacy')

    def validate_obsolete_clip_tag_gate_keys(self):
        """Warnings for a config still carrying the old CLIP/SigLIP tag-gate key.

        ``models.<block>.similarity_threshold_percent`` is no longer read (no
        alias, by design): the gate is ``tag_threshold_percent`` in the active
        profile's block. The shipped defaults no longer carry the old key, so
        only an operator file can -- a pre-1.14.3 full config holds
        ``clip_legacy: 22``, which was never read and must stay inert.
        """
        models = self.config.get('models')
        if not isinstance(models, dict):
            return []
        return [
            f"models.{block}.similarity_threshold_percent is no longer read and is "
            f"ignored; the tag gate is models.{block}.tag_threshold_percent (default 8)"
            for block in self._CLIP_TAG_GATE_BLOCKS
            if isinstance(models.get(block), dict)
            and 'similarity_threshold_percent' in models[block]
        ]

    def _shipped_and_resolved_filters(self, name):
        """Filters of category ``name`` in the shipped defaults and in this config, None where absent."""
        def filters_in(categories):
            if not isinstance(categories, list):
                return None
            return next((c.get('filters') or {} for c in categories
                         if isinstance(c, dict) and c.get('name') == name), None)
        return filters_in(load_defaults().get('categories')), filters_in(self.config.get('categories'))

    def validate_astro_guard(self):
        """Notice when an operator's own ``categories`` array leaves ``astro`` without its guard.

        The shipped ``astro`` filter carries ``luminance_max`` (a daylight frame tagged
        ``aurora`` or ``stars`` is not an astro photo). ``config_resolve`` replaces a list
        wholesale, so an operator file with a ``categories`` array -- every file a viewer
        weight/priority/filter save or an optimizer apply wrote, and every pre-1.14.3 full
        config -- keeps the OLD ``astro`` filter and never receives the guard. That is not
        auto-migrated (no shim, and rewriting a hand-edited array is unsafe), so it is named.
        Returns ``[]`` when the resolved ``astro`` has the key, is absent, or the shipped
        one has no guard to lose. Deliberately NOT part of ``config_notices`` (logged at
        every load): keeping the guard off is the operator's choice, so only ``--doctor``
        prints it.
        """
        shipped, resolved = self._shipped_and_resolved_filters('astro')
        guard = (shipped or {}).get('luminance_max')
        if guard is None or resolved is None or 'luminance_max' in resolved:
            return []
        return [
            "categories.astro has no luminance_max: your scoring_config.json carries its own "
            f"categories array, so the shipped astro guard (luminance_max {guard:.2f}) does not "
            "apply; add it to astro.filters"
        ]

    def validate_macro_texture_tag(self):
        """Notice when an operator's own ``categories`` array still makes ``texture_macro`` photos macro.

        Taggers give that tag to food, product and wildlife photos, so the shipped ``macro``
        filter no longer accepts it. An own array keeps the old filter for the reason given in
        ``validate_astro_guard``, and this notice is doctor-only like that one.
        """
        tag = 'texture_macro'
        shipped, resolved = self._shipped_and_resolved_filters('macro')
        if shipped is None or tag in (shipped.get('required_tags') or []):
            return []
        if tag not in ((resolved or {}).get('required_tags') or []):
            return []
        return [
            f"categories.macro still accepts {tag}: your scoring_config.json carries its own "
            "categories array, so food, product and wildlife photos with that tag stay macro; "
            f"remove {tag} from macro.filters.required_tags"
        ]

    def config_notices(self):
        """Every operator-facing notice about ignored or moved config keys.

        Logged once per validating load and printed by ``--doctor``'s
        "Config notices" section; none of them changes behaviour.
        """
        return [
            *self.validate_moved_face_clustering_keys(),
            *self.validate_obsolete_clip_tag_gate_keys(),
        ]

    def validate_schema(self):
        """Validate config structure against config/scoring_config.schema.json.

        Returns a list of human-readable errors, each prefixed with the failing
        JSON path. Empty when valid — or when jsonschema is not installed, since
        the structural check is optional and soft-fails rather than blocking a
        load.
        """
        try:
            import jsonschema
        except ImportError:
            return []
        schema_path = os.path.join(os.path.dirname(__file__), 'scoring_config.schema.json')
        try:
            with open(schema_path, encoding="utf-8") as f:
                schema = json.load(f)
        except (OSError, ValueError) as ex:
            logger.warning("Could not load config schema: %s", ex)
            return []
        validator = jsonschema.Draft202012Validator(schema)
        errors = []
        for err in sorted(validator.iter_errors(self.config), key=lambda e: list(e.path)):
            path = "/".join(str(p) for p in err.path) or "(root)"
            errors.append(f"{path}: {err.message}")
        return errors

    def validate_categories(self, verbose=True):
        """Validate all category configurations.

        Checks:
        - Structural schema (config/scoring_config.schema.json)
        - Weights sum to 100%
        - Priority is set and unique
        - Filters use valid keys
        - scoring_contexts reference real category names and narrative moments,
          and don't list the same category in both promote and excluded

        Args:
            verbose: If True, print validation issues

        Returns:
            Tuple of (is_valid: bool, issues: list of error strings)
        """
        issues = [f"schema: {e}" for e in self.validate_schema()]
        priorities_seen = {}

        for cat in self.get_categories():
            name = cat.get('name', 'unnamed')
            weights = cat.get('weights', {})

            # Check weights sum to ~100%
            percent_weights = {k: v for k, v in weights.items() if k.endswith('_percent')}
            if percent_weights:
                total = sum(percent_weights.values())
                if abs(total - 100) > 1:  # Allow 1% tolerance
                    issues.append(f"{name}: weights sum to {total}%, expected 100%")

            # Check priority
            priority = cat.get('priority')
            if priority is None:
                issues.append(f"{name}: missing priority field")
            elif priority in priorities_seen:
                issues.append(f"Duplicate priority {priority}: {name} and {priorities_seen[priority]}")
            else:
                priorities_seen[priority] = name

            # Check filter validity
            filters = cat.get('filters', {})
            all_valid_filters = VALID_NUMERIC_FILTERS + VALID_BOOLEAN_FILTERS + VALID_TAG_FILTERS
            for key in filters:
                if key not in all_valid_filters:
                    issues.append(f"{name}: unknown filter '{key}'")

            # Check tag_match_mode
            if filters.get('tag_match_mode') not in (None, 'any', 'all'):
                issues.append(f"{name}: invalid tag_match_mode '{filters.get('tag_match_mode')}'")

        category_names = {cat.get('name') for cat in self.get_categories()}
        moment_names = set(self.get_narrative_moment_vocabulary())
        event_type = self.get_active_event_type()

        for context_name, context_def in self.get_scoring_contexts().items():
            if not isinstance(context_def, dict):
                continue
            promote, promote_problems = _sanitize_context_names(context_def, 'promote')
            excluded, excluded_problems = _sanitize_context_names(context_def, 'excluded')
            moments, moment_problems = _sanitize_context_names(context_def, 'suggest_from_moments')
            for problem in promote_problems + excluded_problems + moment_problems:
                issues.append(f"scoring_contexts.{context_name}: {problem}")

            for name in promote:
                if name not in category_names:
                    issues.append(
                        f"scoring_contexts.{context_name}: promote references unknown category '{name}'"
                    )
            for name in excluded:
                if name not in category_names:
                    issues.append(
                        f"scoring_contexts.{context_name}: excluded references unknown category '{name}'"
                    )

            for name in sorted(set(promote) & set(excluded)):
                issues.append(
                    f"scoring_contexts.{context_name}: '{name}' is listed in both promote and excluded "
                    f"(excluded wins — the promote entry is dropped)"
                )

            for moment in moments:
                if moment not in moment_names:
                    issues.append(
                        f"scoring_contexts.{context_name}: suggest_from_moments references unknown moment "
                        f"'{moment}' (not in narrative_moments.event_types.{event_type})"
                    )

        if verbose:
            for issue in issues:
                logger.warning("Validation issue: %s", issue)
            if not issues:
                logger.info("Category validation passed: %d categories valid", len(self.get_categories()))

        return len(issues) == 0, issues

    def get_all_category_names(self):
        """Get list of all category names in priority order.

        Returns:
            List of category name strings
        """
        return [cat['name'] for cat in self.get_categories()]
