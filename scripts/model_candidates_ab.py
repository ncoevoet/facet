#!/usr/bin/env python
"""Model-candidate A/B harness for the CPU / 8 GB / 12 GB / 16 GB tiers (issue #394).

Runs the PRODUCTION code path of each tier's current models (baseline) and of the wave-1
candidates over the reference photo set of ``testdb/`` (``--set-dir``), then writes
``results.json``, ``report.md`` and one ``review_<tier>.html`` per tier into ``--out``.
The review pages hold resized copies of the photos: keep them local, share ``report.md``.

Nothing ships from here: no profile, threshold, registry or schema is changed, and no
library database is opened. A verdict is ``ADVANCE`` / ``HOLD`` / ``REJECT`` and means
"no large regression found + fits + cost OK": agreement is sameness, not quality.

Each (tier, unit) runs in a fresh worker subprocess so a crash, an OOM or unload residue
costs one candidate, never the run. Every scored photo is appended to
``results.partial.jsonl`` at once; ``--resume`` of the SAME ``--out`` scores only what is
missing (failed rows are retried unless ``--no-retry-failed``). An ``--out`` with files in it is
refused without ``--resume``. Workers run offline: a unit whose weights are not cached is not run.

Examples::

    python testdb/make_reference_set.py --out <set_dir>
    # The tier x slot x candidate matrix and the missing weights (no model, no writes)
    python scripts/model_candidates_ab.py --dry-run
    # Smoke run, then the full run with timing repeats
    python scripts/model_candidates_ab.py --set-dir <set_dir> --out <smoke_dir> --limit 12
    python scripts/model_candidates_ab.py --set-dir <set_dir> --out <run_dir> --timing-repeats 3
"""

from __future__ import annotations

import argparse
import dataclasses
import functools
import hashlib
import html
import json
import logging
import math
import os
import re
import subprocess
import sys
import threading
import time
import types
from collections import Counter
from pathlib import Path

import numpy as np

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _ROOT)
sys.path.insert(0, os.path.join(_ROOT, "testdb"))

import reference_common as rc  # noqa: E402
from check_reference import (  # noqa: E402
    GOLDEN_DIR,
    NONDETERMINISTIC_FORMATS,
    TOLERANCES_DIR,
    SetupError,
    Tolerances,
    _file_hash,
    _lib_versions as lib_versions,
    hf_cache_dir,
    iou as bbox_iou,
    jaccard,
    photo_root,
    require_lock,
)
from optimization.eval_common import (  # noqa: E402
    append_partial,
    bootstrap_ci,
    correlate,
    done_keys,
    filter_todo,
    load_partial_records,
    partial_path,
)

logging.basicConfig(format="%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S", level=logging.INFO)
log = logging.getLogger("model-candidates-ab")

DEFAULT_CONFIG = os.path.join(_ROOT, "config", "scoring_config.default.json")
PYPROJECT = os.path.join(_ROOT, "pyproject.toml")
HARNESS_PATH = os.path.abspath(__file__)
PROD_DB_NAME = "photo_scores_pro.db"

GIB = 1024 ** 3
SEED = 42
N_BOOT = 2000
MIN_SCORED_PCT = 96               # winner rule 1
CUDA_PASS_MARGIN_GB = 1.3         # == ModelManager._CUDA_PASS_MARGIN_GB (a test pins it)
ATTEMPT_MARGIN_GB = 0.5           # matrix rule: run when estimate <= capacity + margin
CPU_RAM_BUDGET_GIB = 8.0
LOAD_WINDOW_S = 5.0                 # one reading of the machine's load covers this long
LAST_WINDOW_MIN_S = 1.0             # the unfinished window a unit ends in is read from this length on
CONTEXT_ALLOWANCE_GIB = 0.6       # NVML peak bound beyond the cap; calibrate on the first smoke
WARMUP_IMAGES = 2
FULL_CARD_GIB = 16.0               # the physical card: a tier at this size is uncapped
MAX_MINUTES_PER_CANDIDATE = 720    # a guard against a hang, not a budget
TIMING_SUBSET = 32
FEW_PHOTOS = 8                    # a 'timing' candidate (CPU): one warm-up batch of 4, then 4 timed photos
SMOKE_BELOW = 40                  # a limited run with a smaller tier than this is a smoke run
CAPTION_PHOTOS = 4                # the first photos of a captioning unit also get a caption (untimed)
CAPTION_PROMPT = "Describe this photo in one concise sentence."          # facet.py's caption prompt
CAPTION_UNITS = ("qwen3_5_2b", "minicpm_v4_7_1b", "minicpm_v4_7_1b_s9")
# Above any of these, another program was busy and the timing is not trusted.
LOAD_LIMITS = {"gpu_util_pct": 10, "vram_over_first_gib": 0.5, "cpu_pct": 15}

JACCARD_MIN = 0.30
EMPTY_TAGS_MAX_PCT = 2
BBOX_AGREE_MIN = 0.90
MASK_IOU_MIN = 0.85
BBOX_IOU_MATCH = 0.5
COST_LIMITS = {"quality": 3.0, "tagging": 2.0, "saliency": 4.0}
COMMON_GRID = 1024
# Per-case flags: they ask for a look and never change a verdict.
CASE_MIN_PHOTOS = 3
CASE_SHIFT_POINTS = 20.0
# Against the 2B (12gb/16gb) the 0.8B asks "how much faster, for what loss", which no pass rule answers: no
# ADVANCE or HOLD there, and only after the run itself (failures, fit, baseline coverage) has passed.
FASTER_VERDICT = "for a human decision"
TIMING_VERDICT = "timing only"
SUBJECT_SCORES = ("subject_sharpness", "subject_prominence", "subject_placement", "bg_separation")
SCORE_MOVED = 0.5                 # points on the 0-10 scale: a change a user would see
COST_NOT_JUDGED = "cost not judged (timing not trusted)"

RAW_FORMATS = ("cr2", "cr3", "nef", "arw", "raf", "rw2", "orf", "pef", "dng")
HEIC_FORMATS = ("heic", "hif", "HIF")
GOLDEN_FOR_TIER = {"cpu": "legacy", "8gb": "8gb", "12gb": "16gb", "16gb": "16gb"}
PARITY_SIGNALS = {"aesthetic": "aesthetic", "aesthetic_iaa": "aesthetic_iaa", "liqe_score": "liqe_score"}

SHARED_PARTS = ("set", "tier", "config", "code", "libs")
NO_SHARED_PHOTOS = "no photo timed on both sides"
NOT_COMPARED = ("version-mismatch", "other-settings")   # results of two different setups
STATES_RETRIED = ("failed", "oom", "timeout")
OOM_PATTERNS = ("oom on batch of", "oom on single image", "saliency batch reduced to",
                "out of memory", "out-of-memory", "tried to allocate", "cuda error")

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
TIER_ORDER = ("16gb", "12gb", "8gb", "cpu")      # run order: largest tier first
SLOT_ORDER = ("quality", "saliency", "tagging")


@dataclasses.dataclass(frozen=True)
class Unit:
    """One loader / worker: the smallest thing that is loaded, timed and measured."""
    id: str
    slot: str               # quality | tagging | saliency
    label: str
    licence_id: str
    family: str             # the cost multiplier only means something within one


UNITS = {u.id: u for u in (
    Unit("clip_mlp", "quality", "CLIP-MLP aesthetic (ViT-L-14)", "clip_mlp_head", "clip-head"),
    Unit("topiq", "quality", "TOPIQ", "topiq", "pyiqa"),
    Unit("topiq_iaa", "quality", "TOPIQ IAA", "topiq_iaa", "pyiqa"),
    Unit("liqe", "quality", "LIQE", "liqe", "pyiqa"),
    Unit("qrealign_mini", "quality", "Q-ReAlign Mini", "qrealign_native", "qrealign"),
    Unit("qrealign_lite", "quality", "Q-ReAlign Lite", "qrealign_native", "qrealign"),
    Unit("clip_sim", "tagging", "CLIP similarity", "clip", "clip-similarity"),
    Unit("qwen3_5_2b", "tagging", "Qwen3.5-2B", "qwen3_5_2b", "vlm"),
    Unit("qwen3_5_0_8b", "tagging", "Qwen3.5-0.8B", "qwen3_5_0_8b", "vlm"),
    Unit("qwen3_5_4b", "tagging", "Qwen3.5-4B", "qwen3_5_4b", "vlm"),
    Unit("minicpm_v4_7_1b", "tagging", "MiniCPM-V 4.7-1B, 1 slice", "minicpm_v4_7_1b", "vlm"),
    Unit("minicpm_v4_7_1b_s9", "tagging", "MiniCPM-V 4.7-1B, 9 slices (default)", "minicpm_v4_7_1b", "vlm"),
    Unit("birefnet_dynamic", "saliency", "BiRefNet_dynamic 1024", "birefnet", "birefnet"),
    Unit("birefnet_hr", "saliency", "BiRefNet_HR 2048", "birefnet_hr", "birefnet"),
    Unit("birefnet_dynamic_512", "saliency", "BiRefNet_dynamic 512", "birefnet", "birefnet"),
    Unit("birefnet_lite", "saliency", "BiRefNet_lite 1024", "birefnet_lite", "birefnet"),
    Unit("birefnet_v2_lite", "saliency", "BiRefNet-V2 lite DIS5K 1024", "birefnet_v2_lite", "birefnet"),
    Unit("birefnet_v2_hrsod", "saliency", "BiRefNet-V2 HRSOD 1024", "birefnet_v2_hrsod", "birefnet"),
)}

# Harness-local licence entries for components the registry does not know, hand-written from the model card:
# nothing reads the card, so re-read it when changing a pinned revision.
# Keys must stay disjoint from licensing.COMPONENTS (a test pins it).
LOCAL_LICENCES = {
    "qwen3_5_0_8b": {"commercial": "yes", "code": "Apache-2.0", "weights": "Apache-2.0"},
    "birefnet_hr": {"commercial": "yes", "code": "MIT", "weights": "MIT"},
    # no LICENSE file in the weight repository: the licence is the model card's
    "minicpm_v4_7_1b": {"commercial": "yes", "code": "Apache-2.0 (transformers)", "weights": "Apache-2.0",
                        "url": "https://huggingface.co/openbmb/MiniCPM-V-4.7-1B"},
    "birefnet_lite": {"commercial": "yes", "code": "MIT", "weights": "MIT",
                      "url": "https://huggingface.co/ZhengPeng7/BiRefNet_lite"},
    # The DINOv3 License allows commercial use but is not open source: it bars military, nuclear, espionage
    # and weapons use and must travel with the weights. Training data has its own terms (DIS5K:
    # non-commercial research; HRSOD: not stated).
    "birefnet_v2_lite": {"commercial": "unclear", "code": "MIT", "weights": "MIT + DINOv3 License",
                         "url": "https://huggingface.co/ZhengPeng7/BiRefNet-V2_lite-DIS5K/blob/main/LICENSE-DINOv3.md"},
    "birefnet_v2_hrsod": {"commercial": "unclear", "code": "MIT", "weights": "MIT + DINOv3 License",
                          "url": "https://huggingface.co/ZhengPeng7/BiRefNet-V2-HRSOD/blob/main/LICENSE-DINOv3.md"},
}

# The candidate checkpoints Facet does not ship: the worker loads exactly this revision from the local cache.
# Q-ReAlign and Qwen3.5-4B load as in production (the cached main revision, which the report names).
PINNED_REVISIONS = {"qwen3_5_0_8b": ("Qwen/Qwen3.5-0.8B", "2fc06364"),
                    "birefnet_hr": ("ZhengPeng7/BiRefNet_HR", "076862d2"),
                    "minicpm_v4_7_1b": ("openbmb/MiniCPM-V-4.7-1B", "ad9bf379"),
                    "minicpm_v4_7_1b_s9": ("openbmb/MiniCPM-V-4.7-1B", "ad9bf379"),
                    "birefnet_dynamic_512": ("ZhengPeng7/BiRefNet_dynamic", "78e1ef2c"),
                    "birefnet_lite": ("ZhengPeng7/BiRefNet_lite", "2ae66b9b"),
                    "birefnet_v2_lite": ("ZhengPeng7/BiRefNet-V2_lite-DIS5K", "d7cd1a56"),
                    "birefnet_v2_hrsod": ("ZhengPeng7/BiRefNet-V2-HRSOD", "1fbdef2f")}
MINICPM_SLICES = {"minicpm_v4_7_1b": 1, "minicpm_v4_7_1b_s9": None}      # None: the checkpoint's own (9)
# Input side of the saliency units built outside the production loader. V2 resizes to its own 1024 inside.
SALIENCY_RESOLUTION = {"birefnet_hr": 2048, "birefnet_dynamic_512": 512, "birefnet_lite": 1024,
                       "birefnet_v2_lite": 1024, "birefnet_v2_hrsod": 1024}
# The precision each model card recommends on a GPU (the CPU stays float32). ``SaliencyScorer.load`` keeps the
# precision transformers loads, float32 for these three, so the harness casts the loaded model; production
# would need the same cast in that method.
SALIENCY_PRECISION = {"birefnet_lite": "float16", "birefnet_v2_lite": "bfloat16", "birefnet_v2_hrsod": "bfloat16"}
CLIP_L14_REPO = "laion/CLIP-ViT-L-14-laion2B-s32B-b82K"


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
    role: str = "candidate"  # 'faster' is decided by a human and never wins; 'timing' scores FEW_PHOTOS only


# Estimates are planner figures (MODEL_VRAM_REQUIREMENTS / QREALIGN_LITE_*), a test pins
# the Lite and Mini ones; every other figure is a spec estimate (the run records the real peaks).
CANDIDATES = (
    Candidate("qrealign_mini", ("cpu", "8gb", "12gb", "16gb"), 3.0, 5.0),
    Candidate("qrealign_lite", ("cpu", "8gb", "12gb", "16gb"), 10.0, 18.0),
    Candidate("qwen3_5_0_8b", ("cpu", "8gb"), 2.0, 3.5),
    Candidate("qwen3_5_0_8b", ("12gb", "16gb"), 2.0, 3.5, role="faster"),
    Candidate("qwen3_5_4b", ("12gb", "16gb"), 10.0, 8.0),
    Candidate("birefnet_hr", ("cpu", "8gb", "12gb", "16gb"), 10.5, 11.6),
    *(Candidate(unit, ("cpu",), 4.0, 7.5, role="timing") for unit in MINICPM_SLICES),
    *(Candidate(unit, ("8gb",), 4.0, 7.5) for unit in MINICPM_SLICES),
    *(Candidate(unit, ("12gb", "16gb"), 4.0, 7.5, role="faster") for unit in MINICPM_SLICES),
    # VRAM: the NVML peak measured at one photo a pass in the precision of SALIENCY_PRECISION, rounded up.
    Candidate("birefnet_v2_lite", ("cpu", "8gb", "12gb", "16gb"), 2.5, 5.5),
    Candidate("birefnet_lite", ("cpu", "8gb"), 2.0, 5.0),
    Candidate("birefnet_v2_hrsod", ("16gb",), 3.0, 8.0),       # 24gb runs the same saliency model: no own tier
    Candidate("birefnet_dynamic_512", ("cpu",), 2.0, 4.0),
)

