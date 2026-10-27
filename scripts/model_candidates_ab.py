#!/usr/bin/env python
"""Model-candidate A/B harness for the CPU / 8 GB / 12 GB / 16 GB tiers (wave 1).

Spec: ``.claude/specs/model-candidates-ab.md``. Runs the PRODUCTION code path of each
tier's current models (baseline) and of the wave-1 candidates over the top-level
``*.jpg`` files of a photo folder, then writes ``results.json``, ``report.md`` and one
side-by-side ``review_<tier>.html`` per tier into the run directory (``--out``).

Nothing ships from here: no profile, threshold, registry, doc or schema is changed, and
the library DB is never opened (``refuse_prod_db``). A verdict is ``ADVANCE`` / ``HOLD`` /
``REJECT`` and means "no large regression found + fits + cost OK" -- n = 49 cannot detect
small differences, and agreement is sameness, not quality. The HTML review is the judge.

Each (tier, unit) runs in a fresh worker subprocess so a crash, an OOM or unload residue
costs one candidate, never the run. Every scored photo is appended to
``results.partial.jsonl`` at once; ``--resume`` of the SAME ``--out`` scores only what is
missing (failed rows are retried unless ``--no-retry-failed``).

Examples::

    # List the tier x slot x candidate matrix (no model, no writes)
    python scripts/model_candidates_ab.py --dry-run

    # Non-downloading environment checks
    python scripts/model_candidates_ab.py --preflight --no-network --out D:\\facet-scratch\\model_ab\\w1

    # Full run, resumable
    python scripts/model_candidates_ab.py --out D:\\facet-scratch\\model_ab\\w1 --resume
"""

from __future__ import annotations

import argparse
import dataclasses
import hashlib
import html
import json
import logging
import ntpath
import os
import re
import statistics
import subprocess
import sys
import threading
import time
import types

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from optimization.eval_common import (  # noqa: E402
    append_partial,
    bootstrap_ci,
    correlate,
    done_keys,
    ensure_fresh_partial_file,
    filter_todo,
    load_partial_records,
    partial_path,
)

logging.basicConfig(format="%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S", level=logging.INFO)
log = logging.getLogger("model-candidates-ab")

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_PHOTOS = r"D:\photo-llm\photos"
DEFAULT_CONFIG = os.path.join(REPO_ROOT, "config", "scoring_config.default.json")
CONDA_ROOT = r"D:\photo-llm\conda"
PROD_DB_NAME = "photo_scores_pro.db"

GIB = 1024 ** 3
SEED = 42
N_BOOT = 2000
MAX_FAILED = 2                    # winner rule 1: >= 47 usable of 49
CUDA_PASS_MARGIN_GB = 1.3         # == ModelManager._CUDA_PASS_MARGIN_GB (a test pins it)
ATTEMPT_MARGIN_GB = 0.5           # matrix rule: run when estimate <= capacity + margin
CPU_RAM_BUDGET_GIB = 8.0
CONTEXT_ALLOWANCE_GIB = 0.6       # NVML peak bound beyond the cap; calibrate on the first smoke
WARMUP_IMAGES = 2
FULL_CARD_GIB = 16.0               # the physical card: a tier at this size is uncapped
MAX_MINUTES_PER_CANDIDATE = 45
TRANSFORMERS_RANGE = ((5, 3), (5, 16))   # [5.3, 5.16)

JACCARD_MIN = 0.30
EMPTY_TAGS_MAX = 2
TAG_COUNT_TOLERANCE = 0.5
BBOX_AGREE_MIN = 0.90
MASK_IOU_MIN = 0.85
BBOX_IOU_MATCH = 0.5
COST_LIMITS = {"quality": 3.0, "tagging": 2.0, "saliency": 4.0}
COMMON_GRID = 1024

CAPTION_PROMPT = "Describe this photograph in one sentence."   # harness-defined, NOT a production path
CAPTION_MAX_TOKENS = 60

STATES_RETRIED = ("failed", "oom", "timeout")
OOM_PATTERNS = ("oom on batch of", "oom on single image", "saliency batch reduced to",
                "out of memory", "out-of-memory", "tried to allocate", "cuda error")

# The 12 GB tier exists only here (spec "Tier definitions"); nothing is written to config.
CANDIDATE_PROFILE_12GB = {
    "aesthetic_model": "topiq",
    "clip_config": "clip",
    "composition_model": "samp-net",
    "tagging_model": "qwen3.5-2b",
    "supplementary_pyiqa": ["topiq_iaa", "topiq_nr_face", "liqe"],
    "saliency_enabled": True,
    "description": "candidate only",
}


# --------------------------------------------------------------------------
# Pure core: tiers, units, licences, matrix. No torch / transformers import.
# --------------------------------------------------------------------------

@dataclasses.dataclass(frozen=True)
class Tier:
    name: str
    profile: str            # key into models.profiles
    cap_gib: float | None   # None = uncapped CPU run; 16.0 = the (uncapped) 16 GiB card
    device: str             # 'cpu' | 'cuda'

    @property
    def capped(self):
        """Whether ``apply_cap()`` runs in the worker: a CUDA tier below the full card."""
        return self.device == "cuda" and self.cap_gib is not None and self.cap_gib < FULL_CARD_GIB


TIERS = {
    "cpu": Tier("cpu", "legacy", None, "cpu"),
    "8gb": Tier("8gb", "8gb", 7.5, "cuda"),
    "12gb": Tier("12gb", "12gb", 11.7, "cuda"),
    "16gb": Tier("16gb", "16gb", 16.0, "cuda"),
}
TIER_ORDER = ("16gb", "12gb", "8gb", "cpu")      # Step 7 run order
SLOT_ORDER = ("quality", "saliency", "tagging")


@dataclasses.dataclass(frozen=True)
class Unit:
    """One loader / worker: the smallest thing that is loaded, timed and measured."""
    id: str
    slot: str               # quality | tagging | saliency | embedding
    label: str
    licence_id: str


UNITS = {u.id: u for u in (
    Unit("clip_mlp", "quality", "CLIP-MLP aesthetic (ViT-L-14)", "clip_mlp_head"),
    Unit("topiq", "quality", "TOPIQ", "topiq"),
    Unit("topiq_iaa", "quality", "TOPIQ IAA", "topiq_iaa"),
    Unit("liqe", "quality", "LIQE", "liqe"),
    Unit("qrealign_mini", "quality", "Q-ReAlign Mini", "qrealign_native"),
    Unit("qrealign_lite", "quality", "Q-ReAlign Lite", "qrealign_native"),
    Unit("deqa", "quality", "DeQA-Score", "deqa"),
    Unit("clip_sim", "tagging", "CLIP similarity", "clip"),
    Unit("qwen3_5_2b", "tagging", "Qwen3.5-2B", "qwen3_5_2b"),
    Unit("qwen3_5_0_8b", "tagging", "Qwen3.5-0.8B", "qwen3_5_0_8b"),
    Unit("qwen3_5_4b", "tagging", "Qwen3.5-4B", "qwen3_5_4b"),
    Unit("birefnet_dynamic", "saliency", "BiRefNet_dynamic 1024", "birefnet"),
    Unit("birefnet_hr", "saliency", "BiRefNet_HR 2048", "birefnet_hr"),
    Unit("clip_vit_l14", "embedding", "CLIP ViT-L-14 (768-d)", "clip"),
    Unit("siglip2", "embedding", "SigLIP 2 NaFlex (1152-d)", "siglip2"),
)}

# Harness-local licence entries for components the registry does not know (assumed from
# the model card; Step 1 reads the card and a different text flips `commercial`).
# Keys must stay disjoint from licensing.COMPONENTS (a test pins it).
LOCAL_LICENCES = {
    "qwen3_5_0_8b": {"commercial": "yes", "code": "Apache-2.0", "weights": "Apache-2.0"},
    "birefnet_hr": {"commercial": "yes", "code": "MIT", "weights": "MIT"},
}

# Hub repos a worker downloads on first use: preflight must have printed their licence.
DOWNLOAD_REPOS = {"qwen3_5_0_8b": "Qwen/Qwen3.5-0.8B", "birefnet_hr": "ZhengPeng7/BiRefNet_HR"}


def licence_for(component_id):
    """``{'commercial', 'code', 'weights', 'source'}``: registry first, local table second.

    An unknown id raises ``KeyError``: a silent ``unclear`` would hide a missing entry.
    """
    import licensing
    comp = licensing.COMPONENTS.get(component_id)
    if comp is not None:
        return {"commercial": comp.commercial, "code": comp.code_licence,
                "weights": comp.weights_licence, "source": "registry"}
    if component_id in LOCAL_LICENCES:
        return {**LOCAL_LICENCES[component_id], "source": "local*"}
    raise KeyError(f"no licence entry for {component_id!r} (registry or LOCAL_LICENCES)")


def unit_licence(unit_id):
    return licence_for(UNITS[unit_id].licence_id)


@dataclasses.dataclass(frozen=True)
class Candidate:
    unit: str
    tiers: tuple
    vram_gb: float          # planner estimate on a CUDA tier
    ram_gb: float           # estimate on the CPU tier
    role: str = "candidate"  # 'reference' rows can never win
    variant: str | None = None   # planner variant: '4b' | 'lite'


# Estimates are planner figures (MODEL_VRAM_REQUIREMENTS / QREALIGN_LITE_*), a test pins
# the Lite and Mini ones; 0.8B, HR and the CPU 0.8B figure are spec estimates.
CANDIDATES = (
    Candidate("qrealign_mini", ("cpu",), 3.0, 5.0),
    Candidate("qrealign_lite", ("cpu", "8gb", "12gb", "16gb"), 10.0, 18.0, variant="lite"),
    Candidate("deqa", ("12gb", "16gb"), 16.0, 32.0, role="reference"),
    Candidate("qwen3_5_0_8b", ("cpu", "8gb"), 2.0, 3.5),
    Candidate("qwen3_5_2b", ("8gb",), 7.0, 5.0, role="reference"),
    Candidate("qwen3_5_4b", ("12gb", "16gb"), 10.0, 8.0, variant="4b"),
    Candidate("birefnet_hr", ("cpu", "8gb", "12gb", "16gb"), 10.5, 11.6),
)

BASELINES = {
    "cpu": {"quality": ("clip_mlp", "topiq_iaa", "liqe"), "tagging": ("clip_sim",),
            "saliency": ("birefnet_dynamic",)},
    "8gb": {"quality": ("clip_mlp", "topiq_iaa", "liqe", "qrealign_mini"), "tagging": ("clip_sim",),
            "saliency": ("birefnet_dynamic",)},
    "12gb": {"quality": ("topiq", "topiq_iaa", "liqe", "qrealign_mini"), "tagging": ("qwen3_5_2b",),
             "saliency": ("birefnet_dynamic",)},
    "16gb": {"quality": ("topiq", "topiq_iaa", "liqe", "qrealign_mini"), "tagging": ("qwen3_5_2b",),
             "saliency": ("birefnet_dynamic",)},
}
# Slot D reference (wave 1 only): the two embedding towers on the same photos, on the 16 GB tier.
EMBEDDING_REFERENCE = {"16gb": ("clip_vit_l14", "siglip2")}
EMBEDDING_PROFILE = {"clip_vit_l14": "legacy", "siglip2": "16gb"}

# Quality signals a unit fills (labels only: the harness calls the scorers, not columns).
UNIT_SIGNALS = {
    "clip_mlp": ("aesthetic",),
    "topiq": ("aesthetic", "quality_score"),
    "topiq_iaa": ("aesthetic_iaa",),
    "liqe": ("liqe_score",),
    "qrealign_mini": ("qrealign_aesthetic", "qrealign_quality"),
    "qrealign_lite": ("qrealign_aesthetic", "qrealign_quality"),
}
QREALIGN_TASKS = ("aesthetic", "quality")
TASK_ANCHORS = {"aesthetic": ("aesthetic", "aesthetic_iaa"), "quality": ("liqe_score", "quality_score")}


def tier_capacity(tier):
    """Per-pass capacity in GiB: cap - 1.3 on CUDA, the 8 GiB RSS budget on CPU."""
    if tier.device == "cpu":
        return CPU_RAM_BUDGET_GIB
    return tier.cap_gib - CUDA_PASS_MARGIN_GB


@dataclasses.dataclass(frozen=True)
class MatrixRow:
    tier: str
    slot: str
    unit: str
    role: str               # baseline | candidate | reference
    outcome: str            # run | skip:over-capacity
    estimate_gb: float | None
    capacity_gib: float


