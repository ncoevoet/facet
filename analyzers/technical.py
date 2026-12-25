"""
Technical image analysis for Facet.

Sharpness, color harmony, exposure, noise, contrast, dynamic range.
"""

import math

import cv2
import numpy as np

from analyzers.image_cache import gray_histogram, hue_sat_histogram, laplacian_variance
from utils.histogram import (
    CLIP_MEASURED_CHANNELS, HIGHLIGHT_CLIP_BIN, SHADOW_CLIP_BIN, pack_histogram, unpack_histogram,
)

# Immerkaer's 3x3 noise kernel is the outer product of this row with itself, so two 1-D passes
# give it. On a uint8 image they stay integers (+-510, then +-2040), which the 16-bit signed
# output of ``cv2.sepFilter2D`` holds, so every step is exact.
_NOISE_KERNEL_1D = np.array([1, -2, 1], dtype=np.float32)

# A stored histogram holds shares, not pixels; they are read as an image of this many.
_STORED_HISTOGRAM_PIXELS = 1 << 40


def _gray_hist(gray, cache):
    """The exact grey histogram: the cached one when the caller holds an ImageCache."""
    return cache.gray_histogram if cache is not None else gray_histogram(gray)


def histogram_percentile(hist, q):
    """``np.percentile(gray, q)`` (method ``linear``) from a 256-bin histogram, bit for bit.

    Mirrors numpy's virtual-index / gamma / lerp arithmetic, including the switch to
    ``b - diff * (1 - gamma)`` at ``gamma >= 0.5``; the k-th smallest pixel is the first bin
    whose cumulative count exceeds k.
    """
    n = int(hist.sum())
    cum = np.cumsum(hist)
    quantile = np.true_divide(q, 100)
    virtual = (n - 1) * quantile
    previous = int(np.floor(virtual))
    gamma = virtual - previous
    following = min(previous + 1, n - 1)
    low = float(np.searchsorted(cum, previous, side='right'))
    high = float(np.searchsorted(cum, following, side='right'))
    diff = high - low
    value = low + diff * gamma
    if gamma >= 0.5:
        value = high - diff * (1 - gamma)
    return np.float64(value)


def histogram_std(hist):
    """Population standard deviation of the pixel values (``np.std``) from a 256-bin histogram.

    Two-pass (mean first), so a flat image gives exactly 0.0; agrees with ``np.std`` of the
    float64 pixels to ~3e-15 relative.
    """
    n = float(hist.sum())
    bins = np.arange(256, dtype=np.float64)
    mean = float((hist * bins).sum()) / n
    return np.float64(math.sqrt(float((hist * (bins - mean) ** 2).sum()) / n))


def _linear_light(grey):
    """The light of an sRGB grey value (0-255), 1.0 for white (IEC 61966-2-1)."""
    code = grey / 255.0
    return code / 12.92 if code <= 0.04045 else ((code + 0.055) / 1.055) ** 2.4


def _dynamic_range_stops(hist):
    """Stops of light between the 2nd and the 98th percentile of a 256-bin grey histogram.

    A grey value is gamma-coded, so its ratio is not one of light: 128 against 255 is 2.2 stops,
    not 1. Black (0) has no light to divide by and counts as 1, the darkest value above it, which
    makes 11.69 stops the most an 8-bit picture can show.
    """
    # Percentiles instead of the extremes, to avoid outliers.
    dark = max(histogram_percentile(hist, 2), 1)
    bright = max(histogram_percentile(hist, 98), dark)
    return round(np.log2(_linear_light(bright) / _linear_light(dark)), 2)


def stored_dynamic_range(histogram_data):
    """``photos.dynamic_range_stops`` from ``photos.histogram_data``; None without a readable one."""
    decoded = unpack_histogram(histogram_data)
    total = decoded['luma'].sum() if decoded else 0
    if not 0 < total < math.inf:
        return None
    hist = np.rint(decoded['luma'] * (_STORED_HISTOGRAM_PIXELS / total)).astype(np.int64)
    return float(_dynamic_range_stops(hist))


def _mean_saturation(hsv, hist):
    """``np.mean(hsv[:, :, 1])``, bit for bit, read off the hue/saturation histogram.

    The pixel sum is an integer far below 2**53, so float64 holds it exactly in any order of
    addition. ``cv2.calcHist`` counts in float32, exact below 2**24 only: with a fuller bin the
    plane is averaged instead. Saturation 0 is left out of that check because it adds nothing to
    the sum, and it is the one bin a large B&W photo does fill.
    """
    if hist[:, 1:].max() >= 1 << 24:
        return np.mean(hsv[:, :, 1])
    total = hist.sum(axis=0, dtype=np.float64) @ np.arange(256)
    return total / (hsv.shape[0] * hsv.shape[1])