BASELINES = {
    "cpu": {"quality": ("clip_mlp", "topiq_iaa", "liqe"), "tagging": ("clip_sim",),
            "saliency": ("birefnet_dynamic",)},
    "8gb": {"quality": ("clip_mlp", "topiq_iaa", "liqe"), "tagging": ("clip_sim",),
            "saliency": ("birefnet_dynamic",)},
    "12gb": {"quality": ("topiq", "topiq_iaa", "liqe"), "tagging": ("qwen3_5_2b",),
             "saliency": ("birefnet_dynamic",)},
    "16gb": {"quality": ("topiq", "topiq_iaa", "liqe"), "tagging": ("qwen3_5_2b",),
             "saliency": ("birefnet_dynamic",)},
}
# The signals each pyiqa unit fills from its one score.
PYIQA_SIGNALS = {
    "topiq": ("aesthetic", "quality_score"),
    "topiq_iaa": ("aesthetic_iaa",),
    "liqe": ("liqe_score",),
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
    role: str               # baseline | candidate | faster | timing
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

def check_transformers_version(version, pyproject=PYPROJECT):
    """True when ``version`` is inside the range pyproject.toml declares."""
    from packaging.specifiers import SpecifierSet
    with open(pyproject, encoding="utf-8") as f:
        spec = re.search(r'"transformers([<>=!~][^"]*)"', f.read()).group(1)
    return version in SpecifierSet(spec)


def refuse_prod_db(path):
    """Raise for the production library DB under any spelling (either separator, any case)."""
    if str(path).replace("\\", "/").rstrip("/").rsplit("/", 1)[-1].lower() == PROD_DB_NAME:
        raise ValueError(f"refusing to open the production DB {PROD_DB_NAME!r} (read-only harness)")
    return path


def version_key(unit_rec):
    """The versions that make two units comparable, or None for a record without them."""
    libs = (unit_rec or {}).get("libs")
    return None if libs is None else (libs.get("torch"), libs.get("transformers"))


def snapshot_dir(repo, revision=None):
    """The cached snapshot of ``repo`` at ``revision`` (a prefix; default: main), or None."""
    root = hf_cache_dir() / ("models--" + repo.replace("/", "--"))
    if revision is None:
        ref = root / "refs" / "main"
        if not ref.is_file():
            return None
        revision = ref.read_text().strip()
    hits = sorted((root / "snapshots").glob(revision + "*"))
    return str(hits[0]) if hits else None


def pinned_path(unit_id):
    repo, revision = PINNED_REVISIONS[unit_id]
    path = snapshot_dir(repo, revision)
    if path is None:
        raise RuntimeError(f"{repo} at revision {revision} is not in the local cache")
    return path


@functools.lru_cache(maxsize=1)
def _model_settings():
    return build_tier_config("16gb").get_model_config()


def weight_files(unit_id):
    """The weight files a unit loads offline; None when one is missing."""
    from models.weights import pretrained_model_path
    torch_hub = Path(os.environ.get("TORCH_HOME") or Path.home() / ".cache" / "torch") / "hub"

    def repo_files(repo, revision=None):
        snap = snapshot_dir(repo, revision)
        if snap is None:
            return []
        found = [p for p in Path(snap).iterdir()
                 if p.suffix in (".safetensors", ".bin", ".pt", ".pth") and p.is_file()]
        index = Path(snap) / "model.safetensors.index.json"
        if not index.is_file() and not any(p.suffix == ".safetensors" for p in found):
            index = Path(snap) / "pytorch_model.bin.index.json"
        if index.is_file():
            try:
                shards = set(json.loads(index.read_text(encoding="utf-8"))["weight_map"].values())
                if not shards or not all((Path(snap) / shard).is_file() for shard in shards):
                    return []
            except (ValueError, KeyError, TypeError, AttributeError):       # a malformed index
                return []
        return found

    def files(*paths):
        return list(paths) if all(p.is_file() for p in paths) else []

    if unit_id in PINNED_REVISIONS:
        groups = [repo_files(*PINNED_REVISIONS[unit_id])]
    elif unit_id == "clip_sim":            # reuses the scan's embedding model
        groups = [repo_files(CLIP_L14_REPO)]
    elif unit_id == "clip_mlp":
        groups = [repo_files(CLIP_L14_REPO),
                  files(Path(pretrained_model_path("aesthetic_predictor_weights.pth")))]
    elif unit_id == "topiq":
        groups = [files(torch_hub / "pyiqa" / "cfanet_nr_koniq_res50-9a73138b.pth")]
    elif unit_id == "topiq_iaa":
        groups = [files(torch_hub / "pyiqa" / "cfanet_iaa_ava_swin-393b41b4.pth")]
    elif unit_id == "liqe":
        groups = [files(torch_hub / "pyiqa" / "liqe_koniq.pt", torch_hub / "pyiqa" / "liqe_text_feat.pt")]
    elif unit_id in ("qrealign_mini", "qrealign_lite"):
        from models.qrealign_native import MODELS
        groups = [repo_files(MODELS[unit_id.rsplit("_", 1)[1]])]
    elif unit_id in ("qwen3_5_2b", "qwen3_5_4b"):
        groups = [repo_files(_model_settings()[unit_id]["model_path"])]
    else:                                  # birefnet_dynamic
        groups = [repo_files(_model_settings()["saliency"]["model"])]
    return [p for group in groups for p in group] if all(groups) else None


def weight_bytes(unit_id):
    """Size on disk of a unit's weight files; None when one is missing (never 0)."""
    files = weight_files(unit_id)
    return None if files is None else sum(p.stat().st_size for p in files)


def weight_sources(unit_id):
    """What a unit loads: ``repo @ commit`` per HF snapshot, the file name otherwise."""
    out = set()
    for f in weight_files(unit_id) or ():
        if f.parent.parent.name == "snapshots":
            out.add(f"{f.parents[2].name[len('models--'):].replace('--', '/')} @ {f.parent.name[:8]}")
        else:
            out.add(f.name)
    return sorted(out)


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


CROSS_FAMILY = "not-applied:cross-family"


def cost_rule(candidate_unit, baseline_unit):
    """``'applied'`` for a same-family pair, ``CROSS_FAMILY`` otherwise (the multiplier means nothing there)."""
    return "applied" if UNITS[candidate_unit].family == UNITS[baseline_unit].family else CROSS_FAMILY


def merge_unit_records(prev, new):
    """A resumed unit's record: the new run wins state / errors, peaks take the max, OOM events sum.

    Rules 1-2 must judge the whole history of the unit, not only its last (usually tiny) run.
    """
    if not prev:
        return dict(new)
    out = {**prev, **new}
    out["load_readings"] = (prev.get("load_readings") or []) + (new.get("load_readings") or [])
    for key in ("nvml_peak_gib", "rss_peak_gib", "max_reserved_gib"):
        vals = [r[key] for r in (prev, new) if r.get(key) is not None]
        out[key] = max(vals) if vals else None
    out["oom_events"] = (prev.get("oom_events") or 0) + (new.get("oom_events") or 0)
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


def worker_env(base, tier):
    """Environment of a worker: the tier's device, never ``FACET_VRAM_PROFILE``."""
    env = dict(base)
    env.pop("FACET_VRAM_PROFILE", None)
    env["FACET_DEVICE"] = tier.device
    if tier.device == "cpu":
        env["CUDA_VISIBLE_DEVICES"] = ""
    env["PYTHONUTF8"] = "1"
    env["HF_HUB_OFFLINE"] = "1"            # the preflight saw every weight: nothing is fetched during a run
    return env


# --------------------------------------------------------------------------
# Pure core: metrics
# --------------------------------------------------------------------------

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
        "outside_vocab_base": sum(map(len, base_lists)) - sum(map(len, base)),
        "outside_vocab_cand": sum(map(len, cand_lists)) - sum(map(len, cand)),
        "outside_share_base": _outside_share(base_lists, base),
        "outside_share_cand": _outside_share(cand_lists, cand),
    }


def _outside_share(lists, kept):
    total = sum(map(len, lists))
    return (total - sum(map(len, kept))) / total if total else None


def _binary_on_grid(mask, grid=COMMON_GRID):
    arr = np.asarray(mask)
    h, w = arr.shape[:2]
    rows = np.arange(grid) * h // grid
    cols = np.arange(grid) * w // grid
    return arr[np.ix_(rows, cols)] > 127


def packed_iou(a, b):
    """IoU of two bit-packed masks of one grid (``mask_summary``); empty vs empty is 1.0."""
    union = int(np.unpackbits(a | b).sum())
    return 1.0 if union == 0 else int(np.unpackbits(a & b).sum()) / union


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


def _is_timed(record):
    """A latency that counts: a scored photo after the warm-up."""
    return record.get("latency_s") is not None and not record.get("warmup") and record.get("state", "ok") == "ok"


def latency_stats(records):
    """Median / p95 s per image over non-warm-up records, plus the warm-up count."""
    times = [r["latency_s"] for r in records if _is_timed(r)]
    without = [r["latency_s"] - r["encoder_s"] for r in records if r.get("encoder_s") is not None and _is_timed(r)]
    return {
        "median_s": float(np.median(times)) if times else None,
        "median_without_encoder_s": float(np.median(without)) if without else None,
        "p95_s": float(np.percentile(times, 95)) if times else None,
        "n_timed": len(times),
        "n_warmup": sum(1 for r in records if r.get("warmup")),
    }


# --------------------------------------------------------------------------
# Pure core: winner rule
# --------------------------------------------------------------------------

def fits_budget(tier, max_reserved_gib, nvml_peak_gib, rss_peak_gib):
    """Rule 2. CUDA: reserved <= pass capacity and NVML peak within cap + context allowance."""
    # torch's reserved memory includes the allocator's cache, so it reads above what the model holds.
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
        bad = hi < JACCARD_MIN \
            or facts.get("empty_tag_photos", 0) * 100 > EMPTY_TAGS_MAX_PCT * facts.get("n_compared", 0)
        return ["low-overlap"] if bad else []
    if slot == "saliency":
        bbox_hi, iou_hi = facts.get("bbox_ci_hi"), facts.get("mask_iou_ci_hi")
        if bbox_hi is None or iou_hi is None:
            return ["no-metric"]
        return ["subjects-differ"] if bbox_hi < BBOX_AGREE_MIN or iou_hi < MASK_IOU_MIN else []
    raise ValueError(f"no verdict rule for slot {slot!r}")


def verdict(slot, facts):
    """Winner rule 1-5 -> ``{'verdict': ADVANCE|HOLD|REJECT|SKIPPED, 'reasons': [...]}``."""
    state = facts["state"]
    if state.startswith("skipped") or state in ("not-preflighted", "not-run"):
        return {"verdict": "SKIPPED", "reasons": [state]}
    # Rule 1: it ran, enough photos are usable, no offload, no time-guard stop.
    if state.startswith("failed"):
        return {"verdict": "REJECT", "reasons": [state]}
    if state.startswith("partial") or facts.get("timed_out"):
        return {"verdict": "REJECT", "reasons": [f"timeout ({state})"]}
    if facts.get("offload"):
        return {"verdict": "REJECT", "reasons": ["offload"]}
    if facts.get("n_failed", 0) * 100 > (100 - MIN_SCORED_PCT) * facts.get("n_total", 0):
        return {"verdict": "REJECT", "reasons": [f"too-many-failed ({facts['n_failed']})"]}
    # Rule 2: fits.
    if not facts.get("fits", False):
        return {"verdict": "REJECT", "reasons": ["over-budget"]}
    # Nothing is compared on a partial baseline: the photos every baseline unit and the candidate scored.
    n_total = facts.get("n_total", 0)
    n_common = facts.get("n_common", n_total)
    if n_common * 100 < MIN_SCORED_PCT * n_total:
        n_base = facts.get("n_base", n_common)
        why = f"baseline-incomplete ({n_base}/{n_total})" if n_base * 100 < MIN_SCORED_PCT * n_total \
            else f"too-few-common-photos ({n_common}/{n_total})"       # both sides pass, on different photos
        return {"verdict": "SKIPPED", "reasons": [why]}
    if facts.get("faster"):
        return {"verdict": FASTER_VERDICT, "reasons": []}
    holds, notes = _not_worse(slot, facts), []                       # rule 3
    ratio, limit = facts.get("cost_ratio"), COST_LIMITS[slot]        # rule 4
    if facts.get("cost_rule") != CROSS_FAMILY:                       # cross-family: a human judges the cost
        if facts.get("timing_untrusted"):
            notes.append(COST_NOT_JUDGED)
        elif ratio is None or ratio > limit:
            holds.append("slow")
    if facts.get("oom_events", 0) > 0:
        holds.append("needs-oom-fallback")
    return {"verdict": "HOLD" if holds else "ADVANCE", "reasons": holds + notes}


def pick_winner(rows, baseline_commercial):
    """Rule 6. ``rows``: dicts with id, verdict, commercial, diff, diff_ci for one (tier, slot).

    The best point estimate among the ADVANCE rows; a permissive row whose CI overlaps its CI is a
    tie and wins. A row with an unclear licence never wins.
    """
    advance = sorted((r for r in rows if r["verdict"] == "ADVANCE" and r["commercial"] != "unclear"),
                     key=lambda r: -r["diff"])
    if not advance:
        return None

    leader = advance[0]
    winner = next((r for r in advance if r["commercial"] == "yes" and r["diff_ci"][1] >= leader["diff_ci"][0]),
                  leader)
    flag = baseline_commercial != "yes" and winner["commercial"] == "yes"
    return {"id": winner["id"], "commercial_mode_replacement_candidate": flag}


# --------------------------------------------------------------------------
# Resume / manifest helpers
# --------------------------------------------------------------------------

def resume_done_keys(records, retry_failed=True):
    """``done_keys`` over the records a ``--resume`` keeps: a photo whose last line is failed/oom/timeout is retried."""
    if retry_failed:
        last = {(r.get("model"), r.get("path")): r for r in records}
        records = [r for r in last.values() if r.get("state") not in STATES_RETRIED]
    return done_keys(records)


def photos_to_score(records, covered, key, names, retry_failed=True):
    """The photos of ``names`` a unit still has to score, when its first ``covered`` lines stand."""
    mine = [r for r in records if r.get("model") == key][:covered]
    return filter_todo([(n, 0) for n in names], key, resume_done_keys(mine, retry_failed))