def build_matrix(tiers, candidates):
    """Tier x slot x candidate rows. ONE rule: ``estimate <= capacity + ATTEMPT_MARGIN_GB`` runs."""
    rows = []
    for tier in tiers:
        capacity = tier_capacity(tier)
        for cand in candidates:
            if tier.name not in cand.tiers:
                continue
            estimate = cand.ram_gb if tier.device == "cpu" else cand.vram_gb
            outcome = "run" if estimate <= capacity + ATTEMPT_MARGIN_GB else "skip:over-capacity"
            rows.append(MatrixRow(tier.name, UNITS[cand.unit].slot, cand.unit, cand.role,
                                  outcome, estimate, capacity))
    return rows


def baseline_rows(tier):
    cap = tier_capacity(tier)
    return [MatrixRow(tier.name, slot, unit, "baseline", "run", None, cap)
            for slot in SLOT_ORDER for unit in BASELINES[tier.name][slot]]


def composite_key(tier, slot, unit):
    return f"{tier}|{slot}|{unit}"


# --------------------------------------------------------------------------
# Pure core: safety / preflight checks
# --------------------------------------------------------------------------

def _drive(path):
    return ntpath.splitdrive(os.path.abspath(str(path)))[0].upper()


def check_paths_on_d(env, out=None):
    """Names of the variables that do not resolve to ``D:`` (an unset one defaults to ``C:``)."""
    bad = []
    for name in ("HF_HOME", "TORCH_HOME", "TMP", "TEMP"):
        value = env.get(name)
        if not value:
            bad.append(f"{name} (unset: defaults to C:)")
        elif _drive(value) != "D:":
            bad.append(f"{name}={value}")
    if out is not None and _drive(out) != "D:":
        bad.append(f"--out={out}")
    return bad


def check_transformers_version(version):
    """True when ``version`` is in ``[5.3, 5.16)`` (the repository pin)."""
    major_minor = tuple(int(p) for p in re.findall(r"\d+", version)[:2])
    return TRANSFORMERS_RANGE[0] <= major_minor < TRANSFORMERS_RANGE[1]


def is_conda_python(executable, root=CONDA_ROOT):
    return os.path.normcase(os.path.abspath(executable)).startswith(os.path.normcase(os.path.abspath(root)))


def refuse_prod_db(path):
    """Raise for the production library DB under any spelling (relative, other case)."""
    if os.path.basename(os.path.normcase(os.path.abspath(str(path)))) == PROD_DB_NAME.lower():
        raise ValueError(f"refusing to open the production DB {PROD_DB_NAME!r} (read-only harness)")
    return path


def parse_card_license(card_text):
    """The ``license:`` value of a model card's YAML front matter, or None."""
    match = re.match(r"\A---\s*\n(.*?)\n---", card_text, re.S)
    if not match:
        return None
    found = re.search(r"^license:\s*(.+?)\s*$", match.group(1), re.M)
    return found.group(1).strip("'\"") if found else None


def cap_free_bytes(cap_bytes, nvml_used, baseline):
    """Free bytes inside the cap: ``cap - (nvml_used - baseline)``, clamped to ``[0, cap]``.

    The stand-in for ``torch.cuda.mem_get_info`` (#184). The baseline is the card's use before
    this worker's first CUDA call (the desktop), so it is never charged to the cap.
    """
    return int(min(cap_bytes, max(0, cap_bytes - max(0, nvml_used - baseline))))


def offload_detected(device_map):
    """True when a ``hf_device_map`` places any module on CPU or disk."""
    if not device_map:
        return False
    return any(str(v).split(":")[0] in ("cpu", "disk") for v in device_map.values())


def is_oom_message(message):
    low = str(message).lower()
    return any(p in low for p in OOM_PATTERNS)


class OomLogHandler(logging.Handler):
    """Counts the recovered-OOM warnings of the production code (secondary signal)."""

    def __init__(self):
        super().__init__(level=logging.WARNING)
        self.events = 0

    def emit(self, record):
        try:
            if is_oom_message(record.getMessage()):
                self.events += 1
        except Exception:
            pass


def output_failed(kind, output):
    """THE failure decision for one photo's production output (``count_failed`` sums it).

    ``kind``: vlm_tags | clip_tags | masks | saliency | scores. ``None`` is what a runner records
    for an exception, an OOM or an unparseable output. An EMPTY tag list is a valid output
    (zero tags): it feeds ``empty_tag_photos`` and can HOLD the candidate, it is never a failure.
    """
    if kind in ("vlm_tags", "clip_tags", "masks", "scores"):
        return output is None
    if kind == "saliency":
        return output is None or all(v is None for v in output.values())
    raise ValueError(f"unknown output kind {kind!r}")


OUTPUT_KINDS = ("vlm_tags", "clip_tags", "masks", "saliency", "scores")


def count_failed(kind, outputs):
    """Photos a production output marks failed (see ``output_failed``)."""
    if kind not in OUTPUT_KINDS:
        raise ValueError(f"unknown output kind {kind!r}")
    return sum(1 for o in outputs if output_failed(kind, o))


FAMILY = {
    "clip_mlp": "clip-head", "clip_sim": "clip-similarity",
    "topiq": "pyiqa", "topiq_iaa": "pyiqa", "liqe": "pyiqa",
    "qrealign_mini": "qrealign", "qrealign_lite": "qrealign", "deqa": "deqa",
    "qwen3_5_2b": "vlm", "qwen3_5_0_8b": "vlm", "qwen3_5_4b": "vlm",
    "birefnet_dynamic": "birefnet", "birefnet_hr": "birefnet",
}
CROSS_FAMILY = "not-applied:cross-family"


def cost_rule(candidate_unit, baseline_unit):
    """``'applied'`` for a same-family pair, ``CROSS_FAMILY`` otherwise (the multiplier means nothing there)."""
    return "applied" if FAMILY[candidate_unit] == FAMILY[baseline_unit] else CROSS_FAMILY


def merge_unit_records(prev, new):
    """A resumed unit's record: the new run wins state / errors, peaks take the max, OOM events sum.

    Rules 1-2 must judge the whole history of the unit, not only its last (usually tiny) run.
    """
    if not prev:
        return dict(new)
    out = {**prev, **new}
    for key in ("nvml_peak_gib", "rss_peak_gib", "max_reserved_gib"):
        vals = [r[key] for r in (prev, new) if r.get(key) is not None]
        out[key] = max(vals) if vals else None
    for key in ("oom_events", "n_done"):
        out[key] = (prev.get(key) or 0) + (new.get(key) or 0)
    out["offload"] = bool(prev.get("offload") or new.get("offload"))
    if "error" not in new:
        out.pop("error", None)          # the new run's outcome replaces an earlier failure text
    if new.get("load_s") is None and prev.get("load_s") is not None:
        out["load_s"] = prev["load_s"]
    return out


def warmup_batches(n_todo, batch_size):
    """Leading batches flagged warm-up (>= WARMUP_IMAGES photos), 0 when nothing else would be timed."""
    k = -(-WARMUP_IMAGES // batch_size)
    return k if n_todo > k * batch_size else 0


def uncapped_mem_check(sampler, torch_module):
    """Step 4: the cap stand-in's reading next to the real ``torch.cuda.mem_get_info()`` (uncapped run)."""
    real_free, total = torch_module.cuda.mem_get_info()
    standin = cap_free_bytes(total, sampler.read_used() or 0, sampler.baseline_bytes or 0)
    return {"standin_free_bytes": int(standin), "real_free_bytes": int(real_free), "total_bytes": int(total),
            "within_tolerance": abs(standin - real_free) <= max(0.05 * total, GIB)}


def worker_env(base, tier):
    """Environment of a worker: the tier's device, never ``FACET_VRAM_PROFILE``."""
    env = dict(base)
    env.pop("FACET_VRAM_PROFILE", None)
    env["FACET_DEVICE"] = tier.device
    if tier.device == "cpu":
        env["CUDA_VISIBLE_DEVICES"] = ""
    env["PYTHONUTF8"] = "1"
    return env


# --------------------------------------------------------------------------
# Pure core: metrics
# --------------------------------------------------------------------------

def jaccard(a, b):
    a, b = set(a), set(b)
    if not a and not b:
        return 1.0
    return len(a & b) / len(a | b)


def tag_set_stats(base_lists, cand_lists, vocab=None):
    """Agreement of two aligned lists of tag lists (photos where both sides are usable)."""
    def restrict(tags):
        return [t for t in tags if vocab is None or t in vocab]
    base = [restrict(b) for b in base_lists]
    cand = [restrict(c) for c in cand_lists]
    scores = [jaccard(b, c) for b, c in zip(base, cand)]
    shared = sum(len(set(b) & set(c)) for b, c in zip(base, cand))
    n_cand = sum(len(set(c)) for c in cand)
    n_base = sum(len(set(b)) for b in base)
    lo, hi = bootstrap_ci(scores, n=N_BOOT, seed=SEED)
    return {
        "n": len(scores),
        "jaccard_per_photo": scores,
        "jaccard_mean": float(np.mean(scores)) if scores else None,
        "jaccard_median": float(np.median(scores)) if scores else None,
        "jaccard_ci": [lo, hi],
        "precision": shared / n_cand if n_cand else None,
        "recall": shared / n_base if n_base else None,
        "mean_tags_base": n_base / len(base) if base else None,
        "mean_tags_cand": n_cand / len(cand) if cand else None,
        "empty_tag_photos": sum(1 for c in cand if not c),
        "both_empty": sum(1 for b, c in zip(base, cand) if not b and not c),
    }


def _binary_on_grid(mask, grid=COMMON_GRID):
    arr = np.asarray(mask)
    h, w = arr.shape[:2]
    rows = np.arange(grid) * h // grid
    cols = np.arange(grid) * w // grid
    return arr[np.ix_(rows, cols)] > 127


def mask_iou(a, b, grid=COMMON_GRID):
    """IoU of two 0/255 masks on a common grid (nearest resize); empty vs empty is 1.0."""
    ma, mb = _binary_on_grid(a, grid), _binary_on_grid(b, grid)
    union = int((ma | mb).sum())
    if union == 0:
        return 1.0
    return int((ma & mb).sum()) / union


def bbox_iou(a, b):
    """IoU of two ``[x0, y0, x1, y1]`` boxes (normalised coordinates)."""
    iw = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    ih = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = iw * ih
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union > 0 else 0.0


def bbox_agreement(base_boxes, cand_boxes, match=BBOX_IOU_MATCH):
    """Subject-box agreement. A box missing on one side is a disagreement, never dropped."""
    agree, both, one, neither, ious = [], 0, 0, 0, []
    for b, c in zip(base_boxes, cand_boxes):
        if b is None and c is None:
            neither += 1
            agree.append(1.0)           # nothing to disagree about
        elif b is None or c is None:
            one += 1
            agree.append(0.0)
        else:
            both += 1
            iou = bbox_iou(b, c)
            ious.append(iou)
            agree.append(1.0 if iou >= match else 0.0)
    lo, hi = bootstrap_ci(agree, n=N_BOOT, seed=SEED)
    return {"n": len(agree), "fraction": float(np.mean(agree)) if agree else None, "ci": [lo, hi],
            "both_found": both, "one_found": one, "neither_found": neither,
            "mean_iou_both": float(np.mean(ious)) if ious else None}


def topk_overlap(embeddings_a, embeddings_b, k=5):
    """Mean overlap@k of each photo's cosine nearest neighbours (self excluded) in two spaces."""
    def neighbours(emb):
        x = np.asarray(emb, dtype=np.float64)
        x = x / np.maximum(np.linalg.norm(x, axis=1, keepdims=True), 1e-12)
        sim = x @ x.T
        np.fill_diagonal(sim, -np.inf)
        kk = min(k, len(x) - 1)
        return [set(np.argsort(-row, kind="stable")[:kk].tolist()) for row in sim], kk
    na, ka = neighbours(embeddings_a)
    nb, _ = neighbours(embeddings_b)
    if ka <= 0:
        return None
    return float(np.mean([len(a & b) / ka for a, b in zip(na, nb)]))


def tier_floor(signals):
    """Median pairwise SRCC among a tier's signals ({name: aligned values}); None below two."""
    names = sorted(signals)
    values = []
    for i, n1 in enumerate(names):
        for n2 in names[i + 1:]:
            srcc, _ = correlate(list(signals[n1]), list(signals[n2]))
            if srcc is not None:
                values.append(srcc)
    return float(statistics.median(values)) if values else None


def _row_spearman(x, y):
    """Spearman per row of two (B, n) arrays (average ranks); NaN where a row has no variance."""
    from scipy.stats import rankdata
    rx, ry = rankdata(x, axis=1), rankdata(y, axis=1)
    rx = rx - rx.mean(axis=1, keepdims=True)
    ry = ry - ry.mean(axis=1, keepdims=True)
    denom = np.sqrt((rx ** 2).sum(axis=1) * (ry ** 2).sum(axis=1))
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.where(denom > 0, (rx * ry).sum(axis=1) / denom, np.nan)


def srcc_diff(candidate, baseline, anchors):
    """Mean over anchors of ``SRCC(candidate, R) - SRCC(baseline, R)``; None when undefined."""
    diffs = []
    for anchor in anchors:
        c, _ = correlate(list(candidate), list(anchor))
        b, _ = correlate(list(baseline), list(anchor))
        if c is not None and b is not None:
            diffs.append(c - b)
    return float(np.mean(diffs)) if diffs else None


def bootstrap_srcc_diff_ci(candidate, baseline, anchors, n_boot=N_BOOT, seed=SEED, alpha=0.05):
    """Percentile CI of ``mean_i[SRCC(cand, R_i) - SRCC(base, R_i)]``, photos resampled JOINTLY.

    One index draw per resample is applied to the candidate, the baseline and every anchor, so
    the pairing survives. Uses a local generator (global numpy RNG untouched, deterministic per
    seed). ``(None, None)`` below 3 photos or when no resample is defined.
    """
    cand = np.asarray(candidate, dtype=float)
    base = np.asarray(baseline, dtype=float)
    refs = [np.asarray(a, dtype=float) for a in anchors]
    n = len(cand)
    if n < 3 or not refs:
        return None, None
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, n, size=(n_boot, n))
    diffs = np.stack([_row_spearman(cand[idx], r[idx]) - _row_spearman(base[idx], r[idx]) for r in refs])
    valid = ~np.isnan(diffs).all(axis=0)
    if not valid.any():
        return None, None
    stat = np.nanmean(diffs[:, valid], axis=0)
    lo, hi = np.percentile(stat, [100 * alpha / 2, 100 * (1 - alpha / 2)])
    return float(lo), float(hi)