def _channel_clip_percents(red, green, blue):
    """``(shadow_pct, highlight_pct)``: the worst channel's share of clipped pixels.

    Measured here from the real per-channel counts rather than re-derived from
    the packed BLOB, so the scan's own numbers carry no packing error at all.
    ``utils.histogram.max_clip_percents`` reproduces these from a stored blob
    for the rows that were written before the columns existed.
    """
    channels = dict(zip(CLIP_MEASURED_CHANNELS, (red, green, blue)))
    total = float(np.asarray(red, dtype=np.float64).sum())
    if total <= 0:
        return 0.0, 0.0
    return tuple(
        round(max(float(c[index]) for c in channels.values()) / total * 100.0, 4)
        for index in (SHADOW_CLIP_BIN, HIGHLIGHT_CLIP_BIN)
    )


class TechnicalAnalyzer:
    """Computes objective image metrics using OpenCV (Open Computer Vision Library)."""

    @staticmethod
    def get_iso_adjusted_sharpness(raw_variance, iso):
        """
        Adjust sharpness expectation based on ISO.
        High ISO creates noise, lowering Laplacian variance. This compensates.
        """
        if iso is None or iso <= 100:
            return raw_variance
        # Boost sharpness expectation at high ISO
        iso_factor = 1.0 + 0.15 * np.log2(iso / 100)
        return raw_variance * iso_factor

    @staticmethod
    def get_sharpness_score(image_cv):
        """Calculates technical sharpness using Laplacian variance (edge intensity)."""
        if image_cv is None:
            return 0
        gray = cv2.cvtColor(image_cv, cv2.COLOR_BGR2GRAY)
        variance = laplacian_variance(gray)
        # Normalize to a 0-10 scale
        return min(10.0, variance / 50.0)

    @staticmethod
    def get_sharpness_data(image_cv, cache=None):
        """Returns both raw variance and normalized sharpness score.

        Args:
            image_cv: OpenCV BGR image array
            cache: Optional ImageCache with pre-computed gray and laplacian_variance
        """
        if image_cv is None:
            return {'raw_variance': 0, 'normalized': 0}

        if cache is not None:
            variance = cache.laplacian_variance
        else:
            gray = cv2.cvtColor(image_cv, cv2.COLOR_BGR2GRAY)
            variance = laplacian_variance(gray)

        return {
            'raw_variance': variance,
            'normalized': float(min(10.0, variance / 50.0))
        }

    @staticmethod
    def get_color_harmony(image_cv):
        """Estimates color harmony using color histograms."""
        hsv = cv2.cvtColor(image_cv, cv2.COLOR_BGR2HSV)
        hist = cv2.calcHist([hsv], [0, 1], None, [180, 256], [0, 180, 0, 256])

        # Normalize histogram to probabilities (must sum to 1 for entropy)
        hist_sum = hist.sum()
        if hist_sum > 0:
            hist_prob = hist / hist_sum
            nonzero_mask = hist_prob > 0
            color_entropy = -np.sum(hist_prob[nonzero_mask] * np.log2(hist_prob[nonzero_mask]))
        else:
            color_entropy = 0

        # Scale to 0-10 (max entropy for 180x256 bins is log2(46080) ≈ 15.5 bits)
        return float(min(10.0, color_entropy * 10.0 / 15.5))

    @staticmethod
    def get_color_harmony_data(image_cv, cache=None):
        """Returns both raw entropy and normalized color harmony score.

        Args:
            image_cv: OpenCV BGR image array
            cache: Optional ImageCache with pre-computed hsv
        """
        if image_cv is None:
            return {'raw_entropy': 0, 'normalized': 0}

        if cache is not None:
            hist = cache.hue_sat_histogram
        else:
            hist = hue_sat_histogram(cv2.cvtColor(image_cv, cv2.COLOR_BGR2HSV))

        # Normalize histogram to probabilities (must sum to 1 for entropy)
        hist_sum = hist.sum()
        if hist_sum > 0:
            hist_prob = hist / hist_sum
            # Only compute log for non-zero values to avoid log(0)
            nonzero_mask = hist_prob > 0
            color_entropy = -np.sum(hist_prob[nonzero_mask] * np.log2(hist_prob[nonzero_mask]))
        else:
            color_entropy = 0

        # Max entropy for 180x256 bins is log2(46080) ≈ 15.5 bits
        # Scale to 0-10: higher entropy = more color variety = higher score
        normalized = float(min(10.0, color_entropy * 10.0 / 15.5))

        return {
            'raw_entropy': color_entropy,
            'normalized': normalized
        }

    @staticmethod
    def get_exposure_score(image_cv):
        """Detects over/underexposure by checking for 'clipped' (almost black or white) pixels."""
        gray = cv2.cvtColor(image_cv, cv2.COLOR_BGR2GRAY)
        total_pixels = gray.size
        black_clipped = np.sum(gray <= 5) / total_pixels
        white_clipped = np.sum(gray >= 250) / total_pixels
        penalty = (black_clipped + white_clipped) * 10
        return max(0, 10 - penalty)

    @staticmethod
    def get_histogram_data(image_cv, shadow_threshold=0.15, highlight_threshold=0.10, cache=None):
        """Compute comprehensive histogram-based exposure metrics with clipping detection.

        Args:
            image_cv: OpenCV BGR image array
            shadow_threshold: Threshold for shadow clipping detection
            highlight_threshold: Threshold for highlight clipping detection
            cache: Optional ImageCache with pre-computed gray
        """
        if image_cv is None:
            return {
                'histogram_bytes': None,
                'spread': 0,
                'mean_luminance': 0.5,
                'bimodality': 0,
                'exposure_score': 5.0,
                'shadow_clipped': 0,
                'highlight_clipped': 0,
                'channel_clip_shadow_pct': None,
                'channel_clip_highlight_pct': None,
            }

        if cache is not None:
            gray = cache.gray
        else:
            gray = cv2.cvtColor(image_cv, cv2.COLOR_BGR2GRAY)

        # The exact int64 histogram the other gray analyzers reuse, cast back to the
        # float32 the calcHist read produced: identical counts for every bin a real
        # photo can fill (a solid 45 MP frame overflowed float32's 24-bit mantissa),
        # and float32 keeps the stored bimodality bit-identical to earlier scans.
        hist = _gray_hist(gray, cache).astype(np.float32)
        total = hist.sum()
        hist_normalized = hist / total if total > 0 else hist

        # image_cv is BGR; the stored channel order is R, G, B.
        blue, green, red = (
            cv2.calcHist([image_cv], [c], None, [256], [0, 256]).flatten()
            for c in (0, 1, 2)
        )
        histogram_bytes = pack_histogram(hist, red, green, blue)
        channel_clip_shadow, channel_clip_highlight = _channel_clip_percents(red, green, blue)

        # Calculate histogram spread (standard deviation of distribution)
        bins = np.arange(256)
        mean_val = np.sum(bins * hist_normalized)
        spread = np.sqrt(np.sum(((bins - mean_val) ** 2) * hist_normalized))

        # Mean luminance (0-1 scale)
        mean_luminance = mean_val / 255.0

        # Shadow/Highlight Clipping Detection
        # Shadow clipping: significant mass in bins 0-29
        shadow_mass = np.sum(hist_normalized[:30])
        shadow_clipped = 1 if shadow_mass > shadow_threshold else 0

        # Highlight clipping: significant mass in bins 225-255
        highlight_mass = np.sum(hist_normalized[225:])
        highlight_clipped = 1 if highlight_mass > highlight_threshold else 0

        # Bimodality detection (harsh contrast indicator)
        # High bimodality = histogram has two peaks (high contrast)
        try:
            from scipy.stats import kurtosis
            bimodality = -kurtosis(hist_normalized * 256, fisher=True)
        except (ImportError, ValueError):
            bimodality = 0

        # Calculate exposure score from histogram metrics
        # Start from 6.0 (neutral) instead of 8.0 to allow better distribution
        # Penalize extreme mean luminance more aggressively
        luminance_penalty = abs(mean_luminance - 0.5) * 8  # Max 4 penalty
        spread_bonus = min(4.0, spread / 20.0)  # Reward dynamic range
        bimodality_penalty = max(0, bimodality - 1.0) * 0.6  # Penalize harsh contrast

        clipping_penalty = shadow_mass * 4.0 + highlight_mass * 5.0
        unpenalized = 7.0 - luminance_penalty + spread_bonus - bimodality_penalty

        exposure_score = max(0, min(10.0, unpenalized - clipping_penalty))

        return {
            'histogram_bytes': histogram_bytes,
            'spread': round(spread, 4),
            'mean_luminance': round(mean_luminance, 4),
            'bimodality': round(bimodality, 4),
            'exposure_score': round(exposure_score, 2),
            # Without the clipping penalty. Only the faces tell a silhouette, and they are
            # not known here: build_scoring_metrics picks one of the two.
            'silhouette_exposure_score': round(max(0, min(10.0, unpenalized)), 2),
            'shadow_clipped': shadow_clipped,
            'highlight_clipped': highlight_clipped,
            'channel_clip_shadow_pct': channel_clip_shadow,
            'channel_clip_highlight_pct': channel_clip_highlight,
        }


    @staticmethod
    def detect_monochrome(image_cv, threshold=0.1, cache=None):
        """
        Detect if an image is black & white based on saturation.
        Returns dict with is_monochrome flag and mean_saturation value.

        Args:
            image_cv: OpenCV BGR image array
            threshold: Saturation threshold for monochrome detection
            cache: Optional ImageCache with pre-computed hsv
        """
        if image_cv is None:
            return {'is_monochrome': 0, 'mean_saturation': 0}

        if cache is not None:
            hsv, hist = cache.hsv, cache.hue_sat_histogram
        else:
            hsv = cv2.cvtColor(image_cv, cv2.COLOR_BGR2HSV)
            hist = hue_sat_histogram(hsv)

        mean_sat = _mean_saturation(hsv, hist) / 255.0

        return {
            'is_monochrome': 1 if mean_sat < threshold else 0,
            'mean_saturation': round(mean_sat, 4)
        }

    @staticmethod
    def get_dynamic_range(image_cv, cache=None):
        """
        Dynamic range of the picture in stops of light, 0 to 11.69 (see ``_dynamic_range_stops``).

        Args:
            image_cv: OpenCV BGR image array
            cache: Optional ImageCache with pre-computed gray
        """
        if image_cv is None:
            return {'dynamic_range_stops': 0}

        if cache is not None:
            gray = cache.gray
        else:
            gray = cv2.cvtColor(image_cv, cv2.COLOR_BGR2GRAY)

        # The cache holds the exact histogram the exposure analyzer already walked.
        return {'dynamic_range_stops': _dynamic_range_stops(_gray_hist(gray, cache))}

    @staticmethod
    def get_noise_estimate(image_cv, cache=None):
        """
        Estimate image noise using Immerkaer's method.
        Lower values = cleaner image, higher = noisier.
        Typical values: 0-5 clean, 5-15 moderate, 15+ noisy.

        Args:
            image_cv: OpenCV BGR image array
            cache: Optional ImageCache with pre-computed gray
        """
        if image_cv is None:
            return {'noise_sigma': 0}

        if cache is not None:
            gray = cache.gray
        else:
            gray = cv2.cvtColor(image_cv, cv2.COLOR_BGR2GRAY)

        h, w = gray.shape

        # Immerkaer noise estimation: a Laplacian-based method that's robust to image content.
        # The response is an exact integer, so a 16-bit filter and an integer L1 norm give the
        # same sum as the float64 pipeline did.
        response = cv2.sepFilter2D(gray, cv2.CV_16S, _NOISE_KERNEL_1D, _NOISE_KERNEL_1D)
        total = cv2.norm(response, cv2.NORM_L1)
        # Keep the tail in numpy float64: a 2-pixel-wide image divides by zero to ``inf``
        # (with a numpy warning) rather than raising ZeroDivisionError on Python floats.
        sigma = np.float64(total)
        sigma = sigma * np.sqrt(0.5 * np.pi) / (6 * (w - 2) * (h - 2))

        return {'noise_sigma': round(sigma, 2)}

    @staticmethod
    def get_contrast_score(image_cv, cache=None):
        """
        Calculate contrast using percentile-based range and RMS contrast.
        Returns normalized contrast score (0-10 scale).

        Args:
            image_cv: OpenCV BGR image array
            cache: Optional ImageCache with pre-computed gray
        """
        if image_cv is None:
            return {'contrast_score': 0, 'percentile_contrast': 0, 'rms_contrast': 0}

        if cache is not None:
            gray = cache.gray
        else:
            gray = cv2.cvtColor(image_cv, cv2.COLOR_BGR2GRAY)

        hist = _gray_hist(gray, cache)

        # Percentile-based contrast (more robust than min/max which is skewed by outliers)
        p5 = histogram_percentile(hist, 5)
        p95 = histogram_percentile(hist, 95)
        percentile_contrast = (p95 - p5) / 255.0  # Normalized 0-1

        # RMS contrast: standard deviation of pixel intensities
        rms = histogram_std(hist) / 255.0

        # Combined contrast score (0-10 scale)
        # - percentile_contrast: typical range 0.4-0.85, contributes up to ~4.25 points
        # - rms: typical range 0.15-0.30, contributes up to ~6 points
        # Result: low contrast ~5-6, medium ~7-8, high contrast ~9-10
        contrast_score = min(10.0, (percentile_contrast * 5.0) + (rms * 20.0))

        return {
            'contrast_score': round(contrast_score, 2),
            'percentile_contrast': round(percentile_contrast, 4),
            'rms_contrast': round(rms, 4)
        }