def last_records(records, names):
    """{composite: {name: last record}}, ignoring photos that are not in the manifest."""
    keep = set(names)
    out = {}
    for rec in records:
        if rec.get("path") in keep:
            out.setdefault(rec.get("model"), {})[rec["path"]] = rec
    return out


def sample_ids(photos, n, groups):
    """``n`` ids spread over case groups then formats; with n >= 12, at least one RAW and one HEIC."""
    pool = sorted(photos, key=lambda p: p["id"])
    if n >= len(pool):
        return [p["id"] for p in photos]
    chosen, group_n, format_n = set(), Counter(), Counter()

    def rank(p):
        return (min((group_n[groups[c]] for c in p["cases"]), default=len(pool)), format_n[p["format"]],
                p["format"] in NONDETERMINISTIC_FORMATS, p["id"])

    def take(p):
        chosen.add(p["id"])
        pool.remove(p)
        group_n.update({groups[c] for c in p["cases"]})
        format_n[p["format"]] += 1

    if n >= 12:
        for formats in (RAW_FORMATS, HEIC_FORMATS):
            hits = [p for p in pool if p["format"] in formats]
            if hits:
                take(min(hits, key=rank))
    while len(chosen) < n:
        take(min(pool, key=rank))
    return [p["id"] for p in photos if p["id"] in chosen]


def one_per_case(photos):
    """Ids covering every filled case with one photo each (photos shared between cases count once)."""
    picked = set()
    for case in sorted({c for p in photos for c in p["cases"]}):
        members = [p for p in photos if case in p["cases"]]
        if not any(p["id"] in picked for p in members):
            picked.add(min(members, key=lambda p: (p["format"] in NONDETERMINISTIC_FORMATS, p["id"]))["id"])
    return [p["id"] for p in photos if p["id"] in picked]


def load_reference_set(set_dir, limit=None, manifest_path=rc.MANIFEST_PATH):
    """The run manifest: the scored photos of a built reference set (``SetupError`` on a wrong lock)."""
    reference = rc.load_manifest(manifest_path)
    require_lock(set_dir, reference)
    groups = {case_id: case["group"] for case_id, case in reference["cases"].items()}
    photos = [{k: p.get(k) for k in ("id", "path", "format", "cases", "attribution", "licence")}
              for p in reference["photos"] if p.get("scored") is not False]
    n_scored = len(photos)
    if limit:
        keep = set(sample_ids(photos, limit, groups))
        photos = [p for p in photos if p["id"] in keep]
    missing = [p["path"] for p in photos if not (photo_root(set_dir) / p["path"]).is_file()]
    if missing:
        raise SetupError(f"{len(missing)} photo(s) missing under {photo_root(set_dir)}, e.g. {missing[0]}")
    return {"set_dir": str(set_dir), "limit": limit, "n_scored": n_scored, "photos": photos, "cases": groups,
            "cpu_ids": one_per_case(photos), "hash": rc.file_level_digest(reference)}


def tier_ids(manifest, tier_name):
    """The photos a tier scores: the CPU tier takes one per filled case."""
    return manifest["cpu_ids"] if tier_name == "cpu" else [p["id"] for p in manifest["photos"]]


def job_ids(manifest, tier_name, unit_id):
    """The photos one unit scores on a tier: a 'timing' candidate takes ``FEW_PHOTOS`` of the tier's."""
    names = tier_ids(manifest, tier_name)
    if not any(c.unit == unit_id and tier_name in c.tiers and c.role == "timing" for c in CANDIDATES):
        return names
    wanted = set(names)
    return sample_ids([p for p in manifest["photos"] if p["id"] in wanted], FEW_PHOTOS, manifest["cases"])


@functools.lru_cache(maxsize=None)
def code_digest():
    """The harness and the production code its runners can go through."""
    files = [Path(HARNESS_PATH),
             *(path for folder in ("models", "utils", "config") for path in sorted(Path(_ROOT, folder).glob("*.py")))]
    return [_file_hash(path) for path in files]


def unit_fingerprint(manifest, tier, unit_id):
    """Everything that shapes a unit's result, one digest per part: ``--resume`` reuses it only when all agree."""
    parts = {"set": manifest["hash"],
             "photos": job_ids(manifest, tier.name, unit_id),
             "tier": [tier.name, tier.profile, tier.device, tier.cap_gib if tier.capped else None],
             "checkpoint": weight_sources(unit_id),
             "config": _file_hash(Path(DEFAULT_CONFIG)),
             "code": code_digest(),
             "libs": lib_versions(),
             "precision": SALIENCY_PRECISION.get(unit_id) if tier.device == "cuda" else None,
             "batch": runner_class(unit_id).batch_for(unit_id)}
    return {name: hashlib.sha256(json.dumps(value).encode()).hexdigest()[:16] for name, value in parts.items()}


def shared_settings(record):
    """The parts of a unit record's fingerprint that a candidate and its baseline must have in common."""
    fingerprint = record.get("fingerprint") or {}
    return tuple(fingerprint.get(name) for name in SHARED_PARTS)


def changed_parts(record, fingerprint, cached):
    """The parts of ``record``'s fingerprint that differ. Without cached weights the checkpoint cannot be read."""
    old = (record or {}).get("fingerprint") or {}
    return [name for name, value in fingerprint.items()
            if old.get(name) != value and (cached or name != "checkpoint")]


def resume_action(prev, resume, cached, same):
    """What a run does with a unit, given its earlier record.

    ``mark``: record it as not-preflighted. ``keep``: its weights are gone, its results stand.
    ``rerun``: its results were made with other options, drop them. ``resume``: score what is missing.
    """
    has_results = resume and prev is not None and prev["state"] != "not-preflighted"
    if not cached:
        return "keep" if has_results and same else "mark"
    return "rerun" if has_results and not same else "resume"


def check_manifest(run_dir, manifest, resume):
    """Persist the manifest; on ``--resume`` a different photo set aborts with a clear error."""
    path = os.path.join(run_dir, "manifest.json")
    if resume and os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            old = json.load(f)
        same = old.get("hash") == manifest["hash"] \
            and [p["id"] for p in old.get("photos", [])] == [p["id"] for p in manifest["photos"]]
        if not same:
            raise SystemExit(f"--resume refused: the photo set differs from the one this run directory "
                             f"was started with ({path}). Use a new --out.")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)


def read_manifest(run_dir):
    with open(os.path.join(run_dir, "manifest.json"), encoding="utf-8") as f:
        return json.load(f)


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
                if s == slot:
                    jobs.append(Job(tier_name, slot, unit, row.role))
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
    baseline and a validating build can write the file. ``FACET_VRAM_PROFILE`` is not consulted:
    the profile is written into ``models.vram_profile`` instead.
    """
    from config.scoring_config import ScoringConfig
    config = ScoringConfig(config_path, validate=False)
    models = config.config.setdefault("models", {})
    profiles = models.setdefault("profiles", {})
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
    "8gb": ("ViT-L-14", False),
    "12gb": ("google/siglip2-so400m-patch16-naflex", False),
    "16gb": ("google/siglip2-so400m-patch16-naflex", False),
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
    """The manager would resolve exactly the tier we think we are measuring."""
    facts = tier_config_facts(config)
    clip_model, qrealign_on = EXPECTED_TIER[profile]
    assert facts["profile"] == profile, facts
    assert facts["clip_model"] == clip_model, facts
    assert facts["qrealign_extended"] is qrealign_on, facts
    assert facts["qrealign_size"] == qrealign_size, facts
    return facts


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
        self.peak_rss = self.start_rss = self._proc.memory_info().rss
        self.others_cpu_pct = None
        self._psutil, self._window = psutil, None

    def read_used(self):
        if self._nvml_dev is None:
            return None
        return int(self._nvml.nvmlDeviceGetMemoryInfo(self._nvml_dev).used)

    def run(self):
        while not self._stop_event.is_set():
            self.sample()
            self.watch_others(time.monotonic())
            self._stop_event.wait(self.interval)
        self.watch_others(time.monotonic(), last=True)      # here: psutil keeps its CPU state per thread

    def tree_cpu_s(self):
        """CPU seconds of this worker and its children so far."""
        total = 0.0
        for proc in (self._proc, *self._proc.children(recursive=True)):
            try:
                times = proc.cpu_times()
            except self._psutil.Error:
                continue
            total += times.user + times.system
        return total

    def watch_others(self, now, last=False):
        """At the end of each window, the share of the machine the other processes took in it; the worst stands.
        ``last``: the unit is over, so a shorter window counts too."""
        if self._window is not None and now - self._window[0] < (LAST_WINDOW_MIN_S if last else LOAD_WINDOW_S):
            return
        total = self._psutil.cpu_percent(interval=None)     # since the previous call of this thread
        own = self.tree_cpu_s()
        if self._window is not None:
            start, own_before = self._window
            mine = 100.0 * max(0.0, own - own_before) / ((now - start) * self._psutil.cpu_count())
            self.others_cpu_pct = max(self.others_cpu_pct or 0.0, total - mine)
        self._window = now, own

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
        return {"nvml_peak_gib": nvml_gib, "rss_peak_gib": self.peak_rss / GIB,
                "rss_start_gib": self.start_rss / GIB, "others_cpu_pct": self.others_cpu_pct}


def read_load(interval=LOAD_WINDOW_S):
    """What else is running, read before a unit loads anything and again after it has unloaded."""
    import psutil
    out = {"cpu_pct": psutil.cpu_percent(interval=interval), "gpu_util_pct": None, "vram_gib": None}
    nvml, device = _nvml_handle()
    if device is not None:
        out["gpu_util_pct"] = nvml.nvmlDeviceGetUtilizationRates(device).gpu
        out["vram_gib"] = nvml.nvmlDeviceGetMemoryInfo(device).used / GIB
    return out


def load_reasons(reading, first_vram_gib, device):
    """Why a timing taken after ``reading`` is not trusted ([] when it is). GPU limits on CUDA only."""
    reasons = []
    if reading["cpu_pct"] > LOAD_LIMITS["cpu_pct"]:
        reasons.append(f"cpu {reading['cpu_pct']:.0f}%")
    if device == "cuda":
        util, vram = reading["gpu_util_pct"], reading["vram_gib"]
        if util is not None and util > LOAD_LIMITS["gpu_util_pct"]:
            reasons.append(f"gpu {util}%")
        if vram is not None and first_vram_gib is not None \
                and vram > first_vram_gib + LOAD_LIMITS["vram_over_first_gib"]:
            reasons.append(f"vram {vram:.1f} GiB")
    return reasons


def apply_cap(cap_gib, sampler):
    """Re-implementation of the #184 recipe, inside the worker only.

    Per-process memory fraction, ``ModelManager.detect_vram`` returning the cap, and
    ``torch.cuda.mem_get_info`` replaced by the cap minus what this worker has added to the card
    (so anything that sizes itself from free VRAM sees the cap, not the physical 16 GiB). ORT
    ``gpu_mem_limit`` is not patched: InsightFace is not run in wave 1.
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

    A result is ``{'ok': bool, 'values': {...}}``; the worker adds timing and state. Only ``run``
    is timed.
    """
    batch_size = 4
    output_kind = "scores"
    encoder_s = 0.0             # of the last runs: the image encoder pass, where a scan makes it anyway

    def __init__(self, tier, unit, device):
        self.tier, self.unit, self.device = tier, unit, device
        self.manager = None
        self.extra = {}

    @classmethod
    def batch_for(cls, unit):
        return cls.batch_size

    def manager_for(self, **overrides):
        from models.model_manager import ModelManager
        config = build_tier_config(self.tier.profile, **overrides)
        assert_tier_config(config, self.tier.profile, overrides.get("qrealign_size", "mini"))
        self.manager = ModelManager(config)
        return self.manager

    def load(self):
        raise NotImplementedError

    def run(self, pils, bounded):
        raise NotImplementedError

    def finish(self, bounded, results):
        """Untimed: what the report needs beyond the production call."""

    def close(self):
        if self.manager is not None:
            self.manager.unload_all()


def scored(signals):
    """A quality result: a missing or NaN score is a failed photo."""
    signals = {name: None if v is None else float(v) for name, v in signals.items()}
    ok = all(v is not None and math.isfinite(v) for v in signals.values())
    return {"ok": ok, "values": {"signals": signals} if ok else {"error": "no score"}}


class PyiqaRunner(Runner):
    batch_size = 8

    def load(self):
        self.scorer = self.manager_for().load_model_only(self.unit)
        if self.scorer is None:
            raise RuntimeError(f"ModelManager returned no scorer for {self.unit}")

    def run(self, pils, bounded):
        return [scored({name: s for name in PYIQA_SIGNALS[self.unit]}) for s in self.scorer.score_batch(bounded)]


class ClipRunner(Runner):
    """CLIP features for tags (clip_sim) or the MLP aesthetic (clip_mlp)."""
    batch_size = 8

    def load(self):
        from utils.tags import get_tag_params
        self.clip = self.manager_for().load_model_only("clip")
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
        _sync(self.device)
        start = time.perf_counter()
        feats = self.features(pils)
        _sync(self.device)
        self.encoder_s += time.perf_counter() - start
        if self.unit == "clip_mlp":
            from models.aesthetic_head import score_aesthetic
            return [scored({"aesthetic": s}) for s in score_aesthetic(self.head, feats)]
        out = []
        for row in feats.cpu().numpy():
            tags = self.tagger.get_tags_from_embedding(row.astype(np.float32).tobytes(),
                                                       self.threshold, self.max_tags)
            out.append({"ok": True, "values": {"tags": list(tags)}})
        return out


class QRealignRunner(Runner):
    """``score_tasks`` per production-bounded image. Timed: the aesthetic call alone, all that
    ``_pass_qrealign`` makes in default mode. The quality task is scored after the clock stops."""
    batch_size = 1

    def load(self):
        # Lite goes through the production loader too: the config's size resolution and licensing.require
        overrides = {"qrealign_size": "lite"} if self.unit == "qrealign_lite" else {}
        self.scorer = self.manager_for(**overrides).load_model_only("qrealign")
        if self.scorer is None:
            raise RuntimeError("Q-ReAlign failed to load")

    def run(self, pils, bounded):
        return [scored({"qrealign_aesthetic": self.scorer.score_tasks(img, ("aesthetic",))["aesthetic"]})
                for img in bounded]

    def finish(self, bounded, results):
        for img, res in zip(bounded, results):
            if not res["ok"]:
                continue
            try:
                quality = self.scorer.score_tasks(img, ("quality",))["quality"]
            except Exception as e:
                log.error("Q-ReAlign quality failed: %s", e)
                res.update(ok=False, values={"error": str(e)[:200]})
                continue
            res.update(scored({**res["values"]["signals"], "qrealign_quality": quality}))


def vlm_settings(config, unit, device="cuda"):
    """The ``VLMTagger`` config dict of a tagging unit (2B / 4B are the shipped blocks, copied)."""
    models = config.get_model_config()
    if unit == "qwen3_5_2b":
        return dict(models["qwen3_5_2b"])
    if unit == "qwen3_5_4b":
        return dict(models["qwen3_5_4b"])
    if unit == "qwen3_5_0_8b" or unit in MINICPM_SLICES:   # no shipped block: the checkpoint and the dtype
        return {"model_path": PINNED_REVISIONS[unit][0], "torch_dtype": "bfloat16" if device == "cuda" else "float32",
                "max_new_tokens": 100, "vlm_batch_size": 4}
    raise KeyError(unit)


def minicpm_tagger(settings, config, max_slice_nums):
    """``VLMTagger`` for MiniCPM-V 4.7: the production prompt, parser, early stop and OOM fallback, with the
    checkpoint's own class, chat template (thinking off) and processor-side batching."""
    from models import vlm_tagger

    class MiniCPMTagger(vlm_tagger.VLMTagger):
        def load(self):
            if self.model is not None:
                return
            vlm_tagger._ensure_imports()
            from transformers import AutoModelForImageTextToText
            path = self.model_config["model_path"]
            self.processor = vlm_tagger.keep_channels_last(vlm_tagger.AutoProcessor.from_pretrained(path))
            self.processor.tokenizer.padding_side = "left"      # as the production batch paths pad
            self.model = AutoModelForImageTextToText.from_pretrained(
                path, dtype=getattr(vlm_tagger.torch, self.model_config["torch_dtype"]), device_map="auto")

        def _inputs(self, images, prompt):
            turns = [[{"role": "user", "content": [{"type": "image", "image": image},
                                                   {"type": "text", "text": prompt}]}] for image in images]
            slices = {} if max_slice_nums is None else {"max_slice_nums": max_slice_nums}
            inputs = self.processor.apply_chat_template(
                turns, tokenize=True, add_generation_prompt=True, return_dict=True, return_tensors="pt",
                padding=True, downsample_mode="16x", enable_thinking=False, **slices)
            return {k: v.to(self.model.device) if hasattr(v, "to") else v for k, v in inputs.items()}

        def _single_image_inputs(self, image, prompt):
            return self._inputs([image], prompt)

        def _tag_sub_batch(self, images, max_tags):
            inputs = self._inputs(images, self._build_prompt())
            prompt_len = inputs["input_ids"].shape[1]
            with vlm_tagger.torch.no_grad():
                out = self.model.generate(**inputs, max_new_tokens=self.model_config["max_new_tokens"], do_sample=False,
                                          **self._tag_stop_kwargs(prompt_len, max_tags))
            return [self._parse_tags(self.processor.decode(row[prompt_len:], skip_special_tokens=True), max_tags)
                    for row in out]

    return MiniCPMTagger(settings, config)