def latency_stats(records):
    """Median / p95 s per image over non-warm-up records, plus the warm-up count."""
    times = [r["latency_s"] for r in records if r.get("latency_s") is not None and not r.get("warmup")]
    return {
        "median_s": float(np.median(times)) if times else None,
        "p95_s": float(np.percentile(times, 95)) if times else None,
        "n_timed": len(times),
        "n_warmup": sum(1 for r in records if r.get("warmup")),
    }


# --------------------------------------------------------------------------
# Pure core: winner rule
# --------------------------------------------------------------------------

def fits_budget(tier, max_reserved_gib, nvml_peak_gib, rss_peak_gib):
    """Rule 2. CUDA: reserved <= pass capacity and NVML peak within cap + context allowance."""
    if tier.device == "cpu":
        return rss_peak_gib is not None and rss_peak_gib <= CPU_RAM_BUDGET_GIB
    if max_reserved_gib is None or max_reserved_gib > tier_capacity(tier):
        return False
    return nvml_peak_gib is None or nvml_peak_gib <= tier.cap_gib + CONTEXT_ALLOWANCE_GIB


def _not_worse(slot, facts):
    """Rule 3 reasons ([] when not worse). Each metric is the UPPER bound of its 95% CI."""
    if slot == "quality":
        highs = facts.get("task_ci_hi") or {}
        if not highs or any(h is None for h in highs.values()):
            return ["no-metric"]
        return ["worse-agreement"] if any(h < 0 for h in highs.values()) else []
    if slot == "tagging":
        hi = facts.get("jaccard_ci_hi")
        if hi is None:
            return ["no-metric"]
        ratio = facts.get("tag_count_ratio")
        bad = hi < JACCARD_MIN or facts.get("empty_tag_photos", 0) > EMPTY_TAGS_MAX \
            or ratio is None or abs(ratio - 1.0) > TAG_COUNT_TOLERANCE
        return ["low-overlap"] if bad else []
    if slot == "saliency":
        bbox_hi, iou_hi = facts.get("bbox_ci_hi"), facts.get("mask_iou_ci_hi")
        if bbox_hi is None or iou_hi is None:
            return ["no-metric"]
        return ["subjects-differ"] if bbox_hi < BBOX_AGREE_MIN or iou_hi < MASK_IOU_MIN else []
    raise ValueError(f"no verdict rule for slot {slot!r}")


def verdict(slot, facts):
    """Winner rule 1-5 -> ``{'verdict': ADVANCE|HOLD|REJECT|REFERENCE|SKIPPED, 'reasons': [...]}``."""
    state = facts["state"]
    if facts.get("reference"):
        return {"verdict": "REFERENCE", "reasons": []}
    if state.startswith("skipped") or state == "not-preflighted":
        return {"verdict": "SKIPPED", "reasons": [state]}
    # Rule 1: it ran, enough photos are usable, no offload, no time-guard stop.
    if state.startswith("failed"):
        return {"verdict": "REJECT", "reasons": [state]}
    if state.startswith("partial") or facts.get("timed_out"):
        return {"verdict": "REJECT", "reasons": [f"timeout ({state})"]}
    if facts.get("offload"):
        return {"verdict": "REJECT", "reasons": ["offload"]}
    if facts.get("n_failed", 0) > MAX_FAILED:
        return {"verdict": "REJECT", "reasons": [f"too-many-failed ({facts['n_failed']})"]}
    # Rule 2: fits.
    if not facts.get("fits", False):
        return {"verdict": "REJECT", "reasons": ["over-budget"]}
    holds = _not_worse(slot, facts)                                  # rule 3
    ratio, limit = facts.get("cost_ratio"), COST_LIMITS[slot]        # rule 4
    if facts.get("cost_rule") != CROSS_FAMILY and (ratio is None or ratio > limit):
        holds.append("slow")                                         # cross-family: a human judges the cost
    if facts.get("extra_pass"):
        holds.append("extra-pass")
    if facts.get("oom_events", 0) > 0:
        holds.append("needs-oom-fallback")
    if holds:
        return {"verdict": "HOLD", "reasons": holds}
    return {"verdict": "ADVANCE", "reasons": []}


def pick_winner(rows, baseline_commercial):
    """Rule 6. ``rows``: dicts with id, verdict, commercial, diff, diff_ci for one (tier, slot).

    Among ADVANCE rows the best point estimate leads; rows tied with it (both CIs contain zero)
    are ordered permissive-first. A leader whose CI excludes zero wins alone.
    """
    advance = [r for r in rows if r["verdict"] == "ADVANCE"]
    if not advance:
        return None
    advance.sort(key=lambda r: -(r.get("diff") if r.get("diff") is not None else float("-inf")))

    def spans_zero(r):
        ci = r.get("diff_ci")
        return ci is not None and ci[0] is not None and ci[0] <= 0 <= ci[1]

    lead = advance[0]
    tied = [r for r in advance if spans_zero(r)] if spans_zero(lead) else [lead]
    tied.sort(key=lambda r: r["commercial"] != "yes")                # stable: keeps the point order
    winner = tied[0]
    flag = baseline_commercial != "yes" and winner["commercial"] == "yes"
    return {"id": winner["id"], "commercial_mode_replacement_candidate": flag}


# --------------------------------------------------------------------------
# Resume / manifest helpers
# --------------------------------------------------------------------------

def resume_done_keys(records, retry_failed=True):
    """``done_keys`` over the records a ``--resume`` keeps: failed/oom/timeout are retried."""
    if retry_failed:
        records = [r for r in records if r.get("state") not in STATES_RETRIED]
    return done_keys(records)


def last_records(records, names):
    """{composite: {name: last record}}, ignoring photos that are not in the manifest."""
    keep = set(names)
    out = {}
    for rec in records:
        if rec.get("path") in keep:
            out.setdefault(rec.get("model"), {})[rec["path"]] = rec
    return out


def build_manifest(photos_dir, limit=None):
    """Top-level ``*.jpg`` files, sorted, with the sha256 of each first MiB."""
    names = sorted(n for n in os.listdir(photos_dir)
                   if n.lower().endswith(".jpg") and os.path.isfile(os.path.join(photos_dir, n)))
    if limit:
        names = names[:limit]
    files = []
    for name in names:
        with open(os.path.join(photos_dir, name), "rb") as f:
            files.append({"name": name, "sha256_1mib": hashlib.sha256(f.read(1024 * 1024)).hexdigest()})
    digest = hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()
    return {"photos_dir": photos_dir, "limit": limit, "files": files, "hash": digest}


def check_manifest(run_dir, manifest, resume):
    """Persist the manifest; on ``--resume`` a different photo set aborts with a clear error."""
    path = os.path.join(run_dir, "manifest.json")
    if resume and os.path.exists(path):
        with open(path) as f:
            old = json.load(f)
        if old.get("hash") != manifest["hash"]:
            raise SystemExit(f"--resume refused: the photo set in {manifest['photos_dir']} differs from the "
                             f"one this run directory was started with ({path}). Use a new --out.")
    with open(path, "w") as f:
        json.dump(manifest, f, indent=2)


def parse_only(text):
    """``tier=cpu,slot=quality`` -> {'tier': {...}, 'slot': {...}}; repeated keys accumulate."""
    out = {"tier": set(), "slot": set(), "unit": set()}
    for part in filter(None, (p.strip() for p in (text or "").split(","))):
        key, _, value = part.partition("=")
        if key not in out or not value:
            raise ValueError(f"--only expects tier=,slot=,unit= pairs, got {part!r}")
        out[key].add(value)
    return out


@dataclasses.dataclass(frozen=True)
class Job:
    tier: str
    slot: str
    unit: str
    role: str


def build_jobs(only=None):
    """Worker jobs in run order: tiers 16gb -> cpu, baselines before candidates, quality first."""
    only = only or {"tier": set(), "slot": set(), "unit": set()}
    jobs = []
    for tier_name in TIER_ORDER:
        tier = TIERS[tier_name]
        runnable = {(r.slot, r.unit): r for r in build_matrix([tier], CANDIDATES) if r.outcome == "run"}
        for slot in SLOT_ORDER:
            for unit in BASELINES[tier_name][slot]:
                jobs.append(Job(tier_name, slot, unit, "baseline"))
            for (s, unit), row in runnable.items():
                if s == slot and row.role == "candidate":
                    jobs.append(Job(tier_name, slot, unit, "candidate"))
        for unit in EMBEDDING_REFERENCE.get(tier_name, ()):
            jobs.append(Job(tier_name, "embedding", unit, "reference"))
    return [j for j in jobs if (not only["tier"] or j.tier in only["tier"])
            and (not only["slot"] or j.slot in only["slot"])
            and (not only["unit"] or j.unit in only["unit"])]


# --------------------------------------------------------------------------
# Tier config (needs config.scoring_config / licensing, still no model)
# --------------------------------------------------------------------------

def pin_licensing():
    """Pin the process policy to ``default`` so ``FACET_LICENSING_MODE`` cannot change a baseline."""
    import licensing
    return licensing.set_policy("default")


def build_tier_config(profile, tagging_model=None, qrealign_size=None, config_path=DEFAULT_CONFIG):
    """A ``ScoringConfig`` over the TRACKED defaults with ``profile`` selected in the in-memory dict.

    ``validate=False`` and an explicit path: the operator's local override must not leak into the
    baseline and a validating build can write the file. ``FACET_VRAM_PROFILE`` is not consulted
    (it cannot name ``12gb``): the profile is written into ``models.vram_profile`` instead.
    """
    from config.scoring_config import ScoringConfig
    config = ScoringConfig(config_path, validate=False)
    models = config.config.setdefault("models", {})
    profiles = models.setdefault("profiles", {})
    if profile == "12gb":
        profiles["12gb"] = dict(CANDIDATE_PROFILE_12GB)
    if profile not in profiles:
        raise KeyError(f"profile {profile!r} not in models.profiles")
    if tagging_model is not None:
        profiles[profile] = {**profiles[profile], "tagging_model": tagging_model}
    models["vram_profile"] = profile
    if qrealign_size is not None:
        config.config.setdefault("iqa_extended", {})["qrealign_size"] = qrealign_size
    return config


EXPECTED_TIER = {   # profile -> (clip model_name, extended Q-ReAlign on)
    "legacy": ("ViT-L-14", False),
    "8gb": ("ViT-L-14", True),
    "12gb": ("google/siglip2-so400m-patch16-naflex", True),
    "16gb": ("google/siglip2-so400m-patch16-naflex", True),
}


def tier_config_facts(config):
    from utils.tags import get_tag_params
    return {
        "profile": config._resolved_vram_profile(),
        "clip_model": config.get_clip_config()["model_name"],
        "qrealign_extended": config.get_extended_iqa_settings()["qrealign"],
        "qrealign_size": config.get_qrealign_size(),
        "tag_params": list(get_tag_params(config)),
    }


def assert_tier_config(config, profile, qrealign_size="mini"):
    """Step 3 verify (a): the manager would resolve exactly the tier we think we are measuring."""
    facts = tier_config_facts(config)
    clip_model, qrealign_on = EXPECTED_TIER[profile]
    assert facts["profile"] == profile, facts
    assert facts["clip_model"] == clip_model, facts
    assert facts["qrealign_extended"] is qrealign_on, facts
    assert facts["qrealign_size"] == qrealign_size, facts
    return facts