class VlmRunner(Runner):
    output_kind = "vlm_tags"

    def __init__(self, tier, unit, device):
        super().__init__(tier, unit, device)
        self.batch_size = self.batch_for(unit)
        self.captioned = 0

    @classmethod
    def batch_for(cls, unit):
        return 2 if unit == "qwen3_5_4b" else 4

    def load(self):
        from utils.tags import get_tag_params
        if self.unit == "qwen3_5_2b":
            self.tagger = self.manager_for().load_model_only("qwen3_5_tagger")
        elif self.unit == "qwen3_5_4b":
            self.tagger = self.manager_for(tagging_model="qwen3.5-4b").load_model_only("qwen3_5_4b_tagger")
        else:       # no production route: the production tagger class, harness-built settings
            config = build_tier_config(self.tier.profile)
            self.manager = types.SimpleNamespace(config=config, unload_all=lambda: None)
            settings = {**vlm_settings(config, self.unit, self.device), "model_path": pinned_path(self.unit)}
            if self.unit in MINICPM_SLICES:
                self.tagger = minicpm_tagger(settings, config, MINICPM_SLICES[self.unit])
            else:
                from models.vlm_tagger import VLMTagger
                self.tagger = VLMTagger(settings, config)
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
        # an empty list is a valid output with zero tags: it counts as untagged, not as failed
        return [{"ok": t is not None, "values": {} if t is None else {"tags": list(t)}} for t in tags]

    def finish(self, bounded, results):
        """A caption for the first ``CAPTION_PHOTOS`` photos, through the production ``generate``."""
        if self.unit not in CAPTION_UNITS:
            return
        for img, res in zip(bounded, results):
            if self.captioned >= CAPTION_PHOTOS:
                return
            if not res["ok"]:
                continue
            self.captioned += 1
            try:
                res["values"]["caption"] = self.tagger.generate(img, CAPTION_PROMPT, max_new_tokens=100).strip()
            except Exception as e:      # a caption is extra: it never fails the photo
                log.warning("caption failed: %s", e)


class SaliencyRunner(Runner):
    batch_size = 4
    output_kind = "saliency"

    def load(self):
        if self.unit == "birefnet_dynamic":
            self.scorer = self.manager_for().load_model_only("saliency")
        else:
            from models.saliency_scorer import SaliencyScorer
            base = build_tier_config(self.tier.profile).get_model_config()["saliency"]
            self.scorer = SaliencyScorer(device=self.device, model_name=pinned_path(self.unit),
                                         resolution=SALIENCY_RESOLUTION[self.unit],
                                         mask_threshold=base["mask_threshold"],
                                         min_subject_pixels=base["min_subject_pixels"])
            self.scorer.load()
        if self.scorer is None:
            raise RuntimeError("saliency scorer failed to load")
        self.set_precision()

    def set_precision(self):
        """Cast a ``SALIENCY_PRECISION`` model on a GPU and record the precision every unit runs in."""
        import torch
        model = self.scorer.model
        if model is None:  # it runs on OpenVINO (CPU), which leaves no PyTorch model
            self.extra["dtype"] = "openvino"
            return
        if self.device == "cuda" and self.unit in SALIENCY_PRECISION:
            model.to(getattr(torch, SALIENCY_PRECISION[self.unit]))
            torch.cuda.empty_cache()
        self.extra["dtype"] = str(next(model.parameters()).dtype).removeprefix("torch.")

    def run(self, pils, bounded):
        from utils.image_loading import bgr_to_gray, pil_to_bgr
        # ONE inference: score_batch is the production call, a tee keeps the masks it generates
        captured, original = [], self.scorer.iter_mask_batches

        def tee(images, batch_size=None):
            for sub_batch in original(images, batch_size):
                self.extra["forward_batch"] = max(self.extra.get("forward_batch", 0), len(sub_batch))
                captured.extend(sub_batch)      # score_batch empties the sub-batch list as it scores
                yield sub_batch
        self.scorer.iter_mask_batches = tee
        try:
            rebuild = [functools.partial(lambda p: bgr_to_gray(pil_to_bgr(p)), p) for p in pils]
            scores = self.scorer.score_batch(pils, rebuild)
        finally:
            del self.scorer.iter_mask_batches
            if self.extra.get("dtype") == "openvino" and self.scorer.model is not None:
                self.extra["dtype"] = "openvino, then PyTorch"  # it gave up on the way: the times are mixed
        out = []
        for mask, sc in zip(captured + [None] * (len(pils) - len(captured)), scores):
            ok = mask is not None and sc is not None and any(v is not None for v in sc.values())
            out.append({"ok": ok, "mask": mask,
                        "values": {"scores": {k: v for k, v in (sc or {}).items() if k != "subject_bbox"},
                                   "bbox": (sc or {}).get("subject_bbox")}})
        # score_batch swallows a mask error and fails the whole batch: find the one photo
        if len(pils) > 1 and not any(r["ok"] for r in out):
            return [r for p, b in zip(pils, bounded) for r in self.run([p], [b])]
        return out


def runner_class(unit):
    slot = UNITS[unit].slot
    if unit in ("topiq", "topiq_iaa", "liqe"):
        return PyiqaRunner
    if unit in ("clip_mlp", "clip_sim"):
        return ClipRunner
    if unit in ("qrealign_mini", "qrealign_lite"):
        return QRealignRunner
    if slot == "tagging":
        return VlmRunner
    if slot == "saliency":
        return SaliencyRunner
    raise ValueError(f"no runner for unit {unit!r}")


def make_runner(tier, unit, device):
    return runner_class(unit)(tier, unit, device)


def load_batch(files):
    """Production loader + inference bound; ``None`` for an unreadable file."""
    from utils.image_bounds import bound_to_inference_size
    from utils.image_loading import load_image_from_path
    pils, bounded = [], []
    for path in files:
        try:
            pil, _ = load_image_from_path(path)
            small = None if pil is None else bound_to_inference_size(pil)
        except Exception as e:
            log.error("cannot read %s: %s", path, e)
            pil = small = None
        pils.append(pil)
        bounded.append(small)
    return pils, bounded


def run_photos(runner, pils, bounded):
    """``runner.run``; an error on a batch is retried photo by photo, so it costs only its photo."""
    try:
        return runner.run(pils, bounded)
    except Exception as e:
        import licensing
        licensing.reraise_if_refused()
        log.error("inference failed on %d photo(s): %s", len(pils), e)
        if len(pils) == 1:
            return [{"ok": False, "values": {"error": str(e)[:200]}}]
        return [r for p, b in zip(pils, bounded) for r in run_photos(runner, [p], [b])]


def save_mask(run_dir, tier, unit, name, mask):
    from PIL import Image
    folder = os.path.join(run_dir, "masks", tier, unit)
    os.makedirs(folder, exist_ok=True)
    rel = os.path.join("masks", tier, unit, name + ".png")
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


def n_lines(partial, key):
    return sum(r.get("model") == key for r in load_partial_records(partial))


def drop_uncovered(partial, key, covered):
    """Drop ``key``'s lines after the first ``covered``: a worker was killed before its unit record, so their
    peaks, OOMs and load readings are gone. Other lines stay byte for byte; the swap is atomic."""
    if n_lines(partial, key) <= covered:
        return
    kept, seen = [], 0
    with open(partial, "rb") as f:
        for line in f:
            try:
                mine = json.loads(line).get("model") == key
            except ValueError:          # a torn line
                mine = False
            seen += mine
            if not (mine and seen > covered):
                kept.append(line)
    with open(partial + ".tmp", "wb") as f:
        f.writelines(kept)
        f.flush()
        os.fsync(f.fileno())
    for attempt in range(1, 6):
        try:
            return os.replace(partial + ".tmp", partial)
        except PermissionError:         # Windows: a virus scanner may hold the file for a moment
            if attempt == 5:
                raise
            time.sleep(0.2 * attempt)


def run_worker(args):
    """One (tier, unit): load, score the missing photos, append each at once, write the unit record.

    A resume of a finished unit exits before the model is loaded, so its record is never overwritten
    by an empty run; one whose photos are all there but whose record is missing or bad is measured
    again, and so is all of a unit whose fingerprint differs. A partly resumed unit's record is merged with the earlier one (max peaks, summed OOM events): rules 1-2 judge its whole history.
    """
    pin_licensing()
    tier, unit = TIERS[args.tier], UNITS[args.model]
    run_dir = args.out
    manifest = read_manifest(run_dir)
    names = job_ids(manifest, tier.name, unit.id)
    files = {p["id"]: str(photo_root(manifest["set_dir"]) / p["path"]) for p in manifest["photos"]}
    key = composite_key(tier.name, unit.slot, unit.id)
    partial = partial_path(os.path.join(run_dir, "results"))
    prev = load_units(run_dir).get(key) if args.resume else None
    fingerprint = unit_fingerprint(manifest, tier, unit.id)
    changed = changed_parts(prev, fingerprint, True)
    if resume_action(prev, args.resume, True, not changed) == "rerun":
        log.info("%s: scored again, its %s changed", key, ", ".join(changed))
        prev = None
    if args.resume:             # a photo line counts only if a unit record covers it
        drop_uncovered(partial, key, (prev or {}).get("n_done", 0))
    covered = (prev or {}).get("n_done", 0) if args.resume else 0
    todo = photos_to_score(load_partial_records(partial), covered, key, names, not args.no_retry_failed)
    if not todo:
        if prev and prev["state"] == "scored" and not prev.get("timed_out"):
            log.info("%s: every photo is already recorded, not loading the model", key)
            return 0
        todo = names

    load_before = read_load()
    oom = OomLogHandler()
    logging.getLogger().addHandler(oom)
    sampler = ResourceSampler(use_nvml=tier.device == "cuda")
    sampler.start()
    unit_rec = {"model": key, "tier": tier.name, "slot": unit.slot, "unit": unit.id, "state": "scored",
                "device": tier.device, "cap_gib": tier.cap_gib if tier.capped else None,
                "libs": lib_versions(), "load_readings": [load_before], "fingerprint": fingerprint, "unread": False}
    runner, timed_out = None, False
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
        unit_rec["batch_size"] = runner.batch_size
        if runner.extra.get("offload"):
            unit_rec["state"] = "failed:offload"
        deadline = time.monotonic() + args.max_minutes_per_candidate * 60
        warm_batches = warmup_batches(len(todo), runner.batch_size)
        for batch_no, chunk in enumerate(_chunks(todo, runner.batch_size) if unit_rec["state"] == "scored" else ()):
            if time.monotonic() > deadline:
                timed_out = True
                break
            pils, bounded = load_batch([files[n] for n in chunk])
            usable = [i for i, p in enumerate(pils) if p is not None]
            events_before = oom.events
            runner.encoder_s = 0.0
            _sync(tier.device)
            t1 = time.perf_counter()
            results = run_photos(runner, [pils[i] for i in usable], [bounded[i] for i in usable]) if usable else []
            _sync(tier.device)
            per_image = (time.perf_counter() - t1) / max(1, len(usable))
            encoder = runner.encoder_s / max(1, len(usable)) if runner.encoder_s else None
            runner.finish([bounded[i] for i in usable], results)
            got = dict(zip((chunk[i] for i in usable), results))
            for name in chunk:
                res = got.get(name)
                rec = {"model": key, "tier": tier.name, "slot": unit.slot, "unit": unit.id, "path": name,
                       "latency_s": per_image, "warmup": batch_no < warm_batches}
                if encoder is not None:
                    rec["encoder_s"] = encoder
                rec["state"] = photo_state(res, runner.output_kind, oom.events > events_before)
                rec["values"] = {"error": "unreadable"} if res is None else res["values"]
                if unit.slot == "saliency" and rec["state"] == "ok":
                    rec["values"]["mask"] = save_mask(run_dir, tier.name, unit.id, name, res["mask"])
                append_partial(partial, rec)
    except Exception as e:      # one candidate dying never takes the run with it
        from utils.device import is_out_of_memory_error
        unit_rec["state"] = f"failed:{'oom' if is_out_of_memory_error(e) else type(e).__name__}"
        unit_rec["error"] = str(e)[:500]
        log.exception("worker failed")
    finally:
        logging.getLogger().removeHandler(oom)
        peaks = sampler.finish()
        others = peaks.pop("others_cpu_pct", None)      # the other processes, while the unit ran
        if others is not None:
            unit_rec["load_readings"].append({"cpu_pct": others, "gpu_util_pct": None, "vram_gib": None})
        unit_rec.update(peaks)
        if runner is not None:
            unit_rec.update(runner.extra)         # saliency learns its forward batch while it runs
        unit_rec.update(oom_events=oom.events, timed_out=timed_out)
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
        load_after = read_load()
        load_after["vram_gib"] = None       # this worker's own CUDA context is still on the card
        unit_rec["load_readings"].append(load_after)
        unit_rec = merge_unit_records(prev, unit_rec)
        unit_rec["n_done"] = n_lines(partial, key)      # every line so far is covered by this record
        append_partial(os.path.join(run_dir, "units.jsonl"), unit_rec)
    return 0 if not unit_rec["state"].startswith("failed") else 1