PLANNER_VARIANTS = {"base": {}, "4b": {"tagging_model": "qwen3.5-4b"}, "lite": {"qrealign_size": "lite"}}


def planner_model_list(profile, variant="base"):
    """The loader names a scan of this tier queues: ``route_models`` over its resolved config."""
    import licensing
    from processing.routing import route_models
    pin_licensing()
    config = build_tier_config(profile, **PLANNER_VARIANTS[variant])
    resolved = config._resolved_vram_profile()
    profile_dict = config.get_model_config()["profiles"][resolved]
    return config, route_models(config.config, profile_dict, config.get_extended_iqa_settings(),
                                tagger_fits=lambda gb: True, policy_=licensing.policy())


def planner_passes(profile, cap_gib, variant="base"):
    """``{'models', 'passes'}``: the route list and its ``group_passes_by_vram`` grouping."""
    from models.model_manager import ModelManager
    config, models = planner_model_list(profile, variant)
    manager = ModelManager.__new__(ModelManager)    # the planner needs config only, not a device
    manager.config = config
    manager._cpu_plan = None
    return {"models": models, "passes": manager.group_passes_by_vram(models, cap_gib)}


def planner_report():
    out = {}
    for tier in TIERS.values():
        variants = ["base", "lite"] + (["4b"] if tier.name in ("12gb", "16gb") else [])
        out[tier.name] = {v: planner_passes(tier.profile, tier.cap_gib or 0.0, v) for v in variants}
    return out


# --------------------------------------------------------------------------
# Resource sampling and the cap (worker only)
# --------------------------------------------------------------------------

def _nvml_handle():
    try:
        import pynvml
        pynvml.nvmlInit()
        return pynvml, pynvml.nvmlDeviceGetHandleByIndex(0)
    except Exception as e:
        log.warning("NVML unavailable (%s): VRAM readings will be missing", e)
        return None, None


class ResourceSampler(threading.Thread):
    """NVML used-bytes peak (minus the pre-load baseline) and process RSS peak at 50 ms."""

    def __init__(self, use_nvml, interval=0.05):
        super().__init__(daemon=True)
        import psutil
        self._proc = psutil.Process()
        self._nvml, self._nvml_dev = _nvml_handle() if use_nvml else (None, None)
        self.interval = interval
        self._stop_event = threading.Event()
        self.baseline_bytes = self.read_used()
        self.peak_used = self.baseline_bytes or 0
        self.peak_rss = self._proc.memory_info().rss

    def read_used(self):
        if self._nvml_dev is None:
            return None
        return int(self._nvml.nvmlDeviceGetMemoryInfo(self._nvml_dev).used)

    def run(self):
        while not self._stop_event.is_set():
            self.sample()
            self._stop_event.wait(self.interval)

    def sample(self):
        self.peak_rss = max(self.peak_rss, self._proc.memory_info().rss)
        used = self.read_used()
        if used is not None:
            self.peak_used = max(self.peak_used, used)

    def finish(self):
        self.sample()
        self._stop_event.set()
        if self.is_alive():
            self.join(timeout=2.0)
        nvml_gib = None if self.baseline_bytes is None else (self.peak_used - self.baseline_bytes) / GIB
        return {"nvml_peak_gib": nvml_gib, "rss_peak_gib": self.peak_rss / GIB}


def apply_cap(cap_gib, sampler):
    """Re-implementation of the #184 recipe, inside the worker only.

    Per-process memory fraction, ``ModelManager.detect_vram`` returning the cap, and
    ``torch.cuda.mem_get_info`` replaced by the cap minus what this worker has added to the card
    (so saliency's batch sizing sees the cap, not the physical 16 GiB). ORT ``gpu_mem_limit``
    is not patched: InsightFace is not run in wave 1.
    """
    import torch
    from models.model_manager import ModelManager
    cap_bytes = int(cap_gib * GIB)
    total = torch.cuda.get_device_properties(0).total_memory
    torch.cuda.set_per_process_memory_fraction(min(1.0, cap_bytes / total))
    ModelManager.detect_vram = staticmethod(lambda: cap_gib)

    def mem_get_info(device=None):
        return cap_free_bytes(cap_bytes, sampler.read_used() or 0, sampler.baseline_bytes or 0), cap_bytes
    torch.cuda.mem_get_info = mem_get_info
    log.info("Cap applied: %.2f GiB of %.2f GiB (baseline %.0f MiB)", cap_gib, total / GIB,
             (sampler.baseline_bytes or 0) / 1024 ** 2)


def cap_selftest(cap_gib, alloc_gib):
    """Step 4 verify: under the cap a too-large allocation is a recorded OOM, not a crash."""
    import torch
    sampler = ResourceSampler(use_nvml=True)
    apply_cap(cap_gib, sampler)
    try:
        block = torch.empty(int(alloc_gib * GIB), dtype=torch.uint8, device="cuda")
        del block
        print(f"alloc {alloc_gib} GiB under cap {cap_gib} GiB: ok")
    except torch.cuda.OutOfMemoryError:
        print(f"alloc {alloc_gib} GiB under cap {cap_gib} GiB: failed:oom")
    finally:
        sampler.finish()


# --------------------------------------------------------------------------
# Worker: runners built from the real production classes
# --------------------------------------------------------------------------

def _chunks(items, size):
    for i in range(0, len(items), size):
        yield items[i:i + size]


def _sync(device):
    if device == "cuda":
        import torch
        torch.cuda.synchronize()


class Runner:
    """``load()`` once, then ``run(pils, bounded)`` per batch -> one result dict per photo.

    A result is ``{'ok': bool, 'values': {...}}``; the worker adds timing and state.
    """
    batch_size = 4
    output_kind = "scores"

    def __init__(self, tier, unit, device):
        self.tier, self.unit, self.device = tier, unit, device
        self.manager = None
        self.extra = {}

    def manager_for(self, profile=None, **overrides):
        from models.model_manager import ModelManager
        config = build_tier_config(profile or self.tier.profile, **overrides)
        assert_tier_config(config, profile or self.tier.profile, overrides.get("qrealign_size", "mini"))
        self.manager = ModelManager(config)
        return self.manager

    def load(self):
        raise NotImplementedError

    def run(self, pils, bounded):
        raise NotImplementedError

    def close(self):
        if self.manager is not None:
            self.manager.unload_all()


class PyiqaRunner(Runner):
    batch_size = 8

    def load(self):
        self.scorer = self.manager_for().load_model_only(self.unit)
        if self.scorer is None:
            raise RuntimeError(f"ModelManager returned no scorer for {self.unit}")

    def run(self, pils, bounded):
        scores = self.scorer.score_batch(bounded)
        signals = UNIT_SIGNALS[self.unit]
        return [{"ok": not output_failed("scores", s),
                 "values": {} if output_failed("scores", s) else {"signals": {n: float(s) for n in signals}}}
                for s in scores]


class ClipRunner(Runner):
    """CLIP / SigLIP features for tags (clip_sim), the MLP aesthetic (clip_mlp) or embeddings."""
    batch_size = 8

    def load(self):
        from utils.tags import get_tag_params
        profile = EMBEDDING_PROFILE.get(self.unit)
        self.clip = self.manager_for(profile).load_model_only("clip")
        if self.clip is None:
            raise RuntimeError("ModelManager returned no CLIP model")
        if self.unit == "clip_mlp":
            from models.aesthetic_head import load_aesthetic_head
            self.head = load_aesthetic_head(self.device)
        if self.unit == "clip_sim":
            from models.tagger import CLIPTagger
            config = self.manager.config
            clip_config = self.manager.get_clip_config()
            self.tagger = CLIPTagger(self.clip["model"], self.device, config=config,
                                     model_name=clip_config.get("model_name", self.clip.get("model_name")),
                                     backend=self.clip.get("backend", "open_clip"))
            self.threshold, self.max_tags = get_tag_params(config)
        self.output_kind = "clip_tags" if self.unit == "clip_sim" else "scores"

    def features(self, pils):
        """Normalised features exactly as ``multi_pass._pass_clip`` computes them."""
        import torch
        model, preprocess = self.clip["model"], self.clip["preprocess"]
        with torch.no_grad():
            if self.clip.get("backend", "open_clip") == "transformers":
                inputs = preprocess(images=pils, return_tensors="pt", padding=True)
                inputs = {k: v.to(self.device) for k, v in inputs.items()}
                feats = model.get_image_features(**inputs)
                if not isinstance(feats, torch.Tensor):
                    feats = feats.pooler_output
            else:
                inputs = torch.stack([preprocess(img) for img in pils]).to(self.device)
                if self.device == "cuda" and next(model.parameters()).dtype == torch.float16:
                    inputs = inputs.half()
                feats = model.encode_image(inputs)
            return torch.nn.functional.normalize(feats, dim=-1)

    def run(self, pils, bounded):
        feats = self.features(pils)
        if self.unit == "clip_mlp":
            from models.aesthetic_head import score_aesthetic
            return [{"ok": True, "values": {"signals": {"aesthetic": float(s)}}}
                    for s in score_aesthetic(self.head, feats)]
        emb = feats.cpu().numpy()
        if self.unit == "clip_sim":
            out = []
            for row in emb:
                tags = self.tagger.get_tags_from_embedding(row.astype(np.float32).tobytes(),
                                                           self.threshold, self.max_tags)
                out.append({"ok": True, "values": {"tags": list(tags), "caption": None}})
            return out
        return [{"ok": True, "values": {"embedding": [float(v) for v in row]}} for row in emb]


class QRealignRunner(Runner):
    """Per image ``score_tasks`` on the production-bounded image, like ``_pass_qrealign``."""
    batch_size = 1

    def load(self):
        # Lite goes through the production loader too: the config's size resolution and licensing.require
        overrides = {"qrealign_size": "lite"} if self.unit == "qrealign_lite" else {}
        self.scorer = self.manager_for(**overrides).load_model_only("qrealign")
        if self.scorer is None:
            raise RuntimeError("Q-ReAlign failed to load")

    def run(self, pils, bounded):
        out = []
        for img in bounded:
            try:
                got = self.scorer.score_tasks(img, QREALIGN_TASKS)
                out.append({"ok": True, "values": {"signals": {f"qrealign_{t}": got[t] for t in QREALIGN_TASKS}}})
            except Exception as e:
                log.error("Q-ReAlign failed: %s", e)
                out.append({"ok": False, "values": {"error": str(e)}})
        return out


def vlm_settings(config, unit, device="cuda"):
    """The ``VLMTagger`` config dict of a tagging unit (2B / 4B are the shipped blocks, copied)."""
    models = config.get_model_config()
    if unit == "qwen3_5_2b":
        return dict(models["qwen3_5_2b"])
    if unit == "qwen3_5_4b":
        return dict(models["qwen3_5_4b"])
    if unit == "qwen3_5_0_8b":   # same class and prompt path; only the checkpoint and the dtype differ
        return {"model_path": "Qwen/Qwen3.5-0.8B", "torch_dtype": "bfloat16" if device == "cuda" else "float32",
                "max_new_tokens": 100, "vlm_batch_size": 4}
    raise KeyError(unit)


class VlmRunner(Runner):
    output_kind = "vlm_tags"

    def __init__(self, tier, unit, device):
        super().__init__(tier, unit, device)
        self.batch_size = 2 if unit == "qwen3_5_4b" else 4

    def load(self):
        from utils.tags import get_tag_params
        if self.unit == "qwen3_5_2b":
            self.tagger = self.manager_for().load_model_only("qwen3_5_tagger")
        elif self.unit == "qwen3_5_4b":
            self.tagger = self.manager_for(tagging_model="qwen3.5-4b").load_model_only("qwen3_5_4b_tagger")
        else:       # 0.8B has no production route: same class and prompt path, harness-built settings
            config = build_tier_config(self.tier.profile)
            self.manager = types.SimpleNamespace(config=config, unload_all=lambda: None)
            from models.vlm_tagger import VLMTagger
            self.tagger = VLMTagger(vlm_settings(config, self.unit, self.device), config)
            self.tagger.load()
        if self.tagger is None:
            raise RuntimeError("VLM tagger failed to load")
        self.extra["dtype"] = vlm_settings(self.manager.config, self.unit, self.device)["torch_dtype"]
        self.max_tags = get_tag_params(self.manager.config)[1]
        if self.device == "cuda":
            device_map = getattr(getattr(self.tagger, "model", None), "hf_device_map", None)
            self.extra["offload"] = offload_detected(device_map)

    def run(self, pils, bounded):
        tags = self.tagger.tag_batch(pils, max_tags=self.max_tags)
        if len(tags) != len(pils):
            tags = [None] * len(pils)
        # an empty list is a valid output with zero tags (see output_failed)
        return [{"ok": not output_failed("vlm_tags", t),
                 "values": {} if t is None else {"tags": list(t), "caption": None}} for t in tags]

    def caption(self, pil):
        try:
            return self.tagger.generate(pil, CAPTION_PROMPT, CAPTION_MAX_TOKENS)
        except Exception as e:
            log.warning("caption failed: %s", e)
            return None


class SaliencyRunner(Runner):
    batch_size = 4
    output_kind = "saliency"

    def load(self):
        if self.unit == "birefnet_dynamic":
            self.scorer = self.manager_for().load_model_only("saliency")
        else:
            from models.saliency_scorer import SaliencyScorer
            base = build_tier_config(self.tier.profile).get_model_config()["saliency"]
            self.scorer = SaliencyScorer(device=self.device, model_name="ZhengPeng7/BiRefNet_HR", resolution=2048,
                                         mask_threshold=base["mask_threshold"],
                                         min_subject_pixels=base["min_subject_pixels"])
            self.scorer.load()
        if self.scorer is None:
            raise RuntimeError("saliency scorer failed to load")

    def run(self, pils, bounded):
        import functools
        from utils.image_loading import bgr_to_gray, pil_to_bgr
        # ONE inference: score_batch is the production call, a tee keeps the masks it generates
        captured, original = [], self.scorer.iter_mask_batches

        def tee(images, batch_size=None):
            for sub_batch in original(images, batch_size):
                captured.extend(sub_batch)      # score_batch empties the sub-batch list as it scores
                yield sub_batch
        self.scorer.iter_mask_batches = tee
        try:
            rebuild = [functools.partial(lambda p: bgr_to_gray(pil_to_bgr(p)), p) for p in pils]
            scores = self.scorer.score_batch(pils, rebuild)
        finally:
            del self.scorer.iter_mask_batches
        self.last_masks = captured + [None] * (len(pils) - len(captured))
        out = []
        for mask, sc in zip(self.last_masks, scores):
            failed = output_failed("masks", mask) or output_failed("saliency", sc)
            out.append({"ok": not failed, "values": {"scores": {k: v for k, v in sc.items()
                                                                if k != "subject_bbox"},
                                                     "bbox": sc.get("subject_bbox")}})
        return out


def make_runner(tier, unit, device):
    slot = UNITS[unit].slot
    if unit in ("topiq", "topiq_iaa", "liqe"):
        return PyiqaRunner(tier, unit, device)
    if unit in ("clip_mlp", "clip_sim", "clip_vit_l14", "siglip2"):
        return ClipRunner(tier, unit, device)
    if unit in ("qrealign_mini", "qrealign_lite"):
        return QRealignRunner(tier, unit, device)
    if slot == "tagging":
        return VlmRunner(tier, unit, device)
    if slot == "saliency":
        return SaliencyRunner(tier, unit, device)
    raise ValueError(f"no runner for unit {unit!r} (reference-only rows are never run)")


def load_batch(photos_dir, names):
    """Production loader + inference bound; ``None`` for an unreadable file."""
    from utils.image_bounds import bound_to_inference_size
    from utils.image_loading import load_image_from_path
    pils, bounded = [], []
    for name in names:
        pil, _ = load_image_from_path(os.path.join(photos_dir, name))
        pils.append(pil)
        bounded.append(None if pil is None else bound_to_inference_size(pil))
    return pils, bounded


def save_mask(run_dir, tier, unit, name, mask):
    from PIL import Image
    folder = os.path.join(run_dir, "masks", tier, unit)
    os.makedirs(folder, exist_ok=True)
    rel = os.path.join("masks", tier, unit, os.path.splitext(name)[0] + ".png")
    Image.fromarray(np.asarray(mask, dtype=np.uint8)).save(os.path.join(run_dir, rel))
    return rel.replace("\\", "/")


def photo_state(res, kind, oom_grew):
    """State of one photo's partial record: ok | failed | oom (log-based: an OOM fallback fired meanwhile)."""
    if res is None:
        return "failed"
    if res["ok"]:
        # the VLM tagger's single-image OOM fallback returns an empty list: that is an OOM, not zero tags
        if kind == "vlm_tags" and oom_grew and not res["values"].get("tags"):
            return "oom"
        return "ok"
    return "oom" if oom_grew else "failed"


def append_unit_record(run_dir, rec):
    with open(os.path.join(run_dir, "units.jsonl"), "a") as f:
        f.write(json.dumps(rec) + "\n")


def run_worker(args):
    """One (tier, unit): load, score the missing photos, append each at once, write the unit record.

    Nothing left to score (a resume of a finished unit) exits before the model is loaded, so the
    finished unit's record is never overwritten by an empty run. A partly resumed unit's record is
    merged with the earlier one (max peaks, summed OOM events): rules 1-2 judge its whole history.
    """
    pin_licensing()
    tier, unit = TIERS[args.tier], UNITS[args.model]
    run_dir = args.out
    with open(os.path.join(run_dir, "manifest.json")) as f:
        names = [x["name"] for x in json.load(f)["files"]]
    key = composite_key(tier.name, unit.slot, unit.id)
    partial = partial_path(os.path.join(run_dir, "results"))
    done = resume_done_keys(load_partial_records(partial), not args.no_retry_failed) if args.resume else set()
    todo = filter_todo([(n, 0) for n in names], key, done)
    if not todo:
        log.info("%s: every photo is already recorded, not loading the model", key)
        return 0
    prev = load_units(run_dir).get(key) if args.resume else None

    oom = OomLogHandler()
    logging.getLogger().addHandler(oom)
    sampler = ResourceSampler(use_nvml=tier.device == "cuda")
    sampler.start()
    unit_rec = {"model": key, "tier": tier.name, "slot": unit.slot, "unit": unit.id, "state": "scored",
                "device": tier.device, "cap_gib": tier.cap_gib if tier.capped else None}
    runner, timed_out, n_done = None, False, 0
    try:
        if tier.device == "cuda":
            import torch
            if tier.capped:
                apply_cap(tier.cap_gib, sampler)
            torch.cuda.reset_peak_memory_stats()
        runner = make_runner(tier, unit.id, tier.device)
        t0 = time.monotonic()
        runner.load()
        unit_rec["load_s"] = time.monotonic() - t0
        unit_rec.update(runner.extra)
        if tier.device == "cuda" and not tier.capped:      # Step 4: stand-in vs the real reading
            unit_rec["mem_get_info"] = uncapped_mem_check(sampler, torch)
        if runner.extra.get("offload"):
            unit_rec["state"] = "failed:offload"
        deadline = time.monotonic() + args.max_minutes_per_candidate * 60
        warm_batches = warmup_batches(len(todo), runner.batch_size)
        for batch_no, chunk in enumerate(_chunks(todo, runner.batch_size) if unit_rec["state"] == "scored" else ()):
            if time.monotonic() > deadline:
                timed_out = True
                break
            pils, bounded = load_batch(args.photos, chunk)
            usable = [i for i, p in enumerate(pils) if p is not None]
            events_before = oom.events
            _sync(tier.device)
            t1 = time.perf_counter()
            results = runner.run([pils[i] for i in usable], [bounded[i] for i in usable]) if usable else []
            _sync(tier.device)
            per_image = (time.perf_counter() - t1) / max(1, len(usable))
            got = dict(zip((chunk[i] for i in usable), results))
            for name in chunk:
                res = got.get(name)
                rec = {"model": key, "tier": tier.name, "slot": unit.slot, "unit": unit.id, "path": name,
                       "latency_s": per_image, "warmup": batch_no < warm_batches}
                rec["state"] = photo_state(res, runner.output_kind, oom.events > events_before)
                rec["values"] = {"error": "unreadable"} if res is None else res["values"]
                if rec["state"] == "ok" and unit.slot == "tagging" and isinstance(runner, VlmRunner):
                    rec["values"]["caption"] = runner.caption(pils[chunk.index(name)])
                if unit.slot == "saliency" and rec["state"] == "ok":
                    mask = runner.last_masks[usable.index(chunk.index(name))]
                    rec["values"]["mask"] = save_mask(run_dir, tier.name, unit.id, name, mask)
                append_partial(partial, rec)
                n_done += 1
    except Exception as e:      # one candidate dying never takes the run with it
        is_oom = "out of memory" in str(e).lower() or type(e).__name__ == "OutOfMemoryError"
        unit_rec["state"] = f"failed:{'oom' if is_oom else type(e).__name__}"
        unit_rec["error"] = str(e)[:500]
        log.exception("worker failed")
    finally:
        logging.getLogger().removeHandler(oom)
        unit_rec.update(sampler.finish())
        unit_rec.update(oom_events=oom.events, timed_out=timed_out, n_done=n_done)
        if tier.device == "cuda":
            try:
                import torch
                unit_rec["max_reserved_gib"] = torch.cuda.max_memory_reserved() / GIB
            except Exception:
                pass
        if runner is not None:
            try:
                runner.close()
            except Exception as e:
                log.warning("unload failed: %s", e)
        unit_rec = merge_unit_records(prev, unit_rec)
        append_unit_record(run_dir, unit_rec)
    return 0 if not unit_rec["state"].startswith("failed") else 1


# --------------------------------------------------------------------------
# Analysis: partial records -> per-candidate metrics, cost and verdict
# --------------------------------------------------------------------------

def load_units(run_dir):
    """{composite: last unit record}."""
    path = os.path.join(run_dir, "units.jsonl")
    out = {}
    if os.path.exists(path):
        with open(path) as f:
            for line in f:
                if line.strip():
                    try:
                        rec = json.loads(line)
                    except json.JSONDecodeError:
                        continue            # a half-written trailing line (killed mid-append)
                    out[rec["model"]] = rec
    return out


def unit_state(unit_rec, records, n_total):
    """Terminal state of a job: scored | partial:N/T | failed:<why> | not-run."""
    if unit_rec is None:
        return "not-run"
    if unit_rec["state"].startswith("failed") or unit_rec["state"] == "not-preflighted":
        return unit_rec["state"]
    n_have = sum(1 for r in records.values() if r.get("state") in ("ok", "failed", "oom"))
    if unit_rec.get("timed_out") or n_have < n_total:
        return f"partial:{n_have}/{n_total}"
    return "scored"


def signal_maps(records):
    """{signal: {name: value}} over the ok records of one quality unit."""
    out = {}
    for name, rec in records.items():
        if rec.get("state") != "ok":
            continue
        for sig, value in rec["values"].get("signals", {}).items():
            if value is not None:
                out.setdefault(sig, {})[name] = value
    return out


def _aligned(maps, names):
    common = [n for n in names if all(n in m for m in maps)]
    return common, [[m[n] for n in common] for m in maps]


def quality_metrics(tier_name, cand_signals, base_signals, all_signals, names):
    """Slot A for one candidate. ``*_signals``: {signal: {name: value}} of that unit / the tier."""
    has_mini = "qrealign_aesthetic" in base_signals
    tasks = {}
    for task in QREALIGN_TASKS:
        cand_sig = f"qrealign_{task}"
        if cand_sig not in cand_signals:
            continue
        base_sig = base_signals.get(cand_sig) if has_mini else None
        base_label = cand_sig if has_mini else "aesthetic"
        if base_sig is None:
            base_sig = all_signals.get("aesthetic")
        anchors = [a for a in TASK_ANCHORS[task] if a in all_signals and not (a == "aesthetic" and not has_mini)]
        if base_sig is None or not anchors:
            tasks[task] = {"n": 0, "diff": None, "ci": [None, None], "baseline_signal": base_label, "anchors": anchors}
            continue
        common, cols = _aligned([cand_signals[cand_sig], base_sig] + [all_signals[a] for a in anchors], names)
        cand, base, refs = cols[0], cols[1], cols[2:]
        lo, hi = bootstrap_srcc_diff_ci(cand, base, refs)
        tasks[task] = {
            "n": len(common), "baseline_signal": base_label, "anchors": anchors,
            "diff": srcc_diff(cand, base, refs), "ci": [lo, hi],
            "srcc_vs_anchor": {a: {"candidate": correlate(cand, r)[0], "baseline": correlate(base, r)[0]}
                               for a, r in zip(anchors, refs)},
        }
    return {"tasks": tasks}


def tagging_metrics(base_records, cand_records, vocab):
    """Slot B over photos both sides scored. A scored photo with ZERO tags is kept: it is what
    ``empty_tag_photos`` (and so HOLD:low-overlap) counts; only failed photos are dropped."""
    names = sorted(n for n in cand_records if cand_records[n].get("state") == "ok"
                   and base_records.get(n, {}).get("state") == "ok")
    stats = tag_set_stats([base_records[n]["values"]["tags"] for n in names],
                          [cand_records[n]["values"]["tags"] for n in names], vocab)
    stats["names"] = names
    return stats