# --------------------------------------------------------------------------
# Analysis: partial records -> per-candidate metrics, cost and verdict
# --------------------------------------------------------------------------

def load_units(run_dir):
    """{composite: last unit record}."""
    return {rec["model"]: rec for rec in load_partial_records(os.path.join(run_dir, "units.jsonl"))}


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


def quality_metrics(cand_signals, base_signals, all_signals, names):
    """Slot A for one candidate. ``*_signals``: {signal: {name: value}} of that unit / the tier."""
    from scipy.stats import rankdata
    tasks, shifts = {}, {}
    for task in QREALIGN_TASKS:
        cand_sig = f"qrealign_{task}"
        if cand_sig not in cand_signals:
            continue
        base_sig = all_signals.get("aesthetic")
        # the baseline is the primary model: its own signals cannot anchor it
        anchors = [a for a in TASK_ANCHORS[task] if a in all_signals and a not in base_signals]
        if base_sig is None or not anchors:
            tasks[task] = {"n": 0, "diff": None, "ci": [None, None], "baseline_signal": "aesthetic",
                           "anchors": anchors}
            continue
        common, cols = _aligned([cand_signals[cand_sig], base_sig] + [all_signals[a] for a in anchors], names)
        cand, base, refs = cols[0], cols[1], cols[2:]
        lo, hi = bootstrap_srcc_diff_ci(cand, base, refs)
        if len(common) > 1:     # rank shift in percentile points
            moved = np.abs(rankdata(cand) - rankdata(base)) * 100.0 / (len(common) - 1)
            for name, value in zip(common, moved):
                shifts.setdefault(name, []).append(float(value))
        tasks[task] = {
            "n": len(common), "baseline_signal": "aesthetic", "anchors": anchors,
            "diff": srcc_diff(cand, base, refs), "ci": [lo, hi],
            "srcc_vs_anchor": {a: {"candidate": correlate(cand, r)[0], "baseline": correlate(base, r)[0]}
                               for a, r in zip(anchors, refs)},
        }
    return {"tasks": tasks, "per_photo": {n: float(np.mean(v)) for n, v in shifts.items()}}


def tagging_metrics(base_records, cand_records, vocab):
    """Slot B over photos both sides scored. A scored photo with ZERO tags is kept: it is what
    ``empty_tag_photos`` (and so HOLD:low-overlap) counts; only failed photos are dropped."""
    names = sorted(n for n in cand_records if cand_records[n].get("state") == "ok"
                   and base_records.get(n, {}).get("state") == "ok")
    stats = tag_set_stats([base_records[n]["values"]["tags"] for n in names],
                          [cand_records[n]["values"]["tags"] for n in names], vocab)
    stats["per_photo"] = dict(zip(names, stats.pop("jaccard_per_photo")))
    return stats


def load_mask(run_dir, rel):
    from PIL import Image
    return np.asarray(Image.open(os.path.join(run_dir, rel)))


def mask_summary(mask, min_subject_pixels=50):
    """What the analysis keeps of a mask: the common grid, bit-packed, and the subject box."""
    from models.saliency_scorer import bbox_from_mask
    return np.packbits(_binary_on_grid(mask)), bbox_from_mask(mask, min_subject_pixels)


def fail_damaged_masks(run_dir, records):
    """{mask path: ``mask_summary``}, each mask decoded once. A photo whose mask cannot be read back counts
    as failed; it must not stop the report."""
    masks = {}
    for photos in records.values():
        for name, rec in photos.items():
            rel = rec.get("values", {}).get("mask")
            if rel and rec.get("state") == "ok":
                try:
                    masks[rel] = mask_summary(load_mask(run_dir, rel))
                except Exception as e:      # PIL raises OSError, SyntaxError or ValueError
                    log.warning("damaged mask %s: %s", rel, e)
                    photos[name] = {**rec, "state": "failed", "values": {"error": "damaged mask"}}
    return masks


def score_change(pairs):
    """How one stored score moves, over ``(baseline, candidate)`` pairs; None is "no subject, no value"."""
    both = [(b, c) for b, c in pairs if b is not None and c is not None]
    diffs = np.array([c - b for b, c in both], dtype=float)
    moved = np.abs(diffs)
    return {"n": len(both),
            "mean_diff": float(diffs.mean()) if both else None,
            "mean_abs_diff": float(moved.mean()) if both else None,
            "p95_abs_diff": float(np.percentile(moved, 95)) if both else None,
            "moved": int((moved >= SCORE_MOVED).sum()),
            "lost": sum(1 for b, c in pairs if b is not None and c is None),
            "gained": sum(1 for b, c in pairs if b is None and c is not None)}


def saliency_metrics(base_records, cand_records, masks):
    names = sorted(n for n in cand_records if cand_records[n].get("state") == "ok"
                   and base_records.get(n, {}).get("state") == "ok")
    ious, base_boxes, cand_boxes = [], [], []
    for n in names:
        base_grid, base_box = masks[base_records[n]["values"]["mask"]]
        cand_grid, cand_box = masks[cand_records[n]["values"]["mask"]]
        ious.append(packed_iou(base_grid, cand_grid))
        base_boxes.append(base_box)
        cand_boxes.append(cand_box)
    lo, hi = bootstrap_ci(ious, n=N_BOOT, seed=SEED, stat=np.median)
    columns, changes = {}, {}
    for col in SUBJECT_SCORES:
        pairs = [(base_records[n]["values"]["scores"].get(col), cand_records[n]["values"]["scores"].get(col))
                 for n in names]
        changes[col] = score_change(pairs)
        pairs = [(b, c) for b, c in pairs if b is not None and c is not None]
        columns[col] = correlate([b for b, _ in pairs], [c for _, c in pairs])[0]
    return {"per_photo": dict(zip(names, ious)), "iou_mean": float(np.mean(ious)) if ious else None,
            "iou_median": float(np.median(ious)) if ious else None, "iou_ci": [lo, hi],
            "bbox": bbox_agreement(base_boxes, cand_boxes), "score_srcc": columns, "score_change": changes}


def case_rows(slot, manifest, ids, photos, per_photo):
    """One row per case the tier scored: failures, the slot's movement value and what moved most."""
    info = {p["id"]: p for p in manifest["photos"]}
    members = {}
    for pid in ids:
        for case in info[pid]["cases"]:
            members.setdefault(case, []).append(pid)
    rows = []
    for case, pids in sorted(members.items(), key=lambda kv: (manifest["cases"][kv[0]], kv[0])):
        failed = sum(1 for i in pids if photos.get(i, {}).get("state") in STATES_RETRIED)
        moved = {i: per_photo[i] for i in pids
                 if i in per_photo and info[i]["format"] not in NONDETERMINISTIC_FORMATS}
        value, most = None, None
        if moved:
            middle = np.median if slot == "quality" else np.mean
            value = float(middle(list(moved.values())))
            most = (max if slot == "quality" else min)(sorted(moved), key=moved.get)
        flags = []
        if len(pids) >= CASE_MIN_PHOTOS:
            if failed:
                flags.append("failed-photo")
            if value is not None:
                if slot == "quality" and value > CASE_SHIFT_POINTS:
                    flags.append("rank-shift")
                if slot == "tagging" and value < JACCARD_MIN:
                    flags.append("low-overlap")
                if slot == "saliency" and value < MASK_IOU_MIN:
                    flags.append("mask-differs")
        rows.append({"case": case, "group": manifest["cases"][case], "n": len(pids), "failed": failed,
                     "value": value, "most_moved": most, "flags": flags})
    return rows


def golden_parity(slot, records, golden_photos, tolerances, formats):
    """Does a baseline unit reproduce its golden? ``records``: {id: record} of that unit."""
    compared, off, overlaps = 0, [], []
    for pid, rec in sorted(records.items()):
        gold = golden_photos.get(pid)
        if gold is None or rec.get("state") != "ok" or formats.get(pid) in NONDETERMINISTIC_FORMATS:
            continue
        values = rec["values"]
        if slot == "quality":
            pairs = [(values["signals"][s], gold["scores"].get(c), c) for s, c in PARITY_SIGNALS.items()
                     if values["signals"].get(s) is not None]
            pairs = [(v, g, c) for v, g, c in pairs if g is not None]
            if not pairs:
                continue
            if any(abs(v - g) > tolerances.score(c) for v, g, c in pairs):
                off.append(pid)
        elif slot == "tagging":
            if gold.get("tags") is None:
                continue
            a, b = set(gold["tags"]), set(values["tags"])
            overlaps.append(jaccard(a, b))
        else:
            box, want = values.get("bbox"), gold.get("subject_bbox")
            if (box is None) != (want is None) or (box and bbox_iou(box, want) < tolerances.get("bbox_iou_min")):
                off.append(pid)
        compared += 1
    if not compared:
        return {"status": "n/a", "compared": 0, "detail": "nothing to compare"}
    if slot == "tagging":       # VLM tags depend on the batch, so only the mean is held
        mean, floor = float(np.mean(overlaps)), tolerances.get("tag_jaccard_min")
        return {"status": "PASS" if mean >= floor else "FAIL", "compared": compared,
                "detail": f"mean tag Jaccard {mean:.3f}, needs {floor}"}
    return {"status": "FAIL" if off else "PASS", "compared": compared,
            "detail": f"{len(off)} beyond tolerance" + (f", e.g. {off[0]}" if off else "")}


def load_golden(tier_name, manifest, golden_dir, tolerance_dir):
    """``(golden, tolerances)`` of a tier, or ``(None, why)``."""
    name = f"{GOLDEN_FOR_TIER[tier_name]}.json"
    try:
        with open(os.path.join(golden_dir, name), encoding="utf-8") as f:
            golden = json.load(f)
        with open(os.path.join(tolerance_dir, name), encoding="utf-8") as f:
            tolerances = Tolerances(json.load(f))
    except OSError:
        return None, f"no golden {name}"
    if golden.get("manifest_sha256") != manifest["hash"]:
        return None, f"{name} was recorded on another set"
    return golden, tolerances


def timed_latencies(records):
    """{photo: s} of the latencies that count."""
    return {name: r["latency_s"] for name, r in records.items() if _is_timed(r)}


def timing_runs(run_dir, main_units):
    """{composite: [(timed latencies, load readings)]}, one entry per whole timing repeat. A repeat measured with
    other settings than the unit's main record has no latencies: it is left out and counted."""
    def settings(record):
        return {k: v for k, v in ((record or {}).get("fingerprint") or {}).items() if k != "photos"}

    out = {}
    root = os.path.join(run_dir, "timing")
    for name in sorted(os.listdir(root)) if os.path.isdir(root) else ():
        folder = os.path.join(root, name)
        by_unit, units = {}, load_units(folder)
        for rec in load_partial_records(partial_path(os.path.join(folder, "results"))):
            by_unit.setdefault(rec["model"], {})[rec["path"]] = rec
        for key, photos in by_unit.items():
            record = units.get(key) or {}
            if record.get("state") != "scored" or record.get("timed_out") \
                    or any(r["state"] != "ok" for r in photos.values()):
                continue
            tier, _, unit = key.split("|")
            times = timed_latencies(photos)
            if len(photos) < len(job_ids(read_manifest(folder), tier, unit)) or not times:
                continue
            if settings(record) != settings(main_units.get(key)):
                times = {}
            out.setdefault(key, []).append((times, record.get("load_readings") or []))
    return out


def setups_differ(unit_records):
    """Why the results of these units cannot be compared, or None."""
    if len({version_key(r) for r in unit_records} - {None}) > 1:
        return "version-mismatch"
    if len({shared_settings(r) for r in unit_records if (r or {}).get("fingerprint")}) > 1:
        return "other-settings"
    return None


def without_ratios(speed_row, differs):
    """A speed row with nothing to hold against the current model."""
    return {**speed_row, "base_seconds": None, "claim": None, "untrusted": [differs]}


def timing_claim(base, cand):
    """'faster' / 'slower' only when the two ranges of run medians do not overlap."""
    if len(base) < 2 or len(cand) < 2:
        return None
    if max(cand) < min(base):
        return "faster"
    if min(cand) > max(base):
        return "slower"
    return "no measurable difference"


def unit_summary(run_dir, key, records, units, n_total):
    rec_map = records.get(key, {})
    urec = units.get(key)
    return {"state": unit_state(urec, rec_map, n_total),
            "cost": {**latency_stats(list(rec_map.values())),
                     "load_s": (urec or {}).get("load_s"),
                     "max_reserved_gib": (urec or {}).get("max_reserved_gib"),
                     "nvml_peak_gib": (urec or {}).get("nvml_peak_gib"),
                     "rss_peak_gib": (urec or {}).get("rss_peak_gib"),
                     "rss_start_gib": (urec or {}).get("rss_start_gib"),
                     "batch_size": (urec or {}).get("batch_size"),
                     "forward_batch": (urec or {}).get("forward_batch"),
                     "dtype": (urec or {}).get("dtype"),
                     "weights_bytes": weight_bytes(key.rsplit("|", 1)[1])},
            "n_failed": sum(1 for r in rec_map.values() if r.get("state") in STATES_RETRIED),
            "oom_events": (urec or {}).get("oom_events", 0),
            "offload": bool((urec or {}).get("offload")),
            "timed_out": bool((urec or {}).get("timed_out")),
            "error": (urec or {}).get("error"),
            "photos": {n: r.get("values", {}) | {"state": r.get("state")} for n, r in sorted(rec_map.items())}}


def analyze_run(run_dir, manifest, vocab=None, golden_dir=GOLDEN_DIR, tolerance_dir=TOLERANCES_DIR):
    """Everything the report shows, from the partial/unit files alone (no model, no GPU)."""
    units = load_units(run_dir)
    # the lines of a unit marked not-preflighted come from an earlier run with other settings
    all_records = [r for r in load_partial_records(partial_path(os.path.join(run_dir, "results")))
                   if (units.get(r.get("model")) or {}).get("state") != "not-preflighted"]
    formats = {p["id"]: p["format"] for p in manifest["photos"]}
    repeats = timing_runs(run_dir, units)
    first_vram = next((r["vram_gib"] for u in units.values() for r in u.get("load_readings") or []
                       if r.get("vram_gib") is not None), None)

    def timing(tier, key):
        """(trusted repeats' latencies, the main run's or None, why readings were dropped)."""
        dropped = set()

        def quiet(readings):
            why = [w for r in readings for w in load_reasons(r, first_vram, tier.device)]
            if not readings:        # the unit failed, or its worker was killed before the unit record
                why = ["no load reading"]
            dropped.update(why)
            return not why

        trusted = [times for times, readings in repeats.get(key, []) if times and quiet(readings)]
        main = timed_latencies(records.get(key, {})) or None
        unit = units.get(key) or {}
        unread = unit.get("unread") or unit.get("state", "").startswith("failed")    # no reading covers its time
        readings = [] if unread else unit.get("load_readings") or []
        if main and not quiet(readings):
            main = None
        return trusted, main, dropped

    def speed(tier, key, base_key):
        base_runs, base_main, base_why = timing(tier, base_key)
        runs, main, why = timing(tier, key)
        repeated = bool(base_runs and runs)     # repeats on both sides, else the main run's timings on both
        if repeated:
            ours, theirs = runs, base_runs
        else:
            ours, theirs = [main] if main else [], [base_main] if base_main else []
        # every median of a comparison is taken over the same photos
        shared = set.intersection(*map(set, ours + theirs)) if ours and theirs else None
        disjoint = shared is not None and not shared

        def medians(side, names):
            return [float(np.median([times[n] for n in (times if names is None else names)])) for times in side]

        seconds, base_s = (float(np.median(medians(side, shared))) if side and not disjoint else None
                           for side in (ours, theirs))
        run_medians, base_medians = ([] if disjoint else medians(side, shared if repeated else None)
                                     for side in (runs, base_runs))
        untrusted = sorted(why | base_why) if seconds is None or base_s is None else []
        return {"runs": run_medians,
                "claim": timing_claim(base_medians, run_medians),
                "runs_left_out": len(repeats.get(key, [])) - len(runs),
                "seconds": seconds, "base_seconds": base_s,
                "untrusted": [NO_SHARED_PHOTOS] if disjoint else untrusted}

    tiers = {}
    for tier in TIERS.values():
        names = tier_ids(manifest, tier.name)
        # decoded differently by each worker: no two units saw the same pixels
        repeatable = [n for n in names if formats.get(n) not in NONDETERMINISTIC_FORMATS]
        repeatable_set = set(repeatable)
        records = last_records(all_records, names)
        masks = fail_damaged_masks(run_dir, {k: v for k, v in records.items() if k.startswith(f"{tier.name}|")})
        golden, tolerances = load_golden(tier.name, manifest, golden_dir, tolerance_dir)
        slots = {}
        for slot in SLOT_ORDER:
            base_units = BASELINES[tier.name][slot]
            primary = base_units[0]
            primary_key = composite_key(tier.name, slot, primary)
            baseline = {}
            for u in base_units:
                key = composite_key(tier.name, slot, u)
                parity = {"status": "n/a", "compared": 0, "detail": tolerances} if golden is None \
                    else golden_parity(slot, records.get(key, {}), golden["photos"], tolerances, formats)
                baseline[u] = {"label": UNITS[u].label, "licence": unit_licence(u), "parity": parity,
                               "speed": speed(tier, key, primary_key),
                               **unit_summary(run_dir, key, records, units, len(names))}
                differs = setups_differ([units.get(primary_key), units.get(key)])
                if differs:
                    baseline[u].update(speed=without_ratios(baseline[u]["speed"], differs), reasons=[differs])
            base_recs = records.get(primary_key, {})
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
                    cand.update(verdict(slot, {"state": cand["state"]}))
                    candidates.append(cand)
                    continue
                summary = unit_summary(run_dir, key, records, units, len(job_ids(manifest, tier.name, row.unit)))
                cand.update(summary, speed=speed(tier, key, primary_key))
                pair = [units.get(composite_key(tier.name, slot, u)) for u in (*base_units, row.unit)]
                differs = setups_differ(pair)
                if differs:
                    cand["speed"] = without_ratios(cand["speed"], differs)
                    cand.update(metrics={}, verdict="SKIPPED", reasons=[differs])
                    candidates.append(cand)
                    continue
                if row.role == "timing":
                    cand.update(metrics={}, verdict=TIMING_VERDICT, reasons=[]
                                if summary["state"] == "scored" else [summary["state"]])
                    candidates.append(cand)
                    continue
                crecs = records.get(key, {})
                base_same = {n: r for n, r in base_recs.items() if n in repeatable_set}
                cand_same = {n: r for n, r in crecs.items() if n in repeatable_set}
                compared = [crecs] + [records.get(composite_key(tier.name, slot, u), {}) for u in base_units]
                n_common = sum(1 for n in names if all(m.get(n, {}).get("state") == "ok" for m in compared))
                n_base = sum(1 for n in names if all(m.get(n, {}).get("state") == "ok" for m in compared[1:]))
                facts = {"state": summary["state"], "faster": row.role == "faster", "n_total": len(names),
                         "n_common": n_common, "n_base": n_base,
                         "n_failed": summary["n_failed"], "offload": summary["offload"],
                         "timed_out": summary["timed_out"], "oom_events": summary["oom_events"],
                         "fits": fits_budget(tier, summary["cost"]["max_reserved_gib"],
                                             summary["cost"]["nvml_peak_gib"], summary["cost"]["rss_peak_gib"])}
                base_median = cand["speed"]["base_seconds"] or baseline[primary]["cost"]["median_s"]
                cmed = cand["speed"]["seconds"] or summary["cost"]["median_s"]
                rule = cost_rule(row.unit, primary)
                ratio = cmed / base_median if cmed and base_median \
                    and NO_SHARED_PHOTOS not in cand["speed"]["untrusted"] else None
                facts["timing_untrusted"] = bool(cand["speed"]["untrusted"])
                facts["cost_rule"] = rule
                facts["cost_ratio"] = None if rule == CROSS_FAMILY else ratio
                cand["cost_compare"] = {"rule": rule, "baseline_unit": primary, "candidate_s_per_image": cmed,
                                        "baseline_s_per_image": base_median, "ratio": ratio}
                metrics, diff, diff_ci = {}, None, None
                if summary["state"] == "scored" or summary["state"].startswith("partial"):
                    if slot == "quality":
                        base_sig = signal_maps(base_recs)
                        metrics = quality_metrics(signal_maps(crecs), base_sig, all_signals, repeatable)
                        tasks = metrics["tasks"]
                        facts["task_ci_hi"] = {t: v["ci"][1] for t, v in tasks.items()}
                        diffs = [v["diff"] for v in tasks.values() if v["diff"] is not None]
                        diff = float(np.mean(diffs)) if diffs else None
                        los = [v["ci"][0] for v in tasks.values() if v["ci"][0] is not None]
                        his = [v["ci"][1] for v in tasks.values() if v["ci"][1] is not None]
                        diff_ci = [min(los), max(his)] if los and his else None
                    elif slot == "tagging":
                        metrics = tagging_metrics(base_same, cand_same, vocab)
                        facts["jaccard_ci_hi"] = metrics["jaccard_ci"][1]
                        facts["empty_tag_photos"] = metrics["empty_tag_photos"]
                        facts["n_compared"] = metrics["n"]
                        diff, diff_ci = metrics["jaccard_mean"], metrics["jaccard_ci"]
                    else:
                        metrics = saliency_metrics(base_same, cand_same, masks)
                        facts["bbox_ci_hi"] = metrics["bbox"]["ci"][1]
                        facts["mask_iou_ci_hi"] = metrics["iou_ci"][1]
                        diff, diff_ci = metrics["iou_median"], metrics["iou_ci"]
                cand.update(metrics=metrics, n_common=n_common, diff=diff, diff_ci=diff_ci, facts=facts)
                cand.update(verdict(slot, facts))
                # flagged while the slot passes overall; the faster option is always inspected
                passes = cand["verdict"] == FASTER_VERDICT \
                    or (cand["verdict"] in ("ADVANCE", "HOLD") and not _not_worse(slot, facts))
                if metrics:
                    cand["cases"] = case_rows(slot, manifest, names, cand["photos"], metrics["per_photo"])
                    if not passes:
                        for case in cand["cases"]:
                            case["flags"] = []
                candidates.append(cand)
            base_lic = baseline[primary]["licence"]["commercial"]
            winner = pick_winner([{"id": c["id"], "verdict": c["verdict"], "commercial": c["licence"]["commercial"],
                                   "diff": c.get("diff"), "diff_ci": c.get("diff_ci")}
                                  for c in candidates if c["role"] == "candidate"], base_lic)
            slots[slot] = {"baseline": {"primary": primary, "units": baseline}, "candidates": candidates,
                           "winner": winner}
            if slot == "tagging" and tier.name == "8gb":    # the 2B referee comes from the 16gb baseline run
                other = last_records(all_records, tier_ids(manifest, "16gb"))
                slots[slot]["referee"] = {
                    "label": "Qwen3.5-2B (from the 16gb tier)", "licence": unit_licence("qwen3_5_2b"),
                    **unit_summary(run_dir, composite_key("16gb", "tagging", "qwen3_5_2b"), other, units,
                                   len(tier_ids(manifest, "16gb")))}
        tiers[tier.name] = {"profile": tier.profile, "cap_gib": tier.cap_gib, "capacity_gib": tier_capacity(tier),
                            "n_photos": len(names), "n_unrepeatable": len(names) - len(repeatable), "slots": slots,
                            "golden": {"name": GOLDEN_FOR_TIER[tier.name],
                                       "libs": (golden or {}).get("environment", {}).get("libs", {})}}
    return tiers


# --------------------------------------------------------------------------
# Report writers
# --------------------------------------------------------------------------

def _fmt(x, spec="{:+.3f}"):
    return "n/a" if x is None else spec.format(x)


def _ci(ci):
    return "n/a" if not ci or ci[0] is None else f"[{ci[0]:+.3f}, {ci[1]:+.3f}]"


def _chip(lic):
    return f"{lic['commercial']}{'' if lic['source'] == 'registry' else '*'}"


def _verdict_cell(cand):
    return cand["verdict"] + (": " + ", ".join(cand["reasons"]) if cand["reasons"] else "")


def stem_id(name):
    return "p-" + re.sub(r"[^A-Za-z0-9_-]", "_", name)


def write_results_json(path, results):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2, sort_keys=True)


THRESHOLD_LINES = (
    f"Thresholds: >= {MIN_SCORED_PCT}% of the photos scored; no offload; fits tier capacity; 'not worse' = upper "
    "95% bound of the paired SRCC difference >= 0 (quality), Jaccard >= 0.30 with <= "
    f"{EMPTY_TAGS_MAX_PCT}% of photos untagged (tagging), bbox agreement >= 0.90 and median mask IoU >= 0.85 "
    "(saliency); cost <= 3.0x quality / 2.0x tagging / 4.0x saliency; a permissive licence wins a tie "
    "(overlapping 95% intervals).",
    "ADVANCE means only: no large regression found + fits + cost OK. Agreement is sameness, not quality: judge "
    "by the review pages.",
    f"Case flags (cases with >= {CASE_MIN_PHOTOS} photos, never a verdict): a failed photo; tag Jaccard < "
    f"{JACCARD_MIN}; mask IoU < {MASK_IOU_MIN}; median rank shift > {CASE_SHIFT_POINTS:.0f} percentile points. "
    "RAF photos count for failures, not for agreement or movement (their decode is not repeatable).",
)

CASE_VALUE = {"quality": "median rank shift", "tagging": "mean Jaccard", "saliency": "mean mask IoU"}


def _speed_rows(data):
    """The speed and size table of one slot: every unit that ran, with ratios to the primary baseline."""
    base = data["baseline"]["units"][data["baseline"]["primary"]]["cost"]

    def ratio(cost, key):
        a, b = cost.get(key), base.get(key)
        return "n/a" if a is None or not b else f"{a / b:.2f}x"

    out = ["| model | dtype | load s | s/photo (p95) | timing runs: median (min-max) | claim | batch | VRAM NVML GiB | "
           "VRAM torch GiB | RAM start / peak GiB | weights GB | vs baseline: time, VRAM, RAM, weights | "
           "timing trusted |", "|---" * 13 + "|"]
    units = list(data["baseline"]["units"].values()) + [c for c in data["candidates"] if c.get("cost")]
    for u in units:
        c, s = u["cost"], u.get("speed") or {}
        runs = s.get("runs") or []
        spread = f"{np.median(runs):.2f} ({min(runs):.2f}-{max(runs):.2f})" if runs else "n/a"
        weights = c.get("weights_bytes")
        trusted = "no: " + ", ".join(s["untrusted"]) if s.get("untrusted") else "yes"
        if s.get("runs_left_out"):
            trusted += f" ({s['runs_left_out']} timing run(s) left out)"
        time_ratio = s['seconds'] / s['base_seconds'] if s.get('seconds') and s.get('base_seconds') else None
        against = ", ".join((_fmt(time_ratio, '{:.2f}x'), ratio(c, 'nvml_peak_gib'), ratio(c, 'rss_peak_gib'),
                             ratio(c, 'weights_bytes')))
        if set(u.get("reasons") or ()) & set(NOT_COMPARED):
            against = "not compared"
        without = c.get("median_without_encoder_s")
        encoder = "" if without is None else f"; {without:.3f} without the image encoder"
        if c.get("median_s") is None and not runs and not s.get("runs_left_out"):
            trusted = "n/a"             # nothing was timed
        out.append(
            f"| {u['label']} | {c.get('dtype') or '-'} | {_fmt(c.get('load_s'), '{:.1f}')} | {_fmt(c.get('median_s'), '{:.2f}')} "
            f"({_fmt(c.get('p95_s'), '{:.2f}')}{encoder}) | {spread} | {s.get('claim') or '-'} | {c.get('forward_batch') or c.get('batch_size') or '-'} | "
            f"{_fmt(c.get('nvml_peak_gib'), '{:.2f}')} | {_fmt(c.get('max_reserved_gib'), '{:.2f}')} | "
            f"{_fmt(c.get('rss_start_gib'), '{:.2f}')} / {_fmt(c.get('rss_peak_gib'), '{:.2f}')} | "
            f"{_fmt(None if weights is None else weights / 1e9, '{:.2f}')} | "
            f"{against} | {trusted} |")
    return out + [""]