def load_mask(run_dir, rel):
    from PIL import Image
    return np.asarray(Image.open(os.path.join(run_dir, rel)))


def saliency_metrics(run_dir, base_records, cand_records, min_subject_pixels=50):
    from models.saliency_scorer import bbox_from_mask
    names = sorted(n for n in cand_records if cand_records[n].get("state") == "ok"
                   and base_records.get(n, {}).get("state") == "ok")
    ious, base_boxes, cand_boxes = [], [], []
    for n in names:
        bm = load_mask(run_dir, base_records[n]["values"]["mask"])
        cm = load_mask(run_dir, cand_records[n]["values"]["mask"])
        ious.append(mask_iou(bm, cm))
        base_boxes.append(bbox_from_mask(bm, min_subject_pixels))
        cand_boxes.append(bbox_from_mask(cm, min_subject_pixels))
    lo, hi = bootstrap_ci(ious, n=N_BOOT, seed=SEED)
    columns = {}
    for col in ("subject_sharpness", "subject_prominence", "subject_placement", "bg_separation"):
        pairs = [(base_records[n]["values"]["scores"].get(col), cand_records[n]["values"]["scores"].get(col))
                 for n in names]
        pairs = [(b, c) for b, c in pairs if b is not None and c is not None]
        columns[col] = correlate([b for b, _ in pairs], [c for _, c in pairs])[0]
    return {"names": names, "iou_per_photo": ious, "iou_mean": float(np.mean(ious)) if ious else None,
            "iou_median": float(np.median(ious)) if ious else None, "iou_ci": [lo, hi],
            "bbox": bbox_agreement(base_boxes, cand_boxes), "score_srcc": columns}


def _primary_baseline(tier_name, slot):
    if slot == "quality":
        return "qrealign_mini" if "qrealign_mini" in BASELINES[tier_name]["quality"] else "clip_mlp"
    return BASELINES[tier_name][slot][0]


def unit_summary(run_dir, key, records, units, n_total):
    rec_map = records.get(key, {})
    urec = units.get(key)
    return {"state": unit_state(urec, rec_map, n_total),
            "cost": {**latency_stats(list(rec_map.values())),
                     "load_s": (urec or {}).get("load_s"),
                     "max_reserved_gib": (urec or {}).get("max_reserved_gib"),
                     "nvml_peak_gib": (urec or {}).get("nvml_peak_gib"),
                     "rss_peak_gib": (urec or {}).get("rss_peak_gib")},
            "n_failed": sum(1 for r in rec_map.values() if r.get("state") in ("failed", "oom", "timeout")),
            "oom_events": (urec or {}).get("oom_events", 0),
            "offload": bool((urec or {}).get("offload")),
            "timed_out": bool((urec or {}).get("timed_out")),
            "error": (urec or {}).get("error"),
            "photos": {n: r.get("values", {}) | {"state": r.get("state")} for n, r in sorted(rec_map.items())}}


def analyze_run(run_dir, manifest, vocab=None, planner=None):
    """Everything the report shows, from the partial/unit files alone (no model, no GPU)."""
    names = [f["name"] for f in manifest["files"]]
    records = last_records(load_partial_records(partial_path(os.path.join(run_dir, "results"))), names)
    units = load_units(run_dir)
    tiers = {}
    for tier in TIERS.values():
        capacity = tier_capacity(tier)
        slots = {}
        for slot in SLOT_ORDER:
            base_units = BASELINES[tier.name][slot]
            baseline = {u: {"label": UNITS[u].label, "licence": unit_licence(u),
                            **unit_summary(run_dir, composite_key(tier.name, slot, u), records, units, len(names))}
                        for u in base_units}
            primary = _primary_baseline(tier.name, slot)
            base_recs = records.get(composite_key(tier.name, slot, primary), {})
            all_signals = {}
            if slot == "quality":
                for u in base_units:
                    for sig, m in signal_maps(records.get(composite_key(tier.name, slot, u), {})).items():
                        all_signals.setdefault(sig, m)
            candidates = []
            rows = [r for r in build_matrix([tier], CANDIDATES) if r.slot == slot]
            for row in rows:
                cand = {"id": row.unit, "label": UNITS[row.unit].label, "role": row.role,
                        "licence": unit_licence(row.unit), "outcome": row.outcome,
                        "estimate_gb": row.estimate_gb, "capacity_gib": row.capacity_gib}
                key = composite_key(tier.name, slot, row.unit)
                if row.outcome != "run":
                    cand.update(state=f"skipped:{row.outcome.split(':')[1]}", metrics={}, cost={}, photos={})
                    cand.update(verdict(slot, {"state": cand["state"], "reference": row.role == "reference"}))
                    candidates.append(cand)
                    continue
                summary = unit_summary(run_dir, key, records, units, len(names))
                cand.update(summary)
                crecs = records.get(key, {})
                facts = {"state": summary["state"], "reference": row.role == "reference",
                         "n_failed": summary["n_failed"], "offload": summary["offload"],
                         "timed_out": summary["timed_out"], "oom_events": summary["oom_events"],
                         "fits": fits_budget(tier, summary["cost"]["max_reserved_gib"],
                                             summary["cost"]["nvml_peak_gib"], summary["cost"]["rss_peak_gib"])}
                base_median = baseline[primary]["cost"]["median_s"]
                cmed = summary["cost"]["median_s"]
                rule = cost_rule(row.unit, primary)
                ratio = cmed / base_median if cmed and base_median else None
                facts["cost_rule"] = rule
                facts["cost_ratio"] = None if rule == CROSS_FAMILY else ratio
                cand["cost_compare"] = {"rule": rule, "baseline_unit": primary, "candidate_s_per_image": cmed,
                                        "baseline_s_per_image": base_median, "ratio": ratio}
                if planner and tier.device == "cuda" and UNITS[row.unit].slot != "saliency":
                    variant = next(c.variant for c in CANDIDATES if c.unit == row.unit)
                    if variant and variant in planner[tier.name]:
                        facts["extra_pass"] = (len(planner[tier.name][variant]["passes"])
                                               > len(planner[tier.name]["base"]["passes"]))
                metrics, diff, diff_ci = {}, None, None
                if summary["state"] == "scored" or summary["state"].startswith("partial"):
                    if slot == "quality":
                        base_sig = signal_maps(base_recs)
                        metrics = quality_metrics(tier.name, signal_maps(crecs), base_sig, all_signals, names)
                        tasks = metrics["tasks"]
                        facts["task_ci_hi"] = {t: v["ci"][1] for t, v in tasks.items()}
                        diffs = [v["diff"] for v in tasks.values() if v["diff"] is not None]
                        diff = float(np.mean(diffs)) if diffs else None
                        los = [v["ci"][0] for v in tasks.values() if v["ci"][0] is not None]
                        his = [v["ci"][1] for v in tasks.values() if v["ci"][1] is not None]
                        diff_ci = [min(los), max(his)] if los and his else None
                    elif slot == "tagging":
                        metrics = tagging_metrics(base_recs, crecs, vocab)
                        facts["jaccard_ci_hi"] = metrics["jaccard_ci"][1]
                        facts["empty_tag_photos"] = metrics["empty_tag_photos"]
                        mb, mc = metrics["mean_tags_base"], metrics["mean_tags_cand"]
                        facts["tag_count_ratio"] = mc / mb if mb else None
                        diff, diff_ci = metrics["jaccard_mean"], metrics["jaccard_ci"]
                    else:
                        metrics = saliency_metrics(run_dir, base_recs, crecs)
                        facts["bbox_ci_hi"] = metrics["bbox"]["ci"][1]
                        facts["mask_iou_ci_hi"] = metrics["iou_ci"][1]
                        diff, diff_ci = metrics["iou_mean"], metrics["iou_ci"]
                cand.update(metrics=metrics, diff=diff, diff_ci=diff_ci, facts=facts)
                cand.update(verdict(slot, facts))
                candidates.append(cand)
            base_lic = baseline[primary]["licence"]["commercial"]
            winner = pick_winner([{"id": c["id"], "verdict": c["verdict"], "commercial": c["licence"]["commercial"],
                                   "diff": c.get("diff"), "diff_ci": c.get("diff_ci")}
                                  for c in candidates if c["role"] == "candidate"], base_lic)
            floor = tier_floor({s: [m[n] for n in sorted(m)] for s, m in all_signals.items()
                                if len(m) == len(names)}) if slot == "quality" else None
            slots[slot] = {"baseline": {"primary": primary, "units": baseline}, "candidates": candidates,
                           "winner": winner, "tier_floor": floor}
            if slot == "tagging" and tier.name == "8gb":    # the 2B referee comes from the 16gb baseline run
                slots[slot]["referee"] = {
                    "label": "Qwen3.5-2B (from the 16gb tier)", "licence": unit_licence("qwen3_5_2b"),
                    **unit_summary(run_dir, composite_key("16gb", "tagging", "qwen3_5_2b"), records, units, len(names))}
        tiers[tier.name] = {"profile": tier.profile, "cap_gib": tier.cap_gib, "capacity_gib": capacity,
                            "slots": slots}
    return tiers


def embedding_reference(records, names):
    """Slot D reference row: top-5 overlap between the two embedding towers (16 GB tier)."""
    a, b = EMBEDDING_REFERENCE["16gb"]
    ra = records.get(composite_key("16gb", "embedding", a), {})
    rb = records.get(composite_key("16gb", "embedding", b), {})
    common = [n for n in names if ra.get(n, {}).get("state") == "ok" and rb.get(n, {}).get("state") == "ok"]
    if len(common) < 3:
        return {"pair": [a, b], "n": len(common), "overlap_at_5": None}
    return {"pair": [a, b], "n": len(common),
            "overlap_at_5": topk_overlap([ra[n]["values"]["embedding"] for n in common],
                                         [rb[n]["values"]["embedding"] for n in common])}


# --------------------------------------------------------------------------
# Report writers
# --------------------------------------------------------------------------

def _fmt(x, spec="{:+.3f}"):
    return "n/a" if x is None else spec.format(x)


def _ci(ci):
    return "n/a" if not ci or ci[0] is None else f"[{ci[0]:+.3f}, {ci[1]:+.3f}]"


def _chip(lic):
    return f"{lic['commercial']}{'' if lic['source'] == 'registry' else '*'}"


def stem_id(name):
    return "p-" + re.sub(r"[^A-Za-z0-9_-]", "_", os.path.splitext(name)[0])


def write_results_json(path, results):
    with open(path, "w") as f:
        json.dump(results, f, indent=2, sort_keys=True)


THRESHOLD_LINES = (
    "Thresholds (all proposals, confirm or change): >= 47 of 49 scored; no offload; fits tier capacity; "
    "'not worse' = upper 95% bound of the paired SRCC difference >= 0 (quality), Jaccard >= 0.30 with "
    "<= 2 empty and tag count within +-50% (tagging), bbox agreement >= 0.90 and median-mask IoU >= 0.85 "
    "(saliency); cost <= 3.0x quality / 2.0x tagging / 4.0x saliency; permissive licence wins ties.",
    "ADVANCE means only: no large regression found + fits + cost OK. n = 49 cannot detect small differences, "
    "and agreement is sameness, not quality: judge by the review pages.",
)


def render_report_md(results):
    out = ["# Facet model candidates A/B, wave 1", "", *THRESHOLD_LINES, ""]
    env = results.get("env", {})
    if results.get("manifest", {}).get("limit"):
        out += [f"**SMOKE RUN: first {results['manifest']['limit']} photos only.**", ""]
    out += [f"Licensing policy: {env.get('licensing_policy', 'default')}. Photos: {len(results['manifest']['files'])}.", ""]
    for tier_name, tier in sorted(results["tiers"].items()):
        out += [f"## Tier {tier_name} (profile {tier['profile']}, per-pass capacity {tier['capacity_gib']:.1f} GiB)", ""]
        for slot, data in tier["slots"].items():
            out += [f"### {slot}", ""]
            out += ["| candidate | licence | state | agreement (95% CI) | s/img | peak VRAM | peak RAM | verdict |",
                    "|---|---|---|---|---|---|---|---|"]
            for uid, b in data["baseline"]["units"].items():
                c = b["cost"]
                out.append(f"| {b['label']} (baseline) | {_chip(b['licence'])} | {b['state']} | - | "
                           f"{_fmt(c.get('median_s'), '{:.2f}')} | {_fmt(c.get('max_reserved_gib'), '{:.2f}')} | "
                           f"{_fmt(c.get('rss_peak_gib'), '{:.2f}')} | - |")
            for cand in data["candidates"]:
                c = cand.get("cost", {})
                agree = _ci(cand.get("diff_ci")) if cand.get("diff_ci") else "-"
                reasons = (": " + ", ".join(cand["reasons"])) if cand["reasons"] else ""
                out.append(f"| {cand['label']} | {_chip(cand['licence'])} | {cand['state']} | {agree} | "
                           f"{_fmt(c.get('median_s'), '{:.2f}')} | {_fmt(c.get('max_reserved_gib'), '{:.2f}')} | "
                           f"{_fmt(c.get('rss_peak_gib'), '{:.2f}')} | {cand['verdict']}{reasons} |")
            out.append("")
            for cand in data["candidates"]:
                cc = cand.get("cost_compare")
                if cc and cc["rule"] == CROSS_FAMILY:
                    out += [f"cost_rule={cc['rule']} for {cand['label']}: no cost multiplier applied, "
                            f"{_fmt(cc['candidate_s_per_image'], '{:.3f}')} s/img vs "
                            f"{_fmt(cc['baseline_s_per_image'], '{:.3f}')} s/img "
                            f"({UNITS[cc['baseline_unit']].label}); judge the cost by eye.", ""]
            if data.get("tier_floor") is not None:
                out += [f"tier_floor (context only): median pairwise SRCC among the tier's signals = "
                        f"{data['tier_floor']:+.3f}", ""]
            win = data.get("winner")
            if win:
                flag = " (commercial-mode replacement candidate)" if win["commercial_mode_replacement_candidate"] else ""
                lic = next(c["licence"] for c in data["candidates"] if c["id"] == win["id"])
                out += [f"Proposed: **{win['id']}** ADVANCE, licence ({lic['commercial']}, {lic['code']}, "
                        f"{lic['weights']}, {lic['source']}){flag}.", ""]
    planner = results.get("planner_passes") or {}
    if planner:
        out += ["## Planner pass lists", ""]
        for tier_name, variants in sorted(planner.items()):
            for variant, plan in sorted(variants.items()):
                out.append(f"- {tier_name}/{variant}: models {plan['models']} -> passes {plan['passes']}")
        out.append("")
    look = results.get("second_look") or {}
    if look:
        out += ["## Worth a second look", ""]
        for key, items in sorted(look.items()):
            out.append(f"- {key}: " + ", ".join(f"[{n}](review_{key.split('|')[0]}.html#{stem_id(n)})" for n in items))
        out.append("")
    ref = results.get("reference_rows") or {}
    if ref.get("embedding"):
        e = ref["embedding"]
        out += ["## Reference rows", "",
                f"Embedding retrieval overlap@5 {e['pair'][0]} vs {e['pair'][1]}: {_fmt(e['overlap_at_5'], '{:.3f}')} "
                f"(n={e['n']}).", ""]
    return "\n".join(out)


def second_look(tiers, k=5):
    """Top-``k`` photos where a candidate and its baseline disagree most (largest rank shift / lowest overlap)."""
    out = {}
    for tier_name, tier in tiers.items():
        for slot, data in tier["slots"].items():
            for cand in data["candidates"]:
                m = cand.get("metrics") or {}
                if slot == "tagging" and m.get("names"):
                    order = np.argsort(m["jaccard_per_photo"], kind="stable")
                    names = [m["names"][i] for i in order[:k]]
                elif slot == "saliency" and m.get("names"):
                    order = np.argsort(m["iou_per_photo"], kind="stable")
                    names = [m["names"][i] for i in order[:k]]
                elif slot == "quality" and cand.get("photos"):
                    names = _rank_shift(data, cand, k)
                else:
                    continue
                if names:
                    out[f"{tier_name}|{slot}|{cand['id']}"] = names
    return out


def _rank_shift(slot_data, cand, k):
    prim = slot_data["baseline"]["units"][slot_data["baseline"]["primary"]]["photos"]
    sig = "qrealign_aesthetic"
    base_sig = sig if slot_data["baseline"]["primary"].startswith("qrealign") else "aesthetic"
    pairs = [(n, prim[n]["signals"].get(base_sig), cand["photos"][n].get("signals", {}).get(sig))
             for n in cand["photos"] if n in prim and prim[n].get("state") == "ok"
             and cand["photos"][n].get("state") == "ok"]
    pairs = [(n, b, c) for n, b, c in pairs if b is not None and c is not None]
    if len(pairs) < 3:
        return []

    from scipy.stats import rankdata
    shift = np.abs(rankdata([b for _, b, _ in pairs]) - rankdata([c for _, _, c in pairs]))
    return [pairs[i][0] for i in np.argsort(-shift, kind="stable")[:k]]


HTML_CSS = (
    "body{font:14px system-ui,sans-serif;margin:16px;max-width:1400px}"
    "details{border:1px solid #888;margin:6px 0;padding:6px}summary{cursor:pointer;font-weight:600}"
    "table{border-collapse:collapse}td,th{border:1px solid #aaa;padding:2px 6px;text-align:left}"
    "img{max-width:480px;height:auto}.chip{border-radius:8px;padding:0 6px;font-size:12px}"
    ".chip-yes{background:#cfc}.chip-no{background:#fcc}.chip-unclear{background:#ffc}"
    ".diff{background:#fd8}.cols{display:flex;gap:12px;flex-wrap:wrap}"
)


def _tag_cells(base, cand):
    b, c = set(base or []), set(cand or [])
    def mark(tags, other):
        return ", ".join(f"<span class=\"diff\">{html.escape(t)}</span>" if t not in other else html.escape(t)
                         for t in tags) or "-"
    return mark(base or [], c), mark(cand or [], b)


def _cell_text(p):
    if "signals" in p:
        return ", ".join(f"{html.escape(s)}={v:.2f}" for s, v in sorted(p["signals"].items()) if v is not None)
    if "tags" in p:
        return html.escape(", ".join(p["tags"])) + (f"<br><em>{html.escape(p['caption'])}</em>" if p.get("caption") else "")
    if "scores" in p:
        return ", ".join(f"{html.escape(s)}={v:.2f}" for s, v in sorted(p["scores"].items()) if v is not None)
    return html.escape(str(p.get("state")))


def render_review_html(results, tier_name):
    """One static page per tier: a <details> per photo, a table with ONE COLUMN PER MODEL."""
    tier = results["tiers"][tier_name]
    names = [f["name"] for f in results["manifest"]["files"]]
    cols = []   # (slot, label, licence, photos)
    for slot, data in tier["slots"].items():
        for uid, b in data["baseline"]["units"].items():
            cols.append((slot, f"{b['label']} (baseline)", b["licence"], b["photos"]))
        for c in data["candidates"]:
            if c.get("photos"):
                cols.append((slot, c["label"], c["licence"], c["photos"]))
        if data.get("referee"):
            ref = data["referee"]
            cols.append((slot, ref["label"], ref["licence"], ref["photos"]))
    head = "".join(
        f"<th>{html.escape(slot)}: {html.escape(label)} "
        f"<span class=\"chip chip-{html.escape(lic['commercial'])}\">{html.escape(lic['commercial'])}</span></th>"
        for slot, label, lic, _ in cols)
    cost_rows = []
    for slot, data in tier["slots"].items():
        for c in data["candidates"]:
            cc = c.get("cost_compare")
            if cc:
                cost_rows.append(
                    f"<tr><td>{html.escape(slot)}</td><td>{html.escape(c['label'])}</td>"
                    f"<td>{_fmt(cc['candidate_s_per_image'], '{:.3f}')}</td>"
                    f"<td>{_fmt(cc['baseline_s_per_image'], '{:.3f}')} ({html.escape(cc['baseline_unit'])})</td>"
                    f"<td>{html.escape(cc['rule'])}</td></tr>")
    parts = [f"<!doctype html><html><head><meta charset=\"utf-8\"><title>Review {html.escape(tier_name)}</title>"
             f"<style>{HTML_CSS}</style></head><body><h1>Tier {html.escape(tier_name)}</h1>",
             "<p><a href=\"index.html\">index</a>. Saliency overlay: baseline mask red, candidate blue, overlap purple.</p>"]
    if cost_rows:
        parts.append("<table><tr><th>slot</th><th>candidate</th><th>s/img</th><th>baseline s/img</th><th>cost rule</th></tr>"
                     + "".join(cost_rows) + "</table>")
    for name in names:
        parts.append(f"<details id=\"{stem_id(name)}\"><summary>{html.escape(name)}</summary><div class=\"cols\">")
        parts.append(f"<div><img src=\"img/{html.escape(name)}\" alt=\"{html.escape(name)}\"></div><div>")
        cells = "".join(f"<td>{_cell_text(photos[name]) if photos.get(name) else '-'}</td>"
                        for _, _, _, photos in cols)
        parts.append(f"<table><tr>{head}</tr><tr>{cells}</tr></table>")
        for slot, data in tier["slots"].items():
            if slot != "tagging":
                continue
            base = data["baseline"]["units"][data["baseline"]["primary"]]["photos"].get(name, {})
            for c in data["candidates"]:
                cp = c.get("photos", {}).get(name)
                if cp and "tags" in cp:
                    bt, ct = _tag_cells(base.get("tags"), cp.get("tags"))
                    parts.append(f"<p>tags {html.escape(c['label'])}: baseline {bt} | candidate {ct}</p>")
        for c in (c for d in tier["slots"].values() for c in d["candidates"]):
            ov = c.get("photos", {}).get(name, {}).get("overlay")
            if ov:
                parts.append(f"<img src=\"{html.escape(ov)}\" alt=\"overlay {html.escape(c['label'])}\">")
        parts.append("</div></div></details>")
    parts.append("</body></html>")
    return "".join(parts)


def render_index_html(results):
    links = "".join(f"<li><a href=\"review_{html.escape(t)}.html\">{html.escape(t)}</a></li>"
                    for t in sorted(results["tiers"]))
    return (f"<!doctype html><html><head><meta charset=\"utf-8\"><title>Model candidates A/B</title>"
            f"<style>{HTML_CSS}</style></head><body><h1>Model candidates A/B, wave 1</h1><ul>{links}</ul>"
            f"<p><a href=\"report.md\">report.md</a></p></body></html>")


def write_images(run_dir, photos_dir, names, results):
    """480 px copies of the photos and the saliency overlays (red baseline, blue candidate)."""
    from PIL import Image, ImageOps
    img_dir = os.path.join(run_dir, "img")
    os.makedirs(img_dir, exist_ok=True)
    thumbs = {}
    for name in names:
        with Image.open(os.path.join(photos_dir, name)) as im:
            im = ImageOps.exif_transpose(im).convert("RGB")      # the loader's orientation
            im.thumbnail((480, 480))
            im.save(os.path.join(img_dir, name), quality=85)
            thumbs[name] = im.copy()
    for tier_name, tier in results["tiers"].items():
        data = tier["slots"]["saliency"]
        base_photos = data["baseline"]["units"][data["baseline"]["primary"]]["photos"]
        for cand in data["candidates"]:
            for name, p in cand.get("photos", {}).items():
                bp = base_photos.get(name, {})
                if not (p.get("mask") and bp.get("mask")):
                    continue
                size = thumbs[name].size
                bm = np.asarray(Image.open(os.path.join(run_dir, bp["mask"])).resize(size)) > 127
                cm = np.asarray(Image.open(os.path.join(run_dir, p["mask"])).resize(size)) > 127
                canvas = np.asarray(thumbs[name]).astype(float)
                tint = np.zeros_like(canvas)
                tint[bm] += (255, 0, 0)
                tint[cm] += (0, 0, 255)
                shown = bm | cm
                canvas[shown] = canvas[shown] * 0.5 + np.clip(tint[shown], 0, 255) * 0.5
                rel = os.path.join("overlays", tier_name, cand["id"], os.path.splitext(name)[0] + ".png")
                os.makedirs(os.path.join(run_dir, os.path.dirname(rel)), exist_ok=True)
                Image.fromarray(canvas.astype(np.uint8)).save(os.path.join(run_dir, rel))
                p["overlay"] = rel.replace("\\", "/")


def write_report(run_dir, photos_dir, manifest, env, with_planner=True):
    """Analyse the partial files and write results.json, report.md, review_<tier>.html, index.html."""
    from config.scoring_config import ScoringConfig
    config = ScoringConfig(DEFAULT_CONFIG, validate=False)
    planner = planner_report() if with_planner else {}
    tiers = analyze_run(run_dir, manifest, vocab=set(config.get_tag_vocabulary()), planner=planner)
    names = [f["name"] for f in manifest["files"]]
    records = last_records(load_partial_records(partial_path(os.path.join(run_dir, "results"))), names)
    results = {"env": env, "manifest": manifest, "tiers": tiers, "planner_passes": planner,
               "reference_rows": {"embedding": embedding_reference(records, names)},
               "second_look": second_look(tiers)}
    write_images(run_dir, photos_dir, names, results)
    write_results_json(os.path.join(run_dir, "results.json"), results)
    with open(os.path.join(run_dir, "report.md"), "w", encoding="utf-8") as f:
        f.write(render_report_md(results))
    for tier_name in tiers:
        with open(os.path.join(run_dir, f"review_{tier_name}.html"), "w", encoding="utf-8") as f:
            f.write(render_review_html(results, tier_name))
    with open(os.path.join(run_dir, "index.html"), "w", encoding="utf-8") as f:
        f.write(render_index_html(results))
    return results