def _case_lines(slot, cand):
    """Per case group for one candidate, then every flagged case, then what was too small to flag."""
    cases = cand.get("cases") or []
    if not cases:
        return []
    out = [f"{cand['label']} by case group ({CASE_VALUE[slot]}):", "",
           "| group | cases | photo slots | failed | worst case value | moved most | flagged |",
           "|---|---|---|---|---|---|---|"]
    worst_of = max if slot == "quality" else min
    for group in rc.GROUPS:
        rows = [c for c in cases if c["group"] == group]
        if not rows:
            continue
        valued = [c for c in rows if c["value"] is not None]
        worst = worst_of(valued, key=lambda c: c["value"]) if valued else None
        out.append(f"| {group} | {len(rows)} | {sum(c['n'] for c in rows)} | {sum(c['failed'] for c in rows)} | "
                   f"{_fmt(worst and worst['value'], '{:.2f}')}{' (' + worst['case'] + ')' if worst else ''} | "
                   f"{worst['most_moved'] if worst else '-'} | {sum(1 for c in rows if c['flags'])} |")
    out.append("")
    for c in cases:
        if c["flags"]:
            out.append(f"- FLAG {c['case']} ({c['n']} photos): {', '.join(c['flags'])}; value "
                       f"{_fmt(c['value'], '{:.2f}')}, failed {c['failed']}, moved most {c['most_moved']}")
    small = [c["case"] for c in cases if c["n"] < CASE_MIN_PHOTOS]
    if small:
        out.append(f"- not flag-checked (under {CASE_MIN_PHOTOS} photos): {len(small)} cases")
    return out + [""]


def _score_change_lines(candidates):
    """The subject_* / bg_separation changes of the saliency candidates, in points of the stored 0-10 score."""
    rows = [(c["label"], col, v) for c in candidates
            for col, v in ((c.get("metrics") or {}).get("score_change") or {}).items()]
    if not rows:
        return []
    out = [f"Change of the stored scores (0-10) against the baseline; 'moved' = by {SCORE_MOVED} or more:", "",
           "| candidate | score | photos | mean change | mean abs change | p95 abs change | moved | value lost | "
           "value gained |", "|---" * 9 + "|"]
    for label, col, v in rows:
        out.append(f"| {label} | {col} | {v['n']} | {_fmt(v['mean_diff'], '{:+.2f}')} | "
                   f"{_fmt(v['mean_abs_diff'], '{:.2f}')} | {_fmt(v['p95_abs_diff'], '{:.2f}')} | {v['moved']} | "
                   f"{v['lost']} | {v['gained']} |")
    return out + [""]


def _caption_lines(data):
    """The captions of the captioning units, photo by photo."""
    units = list(data["baseline"]["units"].values()) + data["candidates"]
    rows = sorted((name, u["label"], values["caption"]) for u in units
                  for name, values in (u.get("photos") or {}).items() if values.get("caption"))
    if not rows:
        return []
    out = ["Captions:", "", "| photo | model | caption |", "|---|---|---|"]
    out += [f"| {name} | {label} | {' '.join(text.split()).replace('|', '/')} |" for name, label, text in rows]
    return out + [""]


def _tier_ran(tier):
    units = [u for d in tier["slots"].values() for u in (*d["baseline"]["units"].values(), *d["candidates"])]
    return any(u["state"] != "not-run" and not u["state"].startswith("skipped") for u in units)


def _limit_lines(manifest, tiers):
    """What a ``--limit`` run is worth: the smallest tier that ran says how little it can tell."""
    limit, total = manifest["limit"], manifest.get("n_scored")
    n = min([t["n_photos"] for t in tiers.values() if _tier_ran(t)] or [len(manifest["photos"])])
    head = "SMOKE RUN" if n < SMOKE_BELOW else "REDUCED SET"
    out = [f"**{head}: {len(manifest['photos'])} photos only (--limit {limit}).**", ""]
    if head == "SMOKE RUN":
        out += [f"A tier scored {n} photos, under {SMOKE_BELOW}: its figures say nothing about the models.", ""]
    elif total:
        out += [f"The smallest tier run here scored {n} of the {total} photos: its 95% intervals are about "
                f"{math.sqrt(total / n):.1f} times as wide as on the full set, so 'not worse' is easier to pass and a "
                "small loss can be missed; most cases keep one or two photos, so a case flag (3 or more) rarely "
                "fires.", ""]
    return out


def render_report_md(results):
    out = ["# Facet model candidates A/B, wave 1", "", *THRESHOLD_LINES, ""]
    env, manifest = results.get("env", {}), results["manifest"]
    if manifest.get("limit"):
        out += _limit_lines(manifest, results["tiers"])
    out += [f"Licensing policy: {env.get('licensing_policy', 'default')}. Photos: {len(manifest['photos'])}; "
            f"the CPU tier uses one photo per filled case ({len(manifest['cpu_ids'])} photos).",
            "Libraries: " + ", ".join(f"{k} {v}" for k, v in (env.get("libs") or {}).items() if v),
            "Models (commit loaded): " + "; ".join(f"{UNITS[u].label}: {', '.join(src)}"
                                                   for u, src in (env.get("models") or {}).items() if src),
            "CPU timings belong to this machine: compare ratios only.",
            "s/photo is preprocessing, inference and post-processing of one batch divided by its photos; decoding, "
            "model load and warm-up are not in it, and p95 is over batch averages. The CLIP rows include the image "
            "encoder pass, which a scan makes anyway: compare a vision-language tagger with the CLIP tagger's time "
            "without it.",
            "A timing is trusted only when the machine was quiet just before, during and just after the unit, and "
            f"each timing repeat likewise. During a unit only the CPU use of other programs is read, over each "
            f"{LOAD_WINDOW_S:.0f} s and the shorter stretch the unit ends in (from {LAST_WINDOW_MIN_S:.0f} s); the graphics "
            "card is read before and after (video memory before only).",
            "A time ratio against the current model is taken over the photos both of them timed.",
            "On a GPU the harness casts " + ", ".join(f"{UNITS[u].label} to {d}" for u, d in SALIENCY_PRECISION.items())
            + ": SaliencyScorer.load() does not, and would have to before Facet could ship them.", ""]
    used = {c for p in manifest["photos"] for c in p["cases"]}
    gaps = sorted(set(manifest["cases"]) - used)
    if gaps:
        out += [f"Not checked ({len(gaps)} cases with no photo in this run): {', '.join(gaps)}", ""]
    for tier_name, tier in sorted(results["tiers"].items()):
        golden = tier["golden"]
        label = " One photo per filled case." if tier_name == "cpu" else ""
        out += [f"## Tier {tier_name} (profile {tier['profile']}, per-pass capacity {tier['capacity_gib']:.1f} GiB, "
                f"{tier['n_photos']} photos)", "",
                *([f"{tier['n_unrepeatable']} photo(s) whose decode is not repeatable (RAF) are left out of the "
                   "agreement figures and verdicts; they still count for failures.", ""]
                  if tier.get("n_unrepeatable") else []),
                f"Golden parity is against {golden['name']}.json, recorded with torch "
                f"{golden['libs'].get('torch', 'n/a')} and transformers {golden['libs'].get('transformers', 'n/a')}."
                + label, ""]
        for slot, data in tier["slots"].items():
            out += [f"### {slot}", ""]
            for b in data["baseline"]["units"].values():
                p = b["parity"]
                out.append(f"- golden parity, {b['label']}: **{p['status']}** ({p['compared']} photos; {p['detail']})")
            out += ["", "| candidate | licence | state | failed | n | point estimate | agreement (95% CI) | verdict |",
                    "|---|---|---|---|---|---|---|---|"]
            for b in data["baseline"]["units"].values():
                out.append(f"| {b['label']} (baseline) | {_chip(b['licence'])} | {b['state']} | {b['n_failed']} | "
                           "- | - | - | - |")
            main = [c for c in data["candidates"] if c["role"] != "faster"]
            for cand in main:
                agree = _ci(cand.get("diff_ci")) if cand.get("diff_ci") else "-"
                out.append(f"| {cand['label']} | {_chip(cand['licence'])} | {cand['state']} | "
                           f"{cand.get('n_failed', '-')} | {cand.get('n_common', '-')} | "
                           f"{_fmt(cand.get('diff'))} | {agree} | {_verdict_cell(cand)} |")
            out.append("")
            for cand in data["candidates"]:
                m = cand.get("metrics") or {}
                if "outside_vocab_cand" in m:
                    out += [f"Tags outside the vocabulary, not counted in the agreement, {cand['label']}: "
                            f"{m['outside_vocab_cand']} (baseline: {m['outside_vocab_base']}). Share of all "
                            f"answers: {_fmt(m.get('outside_share_cand'), '{:.1%}')} (baseline: "
                            f"{_fmt(m.get('outside_share_base'), '{:.1%}')}).", ""]
            for cand in main:
                cc = cand.get("cost_compare")
                if cc and cc["rule"] == CROSS_FAMILY:
                    base_cost = data["baseline"]["units"][cc["baseline_unit"]]["cost"]
                    without = base_cost.get("median_without_encoder_s")
                    encoder = "" if without is None else (
                        f" That baseline figure includes the image encoder pass a scan makes anyway; in the main run "
                        f"it took {base_cost['median_s']:.3f} s/img with it and {without:.3f} without.")
                    out += [f"cost_rule={cc['rule']} for {cand['label']}: no cost multiplier applied, "
                            f"{_fmt(cc['candidate_s_per_image'], '{:.3f}')} s/img vs "
                            f"{_fmt(cc['baseline_s_per_image'], '{:.3f}')} s/img "
                            f"({UNITS[cc['baseline_unit']].label}); judge the cost by eye.{encoder}", ""]
            for cand in (c for c in data["candidates"] if c["role"] == "faster"):
                m = cand.get("metrics") or {}
                empty = f"{m['empty_tag_photos']}/{m['n']}" if m.get("n") else "n/a"
                out += [f"#### Faster option: {cand['label']} against {UNITS[data['baseline']['primary']].label}", "",
                        "How much faster and lighter it is (table below), and what it loses.", "",
                        "| candidate | state | Jaccard mean (95% CI) | untagged photos | recovered OOMs | verdict |",
                        "|---|---|---|---|---|---|",
                        f"| {cand['label']} | {cand['state']} | {_fmt(m.get('jaccard_mean'), '{:.3f}')} "
                        f"{_ci(cand.get('diff_ci'))} | {empty} | {cand.get('oom_events', 0)} | "
                        f"{_verdict_cell(cand)} |", ""]
            out += _score_change_lines(data["candidates"]) + _caption_lines(data)
            out += _speed_rows(data)
            for cand in data["candidates"]:
                out += _case_lines(slot, cand)
            win = data.get("winner")
            if win:
                flag = " (commercial-mode replacement candidate)" if win["commercial_mode_replacement_candidate"] else ""
                lic = next(c["licence"] for c in data["candidates"] if c["id"] == win["id"])
                out += [f"Proposed: **{win['id']}** ADVANCE, licence ({lic['commercial']}, {lic['code']}, "
                        f"{lic['weights']}, {lic['source']}){flag}.", ""]
    look = results.get("second_look") or {}
    if look:
        out += ["## Worth a second look", ""]
        for key, items in sorted(look.items()):
            out.append(f"- {key}: " + ", ".join(items))
        out.append("")
    return "\n".join(out)


def second_look(tiers, k=5):
    """Top-``k`` photos where a candidate and its baseline disagree most (largest rank shift / lowest overlap)."""
    out = {}
    for tier_name, tier in tiers.items():
        for slot, data in tier["slots"].items():
            for cand in data["candidates"]:
                moved = (cand.get("metrics") or {}).get("per_photo")
                if moved:
                    out[f"{tier_name}|{slot}|{cand['id']}"] = sorted(
                        sorted(moved), key=moved.get, reverse=slot == "quality")[:k]
    return out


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
        return html.escape(", ".join(p["tags"]))
    if "scores" in p:
        return ", ".join(f"{html.escape(s)}={v:.2f}" for s, v in sorted(p["scores"].items()) if v is not None)
    return html.escape(str(p.get("state")))


def render_review_html(results, tier_name):
    """One static page per tier, grouped by case; a photo shows once and later cases link to it."""
    tier, manifest = results["tiers"][tier_name], results["manifest"]
    ids = set(tier_ids(manifest, tier_name))
    cols = []   # (slot, label, licence, photos)
    for slot, data in tier["slots"].items():
        for b in data["baseline"]["units"].values():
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

    def photo_block(photo):
        name = photo["id"]
        block = [f"<details id=\"{stem_id(name)}\"><summary>{html.escape(name)}</summary>",
                 f"<p>{html.escape(photo.get('attribution') or '')} [{html.escape(photo.get('licence') or '')}]</p>",
                 "<div class=\"cols\">",
                 f"<div><img loading=\"lazy\" src=\"img/{html.escape(name)}.jpg\" alt=\"{html.escape(name)}\"></div><div>"]
        cells = "".join(f"<td>{_cell_text(photos[name]) if photos.get(name) else '-'}</td>"
                        for _, _, _, photos in cols)
        block.append(f"<table><tr>{head}</tr><tr>{cells}</tr></table>")
        data = tier["slots"]["tagging"]
        base = data["baseline"]["units"][data["baseline"]["primary"]]["photos"].get(name, {})
        for c in data["candidates"]:
            cp = c.get("photos", {}).get(name)
            if cp and "tags" in cp:
                bt, ct = _tag_cells(base.get("tags"), cp.get("tags"))
                block.append(f"<p>tags {html.escape(c['label'])}: baseline {bt} | candidate {ct}</p>")
        for c in (c for d in tier["slots"].values() for c in d["candidates"]):
            ov = c.get("photos", {}).get(name, {}).get("overlay")
            if ov:
                block.append(f"<img loading=\"lazy\" src=\"{html.escape(ov)}\" alt=\"overlay {html.escape(c['label'])}\">")
        block.append("</div></div></details>")
        return "".join(block)

    shown = set()
    for group in rc.GROUPS:
        for case in sorted(c for c, g in manifest["cases"].items() if g == group):
            members = [p for p in manifest["photos"] if p["id"] in ids and case in p["cases"]]
            if not members:
                continue
            parts.append(f"<h2>{html.escape(group)}: {html.escape(case)}</h2>")
            for photo in members:
                if photo["id"] in shown:
                    parts.append(f"<p><a href=\"#{stem_id(photo['id'])}\">{html.escape(photo['id'])}</a> (above)</p>")
                else:
                    shown.add(photo["id"])
                    parts.append(photo_block(photo))
    parts.append("</body></html>")
    return "".join(parts)


def render_index_html(results):
    links = "".join(f"<li><a href=\"review_{html.escape(t)}.html\">{html.escape(t)}</a></li>"
                    for t in sorted(results["tiers"]))
    return (f"<!doctype html><html><head><meta charset=\"utf-8\"><title>Model candidates A/B</title>"
            f"<style>{HTML_CSS}</style></head><body><h1>Model candidates A/B, wave 1</h1><ul>{links}</ul>"
            f"<p><a href=\"report.md\">report.md</a></p></body></html>")