# --------------------------------------------------------------------------
# Preflight and orchestration
# --------------------------------------------------------------------------

def fetch_repo_facts(repo):
    """Model card licence, ``model_type`` and commit of a hub repo (small files only)."""
    from huggingface_hub import HfApi, hf_hub_download
    info = HfApi().model_info(repo)
    card_path = hf_hub_download(repo, "README.md")
    cfg_path = hf_hub_download(repo, "config.json")
    with open(card_path, encoding="utf-8") as f:
        licence = parse_card_license(f.read())
    with open(cfg_path, encoding="utf-8") as f:
        model_type = json.load(f).get("model_type")
    return {"repo": repo, "card_license": licence, "model_type": model_type, "commit": info.sha}


def run_preflight(args, network=True):
    """Step 1. Returns (problems, facts); prints the licence lines before any weight is fetched."""
    problems = []
    if not is_conda_python(sys.executable):
        problems.append(f"python is not the conda one: {sys.executable}")
    problems += [f"not on D:: {p}" for p in check_paths_on_d(os.environ, args.out)]
    try:
        import transformers
        if not check_transformers_version(transformers.__version__):
            problems.append(f"transformers {transformers.__version__} outside [5.3, 5.16)")
    except ImportError:
        problems.append("transformers is not importable")
    if _nvml_handle()[1] is None:
        problems.append("NVML not reachable")
    if not os.path.isdir(args.photos):
        problems.append(f"photos folder missing: {args.photos}")
    else:
        found = len(build_manifest(args.photos)["files"])
        if found != 49:
            problems.append(f"expected 49 top-level *.jpg, found {found}")
    facts = {}
    if network:
        for unit, repo in DOWNLOAD_REPOS.items():
            try:
                facts[unit] = fetch_repo_facts(repo)
                print(f"{repo}: licence {facts[unit]['card_license']}, model_type {facts[unit]['model_type']}, "
                      f"commit {facts[unit]['commit']}")
            except Exception as e:
                problems.append(f"model card fetch failed for {repo}: {e}")
    return problems, facts


def print_matrix():
    rows = []
    for tier_name in TIER_ORDER:
        tier = TIERS[tier_name]
        rows += baseline_rows(tier)
        rows += build_matrix([tier], CANDIDATES)
    print(f"{'tier':<5} {'slot':<9} {'unit':<18} {'role':<10} {'outcome':<20} {'estimate':>8} {'capacity':>8}")
    for r in rows:
        est = "-" if r.estimate_gb is None else f"{r.estimate_gb:.1f}"
        print(f"{r.tier:<5} {r.slot:<9} {r.unit:<18} {r.role:<10} {r.outcome:<20} {est:>8} {r.capacity_gib:>8.1f}")
    for tier_name in TIER_ORDER:
        for unit in EMBEDDING_REFERENCE.get(tier_name, ()):
            print(f"{tier_name:<5} {'embedding':<9} {unit:<18} {'reference':<10} {'run':<20}")
    for tier_name, variants in planner_report().items():
        for variant, plan in variants.items():
            print(f"planner {tier_name}/{variant}: {plan['passes']}")


def preflight_blocked(jobs, preflight):
    """Split ``jobs`` into (runnable, blocked): a unit that downloads weights needs its licence line recorded."""
    seen = {v.get("repo") for v in (preflight or {}).values()}
    runnable, blocked = [], []
    for job in jobs:
        needs = DOWNLOAD_REPOS.get(job.unit)
        (blocked if needs and needs not in seen else runnable).append(job)
    return runnable, blocked


def run_job(args, job, run_dir):
    """Launch one worker; on death record the exit and the last log lines as the unit result."""
    tier = TIERS[job.tier]
    cmd = [sys.executable, os.path.abspath(__file__), "--worker", "--out", run_dir, "--photos", args.photos,
           "--tier", job.tier, "--slot", job.slot, "--model", job.unit,
           "--max-minutes-per-candidate", str(args.max_minutes_per_candidate), "--cap-gib", str(args.cap_gib)]
    if args.resume:
        cmd.append("--resume")
    if args.no_retry_failed:
        cmd.append("--no-retry-failed")
    log_dir = os.path.join(run_dir, "logs")
    os.makedirs(log_dir, exist_ok=True)
    log_path = os.path.join(log_dir, f"{job.tier}_{job.slot}_{job.unit}.log")
    log.info("worker %s/%s/%s", job.tier, job.slot, job.unit)
    with open(log_path, "w") as lf:
        try:
            code = subprocess.run(cmd, env=worker_env(os.environ, tier), stdout=lf, stderr=subprocess.STDOUT,
                                  timeout=args.max_minutes_per_candidate * 60 + 600).returncode
        except subprocess.TimeoutExpired:
            code = -9
    key = composite_key(job.tier, job.slot, job.unit)
    units = load_units(run_dir)
    wrote = units.get(key)
    if code != 0 and (wrote is None or not wrote["state"].startswith("failed")):
        with open(log_path, errors="replace") as lf:
            tail = "\n".join(lf.read().splitlines()[-8:])
        rec = {"model": key, "tier": job.tier, "slot": job.slot, "unit": job.unit, "error": tail}
        with open(os.path.join(run_dir, "manifest.json")) as f:
            names = [x["name"] for x in json.load(f)["files"]]
        n_have = len(last_records(load_partial_records(partial_path(os.path.join(run_dir, "results"))),
                                  names).get(key, {}))
        if code == -9 and n_have:      # the parent's timeout with photos on disk is a partial unit, not a crash
            rec.update(state="scored", timed_out=True)
        else:
            rec["state"] = f"failed:exit-{code}"
        append_unit_record(run_dir, merge_unit_records(wrote, rec))


def hf_snapshot_commits(hf_home=None):
    """{repo: commit} of every model snapshot found in the local hub cache (best effort, no network)."""
    root = os.path.join(hf_home or os.environ.get("HF_HOME") or "", "hub")
    out = {}
    try:
        for entry in sorted(os.listdir(root)):
            ref = os.path.join(root, entry, "refs", "main")
            if entry.startswith("models--") and os.path.isfile(ref):
                with open(ref) as f:
                    out[entry[len("models--"):].replace("--", "/")] = f.read().strip()
    except OSError:
        pass
    return out


def describe_env(args=None, manifest=None):
    """Interpreter, library versions, GPU / RAM and the cached model commits (written to env.json)."""
    import platform
    env = {"python": sys.version.split()[0], "platform": platform.platform(), "licensing_policy": "default",
           "seed": SEED, "config_path": DEFAULT_CONFIG, "config_sha256": _sha256_file(DEFAULT_CONFIG),
           "hf_commits": hf_snapshot_commits()}
    if args is not None:
        env["args"] = {k: v for k, v in vars(args).items() if not k.startswith("_")}
    for mod in ("torch", "transformers", "pyiqa"):
        try:
            env[mod] = __import__(mod).__version__
        except Exception:
            env[mod] = None
    try:
        import psutil
        env["system_ram_gib"] = psutil.virtual_memory().total / GIB
    except Exception:
        env["system_ram_gib"] = None
    try:
        import torch
        props = torch.cuda.get_device_properties(0)
        env["gpu_name"], env["gpu_total_vram_gib"] = props.name, props.total_memory / GIB
    except Exception:
        env["gpu_name"] = env["gpu_total_vram_gib"] = None
    return env


def run_all(args):
    bad = check_paths_on_d(os.environ, args.out)
    if bad:
        raise SystemExit("refusing to start, these resolve off D: " + "; ".join(bad))
    os.makedirs(args.out, exist_ok=True)
    manifest = build_manifest(args.photos, args.limit)
    if not manifest["files"]:
        raise SystemExit(f"no top-level *.jpg in {args.photos}")
    check_manifest(args.out, manifest, args.resume)
    partial = partial_path(os.path.join(args.out, "results"))
    if not args.resume:
        ensure_fresh_partial_file(partial, False)
        for stale in ("units.jsonl",):
            if os.path.exists(os.path.join(args.out, stale)):
                os.remove(os.path.join(args.out, stale))
    problems, _ = run_preflight(args, network=False)
    if problems:
        raise SystemExit("preflight failed:\n  " + "\n  ".join(problems))
    preflight = {}
    pre_path = os.path.join(args.out, "preflight.json")
    if os.path.exists(pre_path):
        with open(pre_path) as f:
            preflight = json.load(f)
    pin_licensing()
    env = describe_env(args, manifest)
    with open(os.path.join(args.out, "env.json"), "w") as f:
        json.dump(env, f, indent=2)
    # the download gate runs BEFORE any worker: a blocked unit is marked, the rest of the run and the report go on
    jobs, blocked = preflight_blocked(build_jobs(parse_only(args.only)), preflight)
    for job in blocked:
        log.warning("%s/%s/%s needs a download: run --preflight (with network) first; marked not-preflighted",
                    job.tier, job.slot, job.unit)
        append_unit_record(args.out, {"model": composite_key(job.tier, job.slot, job.unit), "tier": job.tier,
                                      "slot": job.slot, "unit": job.unit, "state": "not-preflighted"})
    for job in jobs:
        run_job(args, job, args.out)
    write_report(args.out, args.photos, manifest, env)
    log.info("report written to %s", args.out)


def _sha256_file(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def build_parser():
    p = argparse.ArgumentParser(description="Model-candidate A/B harness (wave 1).",
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--out", help="run directory (REQUIRED except with --dry-run); the stable resume key")
    p.add_argument("--photos", default=DEFAULT_PHOTOS, help="folder of top-level *.jpg (default: %(default)s)")
    p.add_argument("--dry-run", action="store_true", help="print the tier x slot x candidate matrix; no model, no writes")
    p.add_argument("--preflight", action="store_true", help="environment checks (+ model cards unless --no-network)")
    p.add_argument("--no-network", action="store_true", help="with --preflight: skip the model-card fetches")
    p.add_argument("--resume", action="store_true", help="score only what the SAME --out is missing")
    p.add_argument("--no-retry-failed", action="store_true", help="with --resume: keep failed/oom/timeout rows as done")
    p.add_argument("--only", help="filter, e.g. tier=cpu,slot=quality,unit=qrealign_mini")
    p.add_argument("--limit", type=int, help="first N sorted photos (smoke only, flagged in the report)")
    p.add_argument("--cap-gib", type=float, default=11.7, help="VRAM cap of the 12gb tier (default: %(default)s)")
    p.add_argument("--max-minutes-per-candidate", type=float, default=MAX_MINUTES_PER_CANDIDATE)
    p.add_argument("--cap-selftest", type=float, metavar="ALLOC_GIB",
                   help="apply a 3 GiB cap and try this allocation (GPU; Step 4 verify)")
    p.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    p.add_argument("--tier", choices=sorted(TIERS), help=argparse.SUPPRESS)
    p.add_argument("--slot", help=argparse.SUPPRESS)
    p.add_argument("--model", choices=sorted(UNITS), help=argparse.SUPPRESS)
    return p


def parse_args(argv=None):
    p = build_parser()
    args = p.parse_args(argv)
    if not (args.dry_run or args.cap_selftest is not None) and not args.out:
        p.error("--out is required")
    if args.worker and not (args.tier and args.model):
        p.error("--worker needs --tier and --model")
    return args


def main(argv=None):
    args = parse_args(argv)
    if args.cap_selftest is not None:
        cap_selftest(3.0, args.cap_selftest)
        return 0
    if args.dry_run:
        pin_licensing()
        print_matrix()
        return 0
    if args.worker:
        # the 12gb cap is a parent option handed down through the tier table
        TIERS["12gb"] = dataclasses.replace(TIERS["12gb"], cap_gib=args.cap_gib)
        return run_worker(args)
    if args.preflight:
        os.makedirs(args.out, exist_ok=True)
        problems, facts = run_preflight(args, network=not args.no_network)
        with open(os.path.join(args.out, "preflight.json"), "w") as f:
            json.dump(facts, f, indent=2)
        for problem in problems:
            print("PROBLEM:", problem)
        return 1 if problems else 0
    TIERS["12gb"] = dataclasses.replace(TIERS["12gb"], cap_gib=args.cap_gib)
    run_all(args)
    return 0


if __name__ == "__main__":
    sys.exit(main())