def write_images(run_dir, manifest, results):
    """480 px copies of the photos and the saliency overlays (red baseline, blue candidate)."""
    from PIL import Image
    from utils.image_loading import load_image_from_path
    img_dir = os.path.join(run_dir, "img")
    os.makedirs(img_dir, exist_ok=True)
    thumbs = {}
    for photo in manifest["photos"]:
        try:
            im, _ = load_image_from_path(str(photo_root(manifest["set_dir"]) / photo["path"]))
            if im is None:
                continue
            im = im.convert("RGB")
            im.thumbnail((480, 480))
            im.save(os.path.join(img_dir, photo["id"] + ".jpg"), quality=85)
            thumbs[photo["id"]] = im
        except Exception as e:      # one unreadable photo loses its picture, not the pages
            log.warning("no review image for %s: %s", photo["id"], e)
    for tier_name, tier in results["tiers"].items():
        data = tier["slots"]["saliency"]
        base_photos = data["baseline"]["units"][data["baseline"]["primary"]]["photos"]
        for cand in data["candidates"]:
            for name, p in cand.get("photos", {}).items():
                bp = base_photos.get(name, {})
                if not (p.get("mask") and bp.get("mask") and name in thumbs):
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
                rel = os.path.join("overlays", tier_name, cand["id"], name + ".png")
                os.makedirs(os.path.join(run_dir, os.path.dirname(rel)), exist_ok=True)
                Image.fromarray(canvas.astype(np.uint8)).save(os.path.join(run_dir, rel))
                p["overlay"] = rel.replace("\\", "/")


def write_report(run_dir, manifest, env, pages=True):
    """Analyse the partial files; write results.json and report.md, then the images and review pages."""
    from config.scoring_config import ScoringConfig
    config = ScoringConfig(DEFAULT_CONFIG, validate=False)
    tiers = analyze_run(run_dir, manifest, vocab=set(config.get_tag_vocabulary()))
    results = {"env": env, "manifest": manifest, "tiers": tiers, "second_look": second_look(tiers)}
    write_results_json(os.path.join(run_dir, "results.json"), results)
    with open(os.path.join(run_dir, "report.md"), "w", encoding="utf-8") as f:
        f.write(render_report_md(results))
    if not pages:
        return results
    write_images(run_dir, manifest, results)
    for tier_name in tiers:
        with open(os.path.join(run_dir, f"review_{tier_name}.html"), "w", encoding="utf-8") as f:
            f.write(render_review_html(results, tier_name))
    with open(os.path.join(run_dir, "index.html"), "w", encoding="utf-8") as f:
        f.write(render_index_html(results))
    return results


# --------------------------------------------------------------------------
# Preflight and orchestration
# --------------------------------------------------------------------------

def run_preflight(args):
    """Environment problems that stop a run before it starts."""
    problems = []
    try:
        import transformers
        if not check_transformers_version(transformers.__version__):
            problems.append(f"transformers {transformers.__version__} is outside the range in pyproject.toml")
    except ImportError:
        problems.append("transformers is not importable")
    if _nvml_handle()[1] is None:
        problems.append("NVML not reachable")
    from processing.xmp_export import _resolve_exiftool      # the lookup of the RAW preview fallback
    if not _resolve_exiftool():
        problems.append("exiftool not found: put it on PATH (or exiftool.exe in the repository root)")
    try:
        load_reference_set(args.set_dir, args.limit)
    except SetupError as e:
        problems.append(str(e))
    return problems


def print_matrix():
    rows = []
    for tier_name in TIER_ORDER:
        tier = TIERS[tier_name]
        rows += baseline_rows(tier)
        rows += build_matrix([tier], CANDIDATES)
    print(f"{'tier':<5} {'slot':<9} {'unit':<20} {'role':<10} {'outcome':<20} {'estimate':>8} {'capacity':>8}")
    for r in rows:
        est = "-" if r.estimate_gb is None else f"{r.estimate_gb:.1f}"
        print(f"{r.tier:<5} {r.slot:<9} {r.unit:<20} {r.role:<10} {r.outcome:<20} {est:>8} {r.capacity_gib:>8.1f}")


def missing_weights(jobs):
    """One line per unit of ``jobs`` whose weights are not on disk."""
    return [f"weights not downloaded for {UNITS[unit].label} ({unit})"
            for unit in sorted({j.unit for j in preflight_blocked(jobs)[1]})]


def preflight_blocked(jobs):
    """Split ``jobs`` into (runnable, blocked): a unit whose weights are not on disk is not run."""
    present = {unit: weight_files(unit) is not None for unit in {j.unit for j in jobs}}
    runnable, blocked = [], []
    for job in jobs:
        (runnable if present[job.unit] else blocked).append(job)
    return runnable, blocked


def run_job(args, job, run_dir):
    """Launch one worker; on death record the exit and the last log lines as the unit result."""
    tier = TIERS[job.tier]
    cmd = [sys.executable, os.path.abspath(__file__), "--worker", "--out", run_dir,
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
    key = composite_key(job.tier, job.slot, job.unit)
    manifest = read_manifest(run_dir)
    fingerprint = unit_fingerprint(manifest, tier, job.unit)
    units_path, partial = os.path.join(run_dir, "units.jsonl"), partial_path(os.path.join(run_dir, "results"))
    prior = load_units(run_dir).get(key)
    stale = resume_action(prior, args.resume, True, not changed_parts(prior, fingerprint, True)) == "rerun"
    if stale:               # a worker that dies before doing it must not leave these lines behind
        drop_uncovered(partial, key, 0)
    n_records = n_lines(units_path, key)
    names = job_ids(manifest, job.tier, job.unit)
    lines = [r for r in load_partial_records(partial) if r.get("model") == key]
    covered = (prior or {}).get("n_done", 0) if args.resume and not stale else 0
    had_work = bool(photos_to_score(lines, covered, key, names, not args.no_retry_failed))
    timed_out = False      # not read from the exit code: on Linux -9 is also a worker the system killed
    with open(log_path, "w") as lf:
        try:
            code = subprocess.run(cmd, env=worker_env(os.environ, tier), stdout=lf, stderr=subprocess.STDOUT,
                                  timeout=args.max_minutes_per_candidate * 60 + 600).returncode
        except subprocess.TimeoutExpired:
            code, timed_out = -9, True
    wrote = load_units(run_dir).get(key)
    new = n_lines(units_path, key) > n_records
    if code == 0 or (new and wrote["state"].startswith("failed")):
        return
    if stale and not new:
        wrote = None
    n_have = len(last_records(load_partial_records(partial), names).get(key, {}))
    if wrote and wrote["state"] == "scored" and not wrote.get("timed_out") and n_have == len(names) \
            and n_lines(partial, key) == wrote.get("n_done") and (new or not had_work):     # else an earlier run's
        log.warning("%s: every photo and the unit record were written; exit %s ignored", key, code)
        return
    with open(log_path, errors="replace") as lf:
        tail = "\n".join(lf.read().splitlines()[-8:])
    rec = {"model": key, "tier": job.tier, "slot": job.slot, "unit": job.unit, "error": tail, "libs": lib_versions(),
           "fingerprint": fingerprint}
    wrote_lines = any(r.get("model") == key and r not in lines for r in load_partial_records(partial))
    # the parent's timeout with photos on disk is a partial unit, not a crash; a retry that wrote nothing is one
    if timed_out and n_have and wrote_lines:
        rec.update(state="scored", timed_out=True, unread=not new)     # a killed worker never read its load
    else:
        rec["state"] = "failed:timeout" if timed_out else f"failed:exit-{code}"
    append_partial(units_path, merge_unit_records(wrote, rec))


def describe_env(args=None):
    """Interpreter, library versions, GPU / RAM and what each unit loads (written to env.json)."""
    import platform
    env = {"python": sys.version.split()[0], "platform": platform.platform(), "licensing_policy": "default",
           "seed": SEED, "config_path": DEFAULT_CONFIG, "config_sha256": _file_hash(Path(DEFAULT_CONFIG)),
           "models": {unit: weight_sources(unit) for unit in UNITS}, "libs": lib_versions()}
    if args is not None:
        env["args"] = {k: v for k, v in vars(args).items() if not k.startswith("_")}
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


def prepare_run_dir(run_dir, manifest, resume):
    """Write the manifest. A directory with files in it is taken only by ``--resume`` of the run that
    made it, and nothing in it is deleted."""
    os.makedirs(run_dir, exist_ok=True)
    if os.listdir(run_dir) and not (resume and os.path.exists(os.path.join(run_dir, "manifest.json"))):
        raise SystemExit(f"{run_dir} is not empty: --resume continues the run that made it, else use a new --out.")
    check_manifest(run_dir, manifest, resume)
    if resume:
        other = {version_key(r) for r in load_units(run_dir).values()} - {None, version_key({"libs": lib_versions()})}
        if other:
            raise SystemExit(f"--resume refused: {run_dir} holds units scored with torch/transformers "
                             f"{sorted(map(str, other))}. Use a new --out.")


def run_timing(args, jobs, manifest):
    """Re-score a fixed subset ``--timing-repeats`` times, one run directory per repeat."""
    info = {p["id"]: p for p in manifest["photos"]}
    subset = sample_ids(manifest["photos"], TIMING_SUBSET, manifest["cases"])
    cpu_subset = sample_ids([info[i] for i in manifest["cpu_ids"]], TIMING_SUBSET, manifest["cases"])
    keep = set(subset) | set(cpu_subset)
    small = {**manifest, "photos": [p for p in manifest["photos"] if p["id"] in keep], "cpu_ids": cpu_subset}
    # the CUDA tiers must not also score the CPU-only picks
    cuda = {**small, "photos": [info[i] for i in subset]}
    for repeat in range(1, args.timing_repeats + 1):
        for name, subset_manifest, device in (("cuda", cuda, "cuda"), ("cpu", small, "cpu")):
            chosen = [j for j in jobs if TIERS[j.tier].device == device]
            if not chosen:
                continue
            run_dir = os.path.join(args.out, "timing", f"r{repeat}-{name}")
            prepare_run_dir(run_dir, subset_manifest, args.resume)
            for job in chosen:
                run_job(args, job, run_dir)


def run_all(args):
    manifest = load_reference_set(args.set_dir, args.limit)
    problems = run_preflight(args)
    if problems:
        raise SystemExit("preflight failed:\n  " + "\n  ".join(problems))
    prepare_run_dir(args.out, manifest, args.resume)
    pin_licensing()
    env = describe_env(args)
    with open(os.path.join(args.out, "env.json"), "w", encoding="utf-8") as f:
        json.dump(env, f, indent=2)
    # the download gate runs BEFORE any worker: a blocked unit is marked, the rest of the run and the report go on
    jobs, blocked = preflight_blocked(build_jobs(parse_only(args.only)))
    for problem in missing_weights(blocked):
        log.warning("not run: %s", problem)
    earlier = load_units(args.out)
    for job in blocked:
        key = composite_key(job.tier, job.slot, job.unit)
        fingerprint = unit_fingerprint(manifest, TIERS[job.tier], job.unit)
        same = not changed_parts(earlier.get(key), fingerprint, False)
        if resume_action(earlier.get(key), args.resume, False, same) == "keep":
            log.info("%s: weights gone, its results are kept", key)
            continue
        append_partial(os.path.join(args.out, "units.jsonl"), {
            "model": key, "tier": job.tier, "slot": job.slot, "unit": job.unit, "state": "not-preflighted"})
    for job in jobs:
        run_job(args, job, args.out)
    if args.timing_repeats:
        write_report(args.out, manifest, env, pages=False)     # the repeats take hours and may die
        run_timing(args, jobs, manifest)
    write_report(args.out, manifest, env)
    log.info("report written to %s", args.out)


def build_parser():
    p = argparse.ArgumentParser(description="Model-candidate A/B harness (wave 1).",
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--out", help="run directory (REQUIRED except with --dry-run); the stable resume key")
    p.add_argument("--set-dir", help="reference set built by testdb/make_reference_set.py")
    p.add_argument("--dry-run", action="store_true",
                   help="print the tier x slot x candidate matrix and the missing weights; no model, no writes")
    p.add_argument("--preflight", action="store_true", help="environment, set and downloaded-weights checks")
    p.add_argument("--resume", action="store_true", help="score only what the SAME --out is missing")
    p.add_argument("--no-retry-failed", action="store_true", help="with --resume: keep failed/oom/timeout rows as done")
    p.add_argument("--only", help="filter, e.g. tier=cpu,slot=quality,unit=qrealign_mini")
    p.add_argument("--limit", type=int,
                   help="N photos spread over case groups and formats (smoke only, flagged in the report)")
    p.add_argument("--timing-repeats", type=int, default=0,
                   help=f"re-time each unit this many times on {TIMING_SUBSET} photos")
    p.add_argument("--cap-gib", type=float, default=11.7, help="VRAM cap of the 12gb tier (default: %(default)s)")
    p.add_argument("--max-minutes-per-candidate", type=float, default=MAX_MINUTES_PER_CANDIDATE)
    p.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    p.add_argument("--tier", choices=sorted(TIERS), help=argparse.SUPPRESS)
    p.add_argument("--slot", help=argparse.SUPPRESS)
    p.add_argument("--model", choices=sorted(UNITS), help=argparse.SUPPRESS)
    return p


def parse_args(argv=None):
    p = build_parser()
    args = p.parse_args(argv)
    if not args.dry_run and not args.out:
        p.error("--out is required")
    if not (args.dry_run or args.worker) and not args.set_dir:
        p.error("--set-dir is required")
    for path in (args.out, args.set_dir):
        if path:
            refuse_prod_db(path)
    if args.worker and not (args.tier and args.model):
        p.error("--worker needs --tier and --model")
    return args


def main(argv=None):
    args = parse_args(argv)
    # the 12gb cap is a parent option, handed down to the workers through the tier table
    TIERS["12gb"] = dataclasses.replace(TIERS["12gb"], cap_gib=args.cap_gib)
    if args.dry_run:
        pin_licensing()
        print_matrix()
        if args.set_dir:
            try:
                manifest = load_reference_set(args.set_dir, args.limit)
            except SetupError as e:
                raise SystemExit(str(e))
            print(f"set: {len(manifest['photos'])} photos, {len(manifest['cpu_ids'])} on the CPU tier")
        for line in missing_weights(build_jobs(parse_only(args.only))) or ["every unit's weights are on disk"]:
            print(line)
        return 0
    if args.worker:
        return run_worker(args)
    if args.preflight:
        problems = run_preflight(args) + missing_weights(build_jobs(parse_only(args.only)))
        for problem in problems:
            print("PROBLEM:", problem)
        return 1 if problems else 0
    try:
        run_all(args)
    except SetupError as e:
        raise SystemExit(str(e))
    return 0


if __name__ == "__main__":
    sys.exit(main())
