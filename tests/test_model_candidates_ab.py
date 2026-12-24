"""CPU-only tests for scripts/model_candidates_ab.py (model-candidate A/B harness).

Pure-function surface plus the analysis and report writers over a synthetic run
directory. No model is loaded, nothing is downloaded and the GPU is never touched.
"""

import contextlib
import dataclasses
import hashlib
import importlib.util
import json
import logging
import os
from pathlib import Path
import re
import subprocess
import sys
import threading
import time
import types

import numpy as np
import pytest

import licensing
from optimization import eval_common as ec

_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _load_module():
    spec = importlib.util.spec_from_file_location(
        "model_candidates_ab", os.path.join(_REPO_ROOT, "scripts", "model_candidates_ab.py"))
    module = importlib.util.module_from_spec(spec)
    sys.modules["model_candidates_ab"] = module     # @dataclass resolves its module by name
    spec.loader.exec_module(module)
    return module


mc = _load_module()
_REAL_READ_LOAD = mc.read_load          # the autouse fixture replaces it


@pytest.fixture(autouse=True)
def _pinned_policy(monkeypatch):
    monkeypatch.delenv("FACET_VRAM_PROFILE", raising=False)
    monkeypatch.delenv("FACET_LICENSING_MODE", raising=False)
    yield
    licensing.reset_policy()


@pytest.fixture(autouse=True)
def _quiet_machine(monkeypatch):
    """The real reading blocks 5 s on the CPU counter."""
    monkeypatch.setattr(mc, "read_load", lambda: {"cpu_pct": 1.0, "gpu_util_pct": None, "vram_gib": None})


def _rows(tier_name):
    return {(r.slot, r.unit): r for r in mc.build_matrix([mc.TIERS[tier_name]], mc.CANDIDATES)}


# --- matrix ---

def test_margin_constant_equals_model_manager():
    from models.model_manager import ModelManager
    assert mc.CUDA_PASS_MARGIN_GB == ModelManager._CUDA_PASS_MARGIN_GB


def test_estimates_match_the_planner_tables():
    from models.model_manager import ModelManager
    lite = next(c for c in mc.CANDIDATES if c.unit == "qrealign_lite")
    mini = next(c for c in mc.CANDIDATES if c.unit == "qrealign_mini")
    assert lite.vram_gb == ModelManager.QREALIGN_LITE_VRAM_GB
    assert lite.ram_gb == ModelManager.QREALIGN_LITE_RAM_GB
    assert mini.vram_gb == ModelManager.MODEL_VRAM_REQUIREMENTS["qrealign"]
    assert mini.ram_gb == ModelManager.MODEL_RAM_REQUIREMENTS["qrealign"]
    four_b = next(c for c in mc.CANDIDATES if c.unit == "qwen3_5_4b")
    assert four_b.vram_gb == ModelManager.MODEL_VRAM_REQUIREMENTS["qwen3_5_4b_tagger"]


def test_capacity_is_cap_minus_margin_and_cpu_budget():
    assert mc.tier_capacity(mc.TIERS["8gb"]) == pytest.approx(4.5)
    assert mc.tier_capacity(mc.TIERS["12gb"]) == pytest.approx(8.7)
    assert mc.tier_capacity(mc.TIERS["16gb"]) == pytest.approx(13.0)
    assert mc.tier_capacity(mc.TIERS["cpu"]) == 8.0


def test_matrix_golden_table():
    golden = {
        "cpu": {("quality", "qrealign_mini"): "run", ("quality", "qrealign_lite"): "skip:over-capacity",
                ("tagging", "qwen3_5_0_8b"): "run", ("saliency", "birefnet_hr"): "skip:over-capacity",
                ("tagging", "minicpm_v4_7_1b"): "run", ("tagging", "minicpm_v4_7_1b_s9"): "run",
                ("saliency", "birefnet_v2_lite"): "run", ("saliency", "birefnet_lite"): "run",
                ("saliency", "birefnet_dynamic_512"): "run"},
        "8gb": {("quality", "qrealign_mini"): "run", ("quality", "qrealign_lite"): "skip:over-capacity", ("tagging", "qwen3_5_0_8b"): "run",
                ("saliency", "birefnet_hr"): "skip:over-capacity",
                ("tagging", "minicpm_v4_7_1b"): "run", ("tagging", "minicpm_v4_7_1b_s9"): "run",
                ("saliency", "birefnet_v2_lite"): "run", ("saliency", "birefnet_lite"): "run"},
        "12gb": {("quality", "qrealign_mini"): "run", ("quality", "qrealign_lite"): "skip:over-capacity",
                 ("tagging", "qwen3_5_4b"): "skip:over-capacity", ("tagging", "qwen3_5_0_8b"): "run",
                 ("saliency", "birefnet_hr"): "skip:over-capacity",
                 ("tagging", "minicpm_v4_7_1b"): "run", ("tagging", "minicpm_v4_7_1b_s9"): "run",
                 ("saliency", "birefnet_v2_lite"): "run"},
        "16gb": {("quality", "qrealign_mini"): "run", ("quality", "qrealign_lite"): "run",
                 ("tagging", "qwen3_5_4b"): "run", ("tagging", "qwen3_5_0_8b"): "run",
                 ("saliency", "birefnet_hr"): "run",
                 ("tagging", "minicpm_v4_7_1b"): "run", ("tagging", "minicpm_v4_7_1b_s9"): "run",
                 ("saliency", "birefnet_v2_lite"): "run", ("saliency", "birefnet_v2_hrsod"): "run"},
    }
    for tier, expected in golden.items():
        assert {k: r.outcome for k, r in _rows(tier).items()} == expected, tier


def test_matrix_roles_and_mini_placement():
    for tier in ("cpu", "8gb", "12gb", "16gb"):
        assert ("quality", "qrealign_mini") in _rows(tier)     # off by default: a candidate, not a baseline
        assert "qrealign_mini" not in mc.BASELINES[tier]["quality"]
        assert mc.EXPECTED_TIER.get(tier, (None, False))[1] is False


def test_matrix_single_rule_follows_the_margin(monkeypatch):
    monkeypatch.setattr(mc, "ATTEMPT_MARGIN_GB", 2.0)
    assert _rows("12gb")[("saliency", "birefnet_hr")].outcome == "run"   # 10.5 <= 8.7 + 2.0


# --- tag metrics ---

def test_jaccard_cases():
    assert mc.jaccard(["a", "b"], ["b", "a"]) == 1.0
    assert mc.jaccard(["a"], ["b"]) == 0.0
    assert mc.jaccard([], []) == 1.0
    assert mc.jaccard(["a", "b", "c"], ["b", "c", "d"]) == pytest.approx(0.5)


def test_tag_set_stats_precision_recall_asymmetry():
    base = [["a", "b", "c", "d"], ["x"]]
    cand = [["a", "b"], ["x", "y"]]
    s = mc.tag_set_stats(base, cand)
    assert s["precision"] == pytest.approx(3 / 4)       # candidate tags the baseline also has
    assert s["recall"] == pytest.approx(3 / 5)
    assert s["mean_tags_base"] == 2.5 and s["mean_tags_cand"] == 2.0
    assert s["jaccard_mean"] == pytest.approx((0.5 + 0.5) / 2)


def test_tag_set_stats_both_empty_is_defined_and_counted():
    s = mc.tag_set_stats([[], ["a"]], [[], ["a"]])
    assert s["jaccard_per_photo"] == [1.0, 1.0] and s["both_empty"] == 1 and s["empty_tag_photos"] == 1


def test_tag_set_stats_vocabulary_restriction():
    s = mc.tag_set_stats([["a", "zzz"]], [["a", "qqq"]], vocab={"a"})
    assert s["jaccard_per_photo"] == [1.0]


# --- saliency metrics ---

def _mask(h, w, box):
    m = np.zeros((h, w), dtype=np.uint8)
    y0, y1, x0, x1 = box
    m[y0:y1, x0:x1] = 255
    return m


def _iou(a, b):
    return mc.packed_iou(mc.mask_summary(a)[0], mc.mask_summary(b)[0])


def test_mask_iou_identical_disjoint_empty():
    a = _mask(100, 100, (10, 50, 10, 50))
    assert _iou(a, a) == 1.0
    assert _iou(a, _mask(100, 100, (60, 90, 60, 90))) == 0.0
    z = np.zeros((40, 40), dtype=np.uint8)
    assert _iou(z, z) == 1.0


def test_mask_iou_resizes_to_common_grid():
    small = _mask(100, 100, (0, 50, 0, 100))
    big = _mask(400, 400, (0, 200, 0, 400))
    assert _iou(small, big) == pytest.approx(1.0)


def test_bbox_iou_known_boxes():
    assert mc.bbox_iou([0, 0, 0.5, 0.5], [0, 0, 0.5, 0.5]) == 1.0
    assert mc.bbox_iou([0, 0, 0.5, 0.5], [0.5, 0.5, 1, 1]) == 0.0
    assert mc.bbox_iou([0, 0, 1, 1], [0, 0, 0.5, 1]) == pytest.approx(0.5)


def test_bbox_agreement_counts_missing_subjects():
    base = [[0, 0, 1, 1], [0, 0, 1, 1], None, None]
    cand = [[0, 0, 1, 1], None, [0, 0, 1, 1], None]
    r = mc.bbox_agreement(base, cand)
    assert (r["both_found"], r["one_found"], r["neither_found"]) == (1, 2, 1)
    assert r["fraction"] == pytest.approx(2 / 4)     # a one-sided miss is a disagreement, never dropped


# --- correlation ---

def test_correlate_moved_to_eval_common():
    assert not hasattr(mc, "_correlate")
    srcc, plcc = ec.correlate([1.0, 2.0, 3.0, 4.0], [2.0, 4.0, 6.0, 8.0])
    assert srcc == pytest.approx(1.0) and plcc == pytest.approx(1.0)
    assert ec.correlate([1.0, 1.0, 1.0], [1.0, 2.0, 3.0]) == (None, None)
    assert ec.correlate([1.0, 2.0], [1.0, 2.0]) == (None, None)


def _anchored(n=40, seed=3):
    rng = np.random.default_rng(seed)
    anchor = rng.normal(size=n)
    base = anchor + rng.normal(scale=0.5, size=n)
    return anchor, base, rng


def test_bootstrap_diff_identity_is_exactly_zero():
    anchor, base, _ = _anchored()
    assert mc.bootstrap_srcc_diff_ci(base, base, [anchor]) == (0.0, 0.0)


def test_bootstrap_diff_noisy_copy_upper_bound_nonnegative():
    anchor, base, rng = _anchored()
    cand = base + rng.normal(scale=0.01, size=len(base))
    lo, hi = mc.bootstrap_srcc_diff_ci(cand, base, [anchor])
    assert hi >= 0 and lo <= hi


def test_bootstrap_diff_reversed_rank_is_negative():
    anchor, base, _ = _anchored()
    lo, hi = mc.bootstrap_srcc_diff_ci(-base, base, [anchor])
    assert hi < 0


def test_bootstrap_diff_deterministic_and_global_rng_untouched():
    anchor, base, rng = _anchored()
    cand = base + rng.normal(scale=0.4, size=len(base))
    np.random.seed(123)
    before = np.random.get_state()[1].copy()
    first = mc.bootstrap_srcc_diff_ci(cand, base, [anchor])
    second = mc.bootstrap_srcc_diff_ci(cand, base, [anchor])
    assert first == second
    assert mc.bootstrap_srcc_diff_ci(cand, base, [anchor], seed=7) != first
    assert (np.random.get_state()[1] == before).all()


def test_bootstrap_diff_resamples_photos_jointly():
    # candidate == anchor, baseline == a different ordering: the difference is large and positive
    # only if candidate, baseline and anchor are resampled with the SAME indices.
    anchor, base, _ = _anchored(30)
    lo, hi = mc.bootstrap_srcc_diff_ci(anchor, base[::-1].copy(), [anchor])
    assert lo > 0.5 and hi <= 2.0


def test_bootstrap_diff_too_few_photos():
    assert mc.bootstrap_srcc_diff_ci([1, 2], [1, 2], [[1, 2]]) == (None, None)


# --- failure counting ---

@pytest.mark.parametrize("message", [
    "OOM on batch of 4, falling back to sequential...",
    "OOM on single image, skipping...",
    "Saliency batch reduced to 2 after out-of-memory",
    "CUDA out of memory. Tried to allocate 2.00 GiB",
])
def test_oom_matcher_real_texts(message):
    assert mc.is_oom_message(message)


def test_oom_matcher_ignores_other_warnings_and_handler_counts():
    assert not mc.is_oom_message("Loading CLIP model (open_clip)...")
    handler = mc.OomLogHandler()
    logger = logging.getLogger("facet.test_oom")
    logger.addHandler(handler)
    try:
        logger.warning("OOM on batch of %d, falling back to sequential...", 4)
        logger.warning("something unrelated")
        logger.info("OOM on single image, skipping...")        # below WARNING: not counted
    finally:
        logger.removeHandler(handler)
    assert handler.events == 1


# --- tier config ---

@pytest.mark.parametrize("tier,expected", [
    ("cpu", ("legacy", "ViT-L-14", False)),
    ("8gb", ("8gb", "ViT-L-14", False)),
    ("12gb", ("12gb", "google/siglip2-so400m-patch16-naflex", False)),
    ("16gb", ("16gb", "google/siglip2-so400m-patch16-naflex", False)),
])
def test_tier_config_resolves_intended_stack(tier, expected):
    config = mc.build_tier_config(mc.TIERS[tier].profile)
    facts = mc.assert_tier_config(config, mc.TIERS[tier].profile)
    assert (facts["profile"], facts["clip_model"], facts["qrealign_extended"]) == expected
    assert facts["qrealign_size"] == "mini"
    assert facts["tag_params"] == [0.08, 5]


def test_tier_config_ignores_env_and_does_not_write(monkeypatch, tmp_path):
    monkeypatch.setenv("FACET_VRAM_PROFILE", "8gb")             # would win if the harness read it
    before = hashlib.sha256(open(mc.DEFAULT_CONFIG, "rb").read()).hexdigest()
    config = mc.build_tier_config("12gb")
    assert config._resolved_vram_profile() == "12gb"
    assert config.get_clip_config()["model_name"].startswith("google/siglip2")
    assert hashlib.sha256(open(mc.DEFAULT_CONFIG, "rb").read()).hexdigest() == before


def test_lite_variant_sets_qrealign_size_only():
    config = mc.build_tier_config("16gb", qrealign_size="lite")
    assert config.get_qrealign_size() == "lite"
    assert mc.assert_tier_config(config, "16gb", "lite")["qrealign_size"] == "lite"
    with pytest.raises(AssertionError):
        mc.assert_tier_config(config, "16gb")                       # expecting mini must fail


def test_licensing_mode_env_cannot_change_the_policy(monkeypatch):
    monkeypatch.setenv("FACET_LICENSING_MODE", "commercial")
    assert mc.pin_licensing().mode == "default"


def test_2b_baseline_settings_equal_the_shipped_block():
    config = mc.build_tier_config("16gb")
    with open(mc.DEFAULT_CONFIG) as f:
        shipped = json.load(f)["models"]
    assert mc.vlm_settings(config, "qwen3_5_2b") == shipped["qwen3_5_2b"]
    assert mc.vlm_settings(config, "qwen3_5_4b") == shipped["qwen3_5_4b"]
    assert mc.vlm_settings(config, "qwen3_5_0_8b", "cpu")["torch_dtype"] == "float32"
    assert mc.vlm_settings(config, "qwen3_5_0_8b", "cuda")["torch_dtype"] == "bfloat16"


def test_no_tagging_models_entry_for_0_8b():
    from processing.routing import TAGGING_MODELS
    assert "qwen3.5-0.8b" not in TAGGING_MODELS


def test_worker_env_never_sets_vram_profile():
    base = {"FACET_VRAM_PROFILE": "8gb", "PATH": "x"}
    cpu = mc.worker_env(base, mc.TIERS["cpu"])
    assert "FACET_VRAM_PROFILE" not in cpu and cpu["FACET_DEVICE"] == "cpu" and cpu["CUDA_VISIBLE_DEVICES"] == ""
    gpu = mc.worker_env(base, mc.TIERS["12gb"])
    assert gpu["FACET_DEVICE"] == "cuda" and "CUDA_VISIBLE_DEVICES" not in gpu and "FACET_VRAM_PROFILE" not in gpu


# --- offload ---

def test_offload_detection():
    assert mc.offload_detected({"model.layers.0": 0, "lm_head": "cpu"})
    assert mc.offload_detected({"a": "disk"})
    assert not mc.offload_detected({"a": 0, "b": "cuda:0"})
    assert not mc.offload_detected(None)


# --- winner rule ---

def _ok(**over):
    facts = {"state": "scored", "n_failed": 0, "fits": True, "cost_ratio": 1.0, "task_ci_hi": {"aesthetic": 0.0},
             "jaccard_ci_hi": 0.3, "empty_tag_photos": 0,
             "bbox_ci_hi": 0.9, "mask_iou_ci_hi": 0.85}
    facts.update(over)
    return facts


def test_verdict_quality_boundary():
    assert mc.verdict("quality", _ok(task_ci_hi={"aesthetic": 0.0, "quality": 0.0}))["verdict"] == "ADVANCE"
    just_below = mc.verdict("quality", _ok(task_ci_hi={"aesthetic": 0.0, "quality": -1e-9}))
    assert just_below == {"verdict": "HOLD", "reasons": ["worse-agreement"]}


def test_verdict_tagging_boundaries():
    assert mc.verdict("tagging", _ok(jaccard_ci_hi=0.30))["verdict"] == "ADVANCE"
    assert mc.verdict("tagging", _ok(jaccard_ci_hi=0.2999))["reasons"] == ["low-overlap"]


def test_verdict_saliency_boundaries():
    assert mc.verdict("saliency", _ok())["verdict"] == "ADVANCE"
    assert mc.verdict("saliency", _ok(bbox_ci_hi=0.899))["reasons"] == ["subjects-differ"]
    assert mc.verdict("saliency", _ok(mask_iou_ci_hi=0.849))["reasons"] == ["subjects-differ"]


@pytest.mark.parametrize("slot,limit", [("quality", 3.0), ("tagging", 2.0), ("saliency", 4.0)])
def test_verdict_cost_multiple_boundary(slot, limit):
    assert mc.verdict(slot, _ok(cost_ratio=limit))["verdict"] == "ADVANCE"
    assert mc.verdict(slot, _ok(cost_ratio=limit + 0.01)) == {"verdict": "HOLD", "reasons": ["slow"]}


def test_verdict_reject_vs_hold_split():
    assert mc.verdict("quality", _ok(offload=True)) == {"verdict": "REJECT", "reasons": ["offload"]}
    assert mc.verdict("quality", _ok(fits=False))["reasons"] == ["over-budget"]
    assert mc.verdict("quality", _ok(state="failed:oom"))["verdict"] == "REJECT"


def test_verdict_recovered_oom_caps_at_hold():
    assert mc.verdict("quality", _ok(oom_events=2)) == {"verdict": "HOLD", "reasons": ["needs-oom-fallback"]}


def test_verdict_partial_cannot_advance():
    r = mc.verdict("quality", _ok(state="partial:30/49", timed_out=True))
    assert r["verdict"] == "REJECT" and "timeout" in r["reasons"][0]


def test_verdict_a_unit_that_did_not_run_is_skipped():
    for state in ("skipped:over-capacity", "not-preflighted", "not-run"):
        assert mc.verdict("quality", {"state": state}) == {"verdict": "SKIPPED", "reasons": [state]}


def test_fits_budget():
    t = mc.TIERS["12gb"]
    assert mc.fits_budget(t, 8.69, 12.29, None)                         # at pass capacity, inside cap + allowance
    assert not mc.fits_budget(t, 8.71, 5.0, None)
    assert not mc.fits_budget(t, 5.0, 12.31, None)
    assert not mc.fits_budget(t, None, 5.0, None)
    assert mc.fits_budget(mc.TIERS["cpu"], None, None, 8.0)
    assert not mc.fits_budget(mc.TIERS["cpu"], None, None, 8.1)


def _row(name, commercial, diff, ci, verdict="ADVANCE"):
    return {"id": name, "verdict": verdict, "commercial": commercial, "diff": diff, "diff_ci": ci}


def test_tie_break_prefers_permissive_when_cis_contain_zero():
    rows = [_row("nc", "no", 0.02, [-0.1, 0.1]), _row("ok", "yes", 0.01, [-0.1, 0.1])]
    assert mc.pick_winner(rows, "no") == {"id": "ok", "commercial_mode_replacement_candidate": True}


def test_tie_break_does_not_override_a_clear_winner_or_hold():
    clear = [_row("nc", "no", 0.2, [0.11, 0.3]), _row("ok", "yes", 0.01, [-0.1, 0.1])]
    assert mc.pick_winner(clear, "yes")["id"] == "nc"
    worse = [_row("nc", "no", 0.02, [-0.1, 0.1]), _row("ok", "yes", -0.3, [-0.4, -0.2], verdict="HOLD")]
    assert mc.pick_winner(worse, "yes")["id"] == "nc"
    assert mc.pick_winner([_row("x", "yes", 0.0, [0, 0], verdict="HOLD")], "yes") is None


def test_no_replacement_flag_when_baseline_is_permissive():
    assert mc.pick_winner([_row("ok", "yes", 0.0, [-0.1, 0.1])], "yes")["commercial_mode_replacement_candidate"] is False


# --- licence lookup ---

def test_every_unit_resolves_a_licence():
    for unit in mc.UNITS:
        assert mc.unit_licence(unit)["commercial"] in ("yes", "no", "unclear")


def test_local_entries_are_marked_and_disjoint_from_the_registry():
    assert not set(mc.LOCAL_LICENCES) & set(licensing.COMPONENTS)
    assert mc.licence_for("qwen3_5_0_8b")["source"] == "local*"
    assert mc.licence_for("birefnet")["source"] == "registry"


def test_baseline_licence_classes():
    assert mc.unit_licence("topiq")["commercial"] == "no"
    assert mc.unit_licence("liqe")["commercial"] == "no"
    assert mc.unit_licence("qrealign_lite")["commercial"] == "yes"
    assert mc.unit_licence("clip_mlp")["commercial"] == "unclear"


def test_unknown_licence_raises():
    with pytest.raises(KeyError):
        mc.licence_for("not-a-model")


# --- resume ---

def test_composite_key_format():
    assert mc.composite_key("cpu", "quality", "qrealign_mini") == "cpu|quality|qrealign_mini"


def _rec(tier, slot, unit, path, state="ok"):
    return {"model": mc.composite_key(tier, slot, unit), "path": path, "state": state}


def test_filter_todo_skips_only_the_exact_key():
    records = [_rec("cpu", "quality", "liqe", "a.jpg"), _rec("16gb", "quality", "liqe", "b.jpg")]
    done = mc.resume_done_keys(records)
    sample = [("a.jpg", 0), ("b.jpg", 0)]
    assert ec.filter_todo(sample, mc.composite_key("cpu", "quality", "liqe"), done) == ["b.jpg"]
    assert ec.filter_todo(sample, mc.composite_key("cpu", "quality", "topiq"), done) == ["a.jpg", "b.jpg"]


def test_failed_rows_are_retried_unless_no_retry():
    records = [_rec("cpu", "quality", "liqe", "a.jpg", "failed"), _rec("cpu", "quality", "liqe", "b.jpg", "oom"),
               _rec("cpu", "quality", "liqe", "c.jpg", "timeout"), _rec("cpu", "quality", "liqe", "d.jpg")]
    key = mc.composite_key("cpu", "quality", "liqe")
    sample = [(n, 0) for n in ("a.jpg", "b.jpg", "c.jpg", "d.jpg")]
    assert ec.filter_todo(sample, key, mc.resume_done_keys(records)) == ["a.jpg", "b.jpg", "c.jpg"]
    assert ec.filter_todo(sample, key, mc.resume_done_keys(records, retry_failed=False)) == []


def test_last_records_ignores_out_of_manifest_photos():
    records = [_rec("cpu", "quality", "liqe", "old.jpg"), _rec("cpu", "quality", "liqe", "a.jpg", "failed"),
               _rec("cpu", "quality", "liqe", "a.jpg", "ok")]
    got = mc.last_records(records, ["a.jpg"])
    assert list(got[mc.composite_key("cpu", "quality", "liqe")]) == ["a.jpg"]
    assert got[mc.composite_key("cpu", "quality", "liqe")]["a.jpg"]["state"] == "ok"      # the retry wins


def test_out_is_required_but_not_for_dry_run():
    with pytest.raises(SystemExit):
        mc.parse_args([])
    assert mc.parse_args(["--dry-run"]).out is None
    with pytest.raises(SystemExit):
        mc.parse_args(["--out", "x"])                        # no --set-dir
    assert mc.parse_args(["--set-dir", "s", "--out", "x"]).out == "x"


def _reference(tmp_path, photos, cases=None, digest=None):
    """A mini reference set on disk: manifest, lock and one small file per photo."""
    cases = cases or {c: "technical" for p in photos for c in p["cases"]}
    manifest = {"cases": {c: {"group": g} for c, g in cases.items()}, "photos": photos, "pairs": []}
    set_dir = tmp_path / "set"
    for p in photos:
        target = set_dir / "photos" / p["path"]
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"x")
    (set_dir / "manifest.lock.json").write_text(
        json.dumps({"file_level_digest": digest or mc.rc.file_level_digest(manifest)}))
    path = tmp_path / "reference_set.json"
    path.write_text(json.dumps(manifest))
    return str(set_dir), str(path)


def _photo(pid, path=None, fmt="jpeg", cases=("c",), **extra):
    return {"id": pid, "path": path or f"{pid}.jpg", "format": fmt, "cases": list(cases),
            "attribution": f"by {pid}", "licence": "CC0-1.0", **extra}


def test_reference_set_skips_unscored_and_keeps_same_basenames_apart(tmp_path):
    set_dir, path = _reference(tmp_path, [_photo("a", "one/x.jpg"), _photo("b", "two/x.jpg"),
                                          _photo("raw", "one/x.dng", "dng", scored=False)])
    manifest = mc.load_reference_set(set_dir, manifest_path=path)
    assert [p["id"] for p in manifest["photos"]] == ["a", "b"]
    assert [p["path"] for p in manifest["photos"]] == ["one/x.jpg", "two/x.jpg"]


def test_reference_set_counts_the_scored_photos_before_the_limit(tmp_path):
    set_dir, ref = _reference(tmp_path, [_photo(f"p{i}", path=f"{i}.jpg") for i in range(5)])
    manifest = mc.load_reference_set(set_dir, limit=2, manifest_path=ref)
    assert (manifest["n_scored"], len(manifest["photos"])) == (5, 2)


def test_reference_set_refuses_a_wrong_lock_and_a_missing_file(tmp_path):
    set_dir, path = _reference(tmp_path, [_photo("a")], digest="other")
    with pytest.raises(mc.SetupError, match="file_level_digest"):
        mc.load_reference_set(set_dir, manifest_path=path)
    set_dir, path = _reference(tmp_path / "b", [_photo("a")])
    os.remove(os.path.join(set_dir, "photos", "a.jpg"))
    with pytest.raises(mc.SetupError, match="missing"):
        mc.load_reference_set(set_dir, manifest_path=path)


def test_manifest_mismatch_aborts_resume(tmp_path):
    set_dir, path = _reference(tmp_path, [_photo("a"), _photo("b")])
    run = tmp_path / "run"
    run.mkdir()
    first = mc.load_reference_set(set_dir, manifest_path=path)
    mc.check_manifest(str(run), first, resume=False)
    mc.check_manifest(str(run), first, resume=True)               # same set: fine
    with pytest.raises(SystemExit, match="differs"):
        mc.check_manifest(str(run), mc.load_reference_set(set_dir, limit=1, manifest_path=path), resume=True)


def test_limit_spreads_over_groups_and_formats_with_a_raw_and_a_heic():
    manifest = mc.rc.load_manifest()
    groups = {c: v["group"] for c, v in manifest["cases"].items()}
    photos = [p for p in manifest["photos"] if p.get("scored") is not False]
    ids = mc.sample_ids(photos, 12, groups)
    chosen = [p for p in photos if p["id"] in ids]
    assert len(ids) == 12 and ids == mc.sample_ids(list(reversed(photos)), 12, groups)[::-1]
    assert any(p["format"] in mc.RAW_FORMATS for p in chosen)
    assert any(p["format"] in mc.HEIC_FORMATS for p in chosen)
    # the forced RAW and HEIC picks can share a group, which costs one group out of 12 draws
    assert len({groups[c] for p in chosen for c in p["cases"]}) >= len(set(groups.values())) - 1
    assert len({p["format"] for p in chosen}) >= 4
    assert len(mc.sample_ids(photos, len(photos) + 5, groups)) == len(photos)


def test_cpu_tier_takes_one_photo_per_filled_case():
    photos = [_photo("a", cases=("x", "y")), _photo("b", cases=("x",)), _photo("r", fmt="raf", cases=("z",)),
              _photo("s", cases=("z",)), _photo("y2", cases=("y",))]
    assert mc.one_per_case(photos) == ["a", "s"]                  # shared picks count once; RAF last
    manifest = {"photos": photos, "cpu_ids": ["a", "s"]}
    assert mc.tier_ids(manifest, "cpu") == ["a", "s"] and len(mc.tier_ids(manifest, "16gb")) == 5


def test_parse_only():
    only = mc.parse_only("tier=cpu,slot=quality")
    assert only["tier"] == {"cpu"} and only["slot"] == {"quality"}
    with pytest.raises(ValueError):
        mc.parse_only("nonsense")


def test_build_jobs_order_and_filter():
    jobs = mc.build_jobs()
    assert jobs[0].tier == "16gb" and jobs[0].role == "baseline"
    assert [j.unit for j in jobs if j.tier == "8gb" and j.role == "candidate"] == [
        "qrealign_mini", "birefnet_v2_lite", "birefnet_lite", "qwen3_5_0_8b", "minicpm_v4_7_1b", "minicpm_v4_7_1b_s9"]
    assert not any(j.unit == "birefnet_hr" and j.tier in ("cpu", "8gb") for j in jobs)
    only = mc.build_jobs(mc.parse_only("tier=cpu,slot=quality"))
    assert {j.tier for j in only} == {"cpu"} and {j.slot for j in only} == {"quality"}
    assert [j.unit for j in only if j.role == "candidate"] == ["qrealign_mini"]


# --- safety ---

@pytest.mark.parametrize("path", ["photo_scores_pro.db", "./PHOTO_SCORES_PRO.DB", "D:\\x\\Photo_Scores_Pro.db",
                                  "/srv/lib/photo_scores_pro.db"])
def test_refuse_prod_db_any_spelling(path):
    with pytest.raises(ValueError):
        mc.refuse_prod_db(path)


def test_refuse_prod_db_accepts_a_copy():
    assert mc.refuse_prod_db("/tmp/copy.db") == "/tmp/copy.db"


def test_prod_db_is_refused_as_a_run_directory():
    with pytest.raises(ValueError):
        mc.parse_args(["--set-dir", "s", "--out", "x/photo_scores_pro.db"])


def test_transformers_range_comes_from_pyproject(tmp_path):
    toml = tmp_path / "pyproject.toml"
    toml.write_text('dependencies = [\n    "transformers>=5.3.0,<5.26",\n]\n')
    assert mc.check_transformers_version("5.25.0", toml) and mc.check_transformers_version("5.3.0", toml)
    assert not mc.check_transformers_version("5.26.0", toml) and not mc.check_transformers_version("5.2.9", toml)
    assert isinstance(mc.check_transformers_version("5.20.2"), bool)          # the real file parses


# --- cap_free_bytes ---

def test_cap_free_bytes_boundaries():
    g = 1024 ** 3
    assert mc.cap_free_bytes(10 * g, 3 * g, 1 * g) == 8 * g
    assert mc.cap_free_bytes(10 * g, 20 * g, 1 * g) == 0          # clamped at zero
    assert mc.cap_free_bytes(10 * g, 1 * g, 3 * g) == 10 * g      # used below the baseline: nothing charged
    assert mc.cap_free_bytes(10 * g, 11 * g, 1 * g) == 0


# --- analysis + report over a synthetic run ---

NAMES = [f"p{i:02d}.jpg" for i in range(10)]


def _manifest(names=NAMES, cases=None, set_dir="x", formats=None):
    """A run manifest; ``cases`` maps an id to its case list (default: all in one case)."""
    cases = cases or {n: ["all"] for n in names}
    return {"set_dir": set_dir, "limit": None, "hash": "h", "cpu_ids": list(names),
            "cases": {c: "technical" for cs in cases.values() for c in cs},
            "photos": [{"id": n, "path": n, "format": (formats or {}).get(n, "jpeg"), "cases": cases[n],
                        "attribution": f"by {n}", "licence": "CC0-1.0"} for n in names]}


def _candidate(tiers, slot, unit, tier="16gb"):
    return next(c for c in tiers[tier]["slots"][slot]["candidates"] if c["id"] == unit)


def _add_unit(run, tier, slot, unit, names, values, latency=1.0, warmup=0, **unit_fields):
    """One unit's photo records and its unit record; ``values(i, name)`` is None for a failed photo."""
    key = mc.composite_key(tier, slot, unit)
    ids = {"model": key, "tier": tier, "slot": slot, "unit": unit}
    for i, name in enumerate(names):
        got = values(i, name)
        ec.append_partial(ec.partial_path(str(run / "results")),
                          {**ids, "path": name, "state": "failed" if got is None else "ok", "values": got or {},
                           "latency_s": latency(i) if callable(latency) else latency, "warmup": i < warmup})
    ec.append_partial(str(run / "units.jsonl"), {
        **ids, "state": "scored", "max_reserved_gib": 1.0, "nvml_peak_gib": 1.0, "rss_peak_gib": 2.0,
        "oom_events": 0, "offload": False, "timed_out": False, "load_readings": [QUIET], **unit_fields})


def _repeat_folder(run, r, names):
    """The directory of CUDA timing repeat ``r``, with the manifest every run directory holds."""
    folder = run / "timing" / f"r{r}-cuda"
    folder.mkdir(parents=True)
    (folder / "manifest.json").write_text(json.dumps(_manifest(names)))
    return folder


def _edit_units(run, mutate):
    """Rewrite ``units.jsonl`` after ``mutate(records)``."""
    units = ec.load_partial_records(str(run / "units.jsonl"))
    mutate(units)
    (run / "units.jsonl").write_text("".join(json.dumps(u) + "\n" for u in units))


def _write_run(tmp_path, bad_candidate=False):
    from PIL import Image
    run = tmp_path / "run"
    run.mkdir()
    manifest = _manifest()
    rng = np.random.default_rng(1)
    truth = rng.normal(size=len(NAMES))

    def add_unit(tier, slot, unit, per_photo, **extra):
        _add_unit(run, tier, slot, unit, NAMES, per_photo, latency=lambda i: 1.5 if i == 0 else 1.0, warmup=2,
                  load_s=2.0, max_reserved_gib=5.0, nvml_peak_gib=6.0, rss_peak_gib=3.0, **extra)

    def sig(name, f):
        return lambda i, n: {"signals": {name: f(i)}}

    noise = lambda scale: rng.normal(scale=scale, size=len(NAMES))   # noqa: E731
    topiq = truth + noise(0.3)
    add_unit("16gb", "quality", "topiq", lambda i, n: {"signals": {"aesthetic": float(topiq[i]),
                                                                   "quality_score": float(topiq[i])}})
    iaa = truth + noise(0.3)
    add_unit("16gb", "quality", "topiq_iaa", sig("aesthetic_iaa", lambda i: float(iaa[i])))
    liqe = truth + noise(0.3)
    add_unit("16gb", "quality", "liqe", sig("liqe_score", lambda i: float(liqe[i])))
    mini = truth + noise(0.3)
    add_unit("16gb", "quality", "qrealign_mini", lambda i, n: {"signals": {"qrealign_aesthetic": float(mini[i]),
                                                                          "qrealign_quality": float(mini[i])}})
    lite = truth + noise(0.3)
    add_unit("16gb", "quality", "qrealign_lite", lambda i, n: {"signals": {"qrealign_aesthetic": float(lite[i]),
                                                                          "qrealign_quality": float(lite[i])}})
    add_unit("16gb", "tagging", "qwen3_5_2b", lambda i, n: {"tags": ["a", "b", "c", "<script>alert(1)</script>"]})
    add_unit("16gb", "tagging", "qwen3_5_4b", lambda i, n: {"tags": ["a", "b", "d"]},
             offload=bad_candidate)

    def masks(unit, box):
        def make(i, n):
            folder = run / "masks" / "16gb" / unit
            folder.mkdir(parents=True, exist_ok=True)
            rel = f"masks/16gb/{unit}/{n}.png"
            Image.fromarray(_mask(64, 64, box)).save(run / rel)
            return {"scores": {"subject_sharpness": float(i), "subject_prominence": 0.3,
                               "subject_placement": 0.5, "bg_separation": float(i % 3)},
                    "bbox": [0.1, 0.1, 0.7, 0.7], "mask": rel}
        return make
    add_unit("16gb", "saliency", "birefnet_dynamic", masks("birefnet_dynamic", (6, 40, 6, 40)))
    add_unit("16gb", "saliency", "birefnet_hr", masks("birefnet_hr", (6, 40, 6, 40)))
    return run, manifest


def test_analyze_run_states_metrics_and_verdicts(tmp_path):
    run, manifest = _write_run(tmp_path)
    tiers = mc.analyze_run(str(run), manifest, vocab={"a", "b", "c", "d"})
    lite = _candidate(tiers, "quality", "qrealign_lite")
    assert lite["state"] == "scored" and lite["verdict"] in ("ADVANCE", "HOLD")
    assert set(lite["metrics"]["tasks"]) == {"aesthetic", "quality"}
    assert lite["metrics"]["tasks"]["aesthetic"]["anchors"] == ["aesthetic_iaa"]    # aesthetic is the baseline
    assert lite["metrics"]["tasks"]["quality"]["anchors"] == ["liqe_score"]      # as is quality_score
    assert lite["cost"]["median_s"] == 1.0 and lite["cost"]["n_warmup"] == 2     # warm-up excluded
    four_b = _candidate(tiers, "tagging", "qwen3_5_4b")
    assert four_b["metrics"]["jaccard_mean"] == pytest.approx(0.5) and four_b["verdict"] == "ADVANCE"
    hr = _candidate(tiers, "saliency", "birefnet_hr")
    assert hr["metrics"]["iou_mean"] == 1.0 and hr["diff"] == 1.0 and hr["verdict"] == "ADVANCE"
    # a unit that never ran is reported, not dropped
    assert tiers["12gb"]["slots"]["quality"]["candidates"][0]["state"] == "not-run"


def test_offload_rejects_the_candidate(tmp_path):
    run, manifest = _write_run(tmp_path, bad_candidate=True)
    four_b = _candidate(mc.analyze_run(str(run), manifest), "tagging", "qwen3_5_4b")
    assert four_b["verdict"] == "REJECT" and four_b["reasons"] == ["offload"]


def test_unit_state_partial_failed_and_not_run():
    recs = {n: {"state": "ok"} for n in NAMES[:4]}
    assert mc.unit_state(None, {}, 10) == "not-run"
    assert mc.unit_state({"state": "failed:exit-1"}, recs, 10) == "failed:exit-1"
    assert mc.unit_state({"state": "scored", "timed_out": True}, recs, 10) == "partial:4/10"
    assert mc.unit_state({"state": "scored"}, {n: {"state": "ok"} for n in NAMES}, 10) == "scored"


def test_report_schema_escaping_and_determinism(tmp_path):
    run, manifest = _write_run(tmp_path)
    tiers = mc.analyze_run(str(run), manifest, vocab={"a", "b", "c", "d"})
    results = {"env": {"licensing_policy": "default"}, "manifest": manifest, "tiers": tiers,
               "second_look": mc.second_look(tiers)}
    assert set(tiers) == {"cpu", "8gb", "12gb", "16gb"}
    for key in ("profile", "cap_gib", "capacity_gib", "slots"):
        assert key in tiers["16gb"]
    cand = tiers["16gb"]["slots"]["tagging"]["candidates"][0]
    for key in ("id", "licence", "state", "metrics", "cost", "verdict", "reasons"):
        assert key in cand
    page = mc.render_review_html(results, "16gb")
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in page and "<script>alert(1)" not in page
    assert page.count("<details") == len(NAMES)
    assert 'TOPIQ (baseline) <span class="chip chip-no">no</span>' in page      # non-commercial
    md = mc.render_report_md(results)
    assert md == mc.render_report_md(results)
    assert "| ADVANCE |" in md and "Proposed:" in md
    assert not re.search(r"\bbetter\b", md, re.I)                  # the report never says "better"
    assert "review_16gb.html" in mc.render_index_html(results)
    json.dumps(results)                                          # serialisable


def test_second_look_lists_at_most_five_per_candidate(tmp_path):
    run, manifest = _write_run(tmp_path)
    look = mc.second_look(mc.analyze_run(str(run), manifest))
    assert look and all(len(v) <= 5 for v in look.values())
    assert "16gb|quality|qrealign_lite" in look


def test_latency_stats_excludes_warmup():
    recs = [{"latency_s": 10.0, "warmup": True}, {"latency_s": 1.0}, {"latency_s": 2.0}, {"latency_s": 3.0}]
    s = mc.latency_stats(recs)
    assert s["median_s"] == 2.0 and s["n_warmup"] == 1 and s["n_timed"] == 3


# ===========================================================================
# Build-review fixes
# ===========================================================================

# --- Tier.capped is derived ---

def test_tier_capped_is_derived_from_cap_and_device():
    assert [mc.TIERS[t].capped for t in ("cpu", "8gb", "12gb", "16gb")] == [False, True, True, False]
    assert not hasattr(mc.Tier, "__dataclass_fields__") or "capped" not in mc.Tier.__dataclass_fields__
    import dataclasses
    assert dataclasses.replace(mc.TIERS["12gb"], cap_gib=11.0).capped


# --- cost rule ---

def test_cost_rule_same_and_cross_family():
    assert mc.cost_rule("qrealign_lite", "qrealign_mini") == "applied"
    assert mc.cost_rule("qwen3_5_4b", "qwen3_5_2b") == "applied"
    assert mc.cost_rule("birefnet_hr", "birefnet_dynamic") == "applied"
    assert mc.cost_rule("qrealign_mini", "clip_mlp") == mc.CROSS_FAMILY
    assert mc.cost_rule("qwen3_5_0_8b", "clip_sim") == mc.CROSS_FAMILY


def test_verdict_cross_family_cost_is_not_gated_but_same_family_is():
    cross = _ok(cost_ratio=None, cost_rule=mc.CROSS_FAMILY)
    assert mc.verdict("tagging", cross)["verdict"] == "ADVANCE"
    assert mc.verdict("tagging", _ok(cost_ratio=None, cost_rule="applied")) == {"verdict": "HOLD", "reasons": ["slow"]}
    assert mc.verdict("tagging", _ok(cost_ratio=2.5, cost_rule="applied"))["reasons"] == ["slow"]


def _mini_run(tmp_path, tier, slot, base, cand, base_lat, cand_lat, cand_tags, base_tags=("a", "b")):
    run = tmp_path / "run"
    run.mkdir()
    names = [f"p{i}.jpg" for i in range(10)]
    manifest = _manifest(names)
    for unit, lat, tags in ((base, base_lat, base_tags), (cand, cand_lat, cand_tags)):
        _add_unit(run, tier, slot, unit, names,
                  lambda i, n, tags=tags: {"tags": list(tags(i) if callable(tags) else tags)}, latency=lat, warmup=2)
    return run, manifest


def test_cross_family_pair_records_both_costs_and_skips_the_multiplier(tmp_path):
    run, manifest = _mini_run(tmp_path, "cpu", "tagging", "clip_sim", "qwen3_5_0_8b", 0.01, 5.0, ("a", "b"))
    tiers = mc.analyze_run(str(run), manifest)
    cand = _candidate(tiers, "tagging", "qwen3_5_0_8b", "cpu")
    cc = cand["cost_compare"]
    assert cc["rule"] == mc.CROSS_FAMILY and cc["candidate_s_per_image"] == 5.0 and cc["baseline_s_per_image"] == 0.01
    assert "slow" not in cand["reasons"] and cand["verdict"] == "ADVANCE"
    results = {"env": {}, "manifest": manifest, "tiers": tiers,
               "second_look": {}}
    assert "cost_rule=not-applied:cross-family" in mc.render_report_md(results)
    assert "not-applied:cross-family" in mc.render_review_html(results, "cpu")


def test_same_family_pair_keeps_the_multiplier(tmp_path):
    run, manifest = _mini_run(tmp_path, "16gb", "tagging", "qwen3_5_2b", "qwen3_5_4b", 1.0, 3.0, ("a", "b"))
    tiers = mc.analyze_run(str(run), manifest)
    cand = _candidate(tiers, "tagging", "qwen3_5_4b")
    assert cand["cost_compare"]["rule"] == "applied" and cand["cost_compare"]["ratio"] == pytest.approx(3.0)
    assert cand["verdict"] == "HOLD" and "slow" in cand["reasons"]


# --- empty VLM tag lists ---

def test_empty_vlm_lists_are_scored_photos_that_can_hold_low_overlap(tmp_path):
    tags = lambda i: [] if i < 3 else ["a", "b"]    # noqa: E731
    run, manifest = _mini_run(tmp_path, "cpu", "tagging", "clip_sim", "qwen3_5_0_8b", 0.01, 5.0, tags)
    cand = _candidate(mc.analyze_run(str(run), manifest), "tagging", "qwen3_5_0_8b", "cpu")
    assert cand["metrics"]["empty_tag_photos"] == 3 and cand["metrics"]["n"] == 10     # kept, not dropped
    assert cand["n_failed"] == 0
    assert cand["verdict"] == "HOLD" and "low-overlap" in cand["reasons"]


# --- merge of a resumed unit's record ---

def test_merge_unit_records_max_peaks_and_summed_ooms():
    prev = {"state": "scored", "nvml_peak_gib": 9.0, "rss_peak_gib": 3.0, "max_reserved_gib": 8.0,
            "oom_events": 2, "n_done": 30, "offload": False, "error": "old", "timed_out": True}
    prev["load_readings"] = [{"cpu_pct": 90.0}]
    new = {"state": "scored", "load_readings": [{"cpu_pct": 1.0}], "nvml_peak_gib": 4.0, "rss_peak_gib": 5.0, "max_reserved_gib": None,
           "oom_events": 1, "n_done": 19, "offload": False, "timed_out": False}
    out = mc.merge_unit_records(prev, new)
    assert (out["nvml_peak_gib"], out["rss_peak_gib"], out["max_reserved_gib"]) == (9.0, 5.0, 8.0)
    assert out["oom_events"] == 3 and out["load_readings"] == [{"cpu_pct": 90.0}, {"cpu_pct": 1.0}]
    assert out["timed_out"] is False and "error" not in out
    assert mc.merge_unit_records(None, new) == new


def test_warmup_batches():
    assert mc.warmup_batches(10, 1) == 2
    assert mc.warmup_batches(10, 8) == 1
    assert mc.warmup_batches(3, 8) == 0          # nothing left to time: do not flag the whole run


# --- run_worker with a fake runner (no model) ---

class FakeRunner:
    batch_size = 2
    output_kind = "scores"
    extra: dict = {}

    def __init__(self, behaviour=None):
        self.behaviour = behaviour or (lambda name, i: {"ok": True, "values": {"signals": {"s": float(i)}}})
        self.loaded = 0
        self.closed = 0
        self.seen = []

    def load(self):
        self.loaded += 1

    def run(self, pils, bounded):
        out = []
        for p in pils:
            self.seen.append(p)
            out.append(self.behaviour(p, len(self.seen) - 1))
        return out

    def finish(self, bounded, results):
        pass

    def close(self):
        self.closed += 1


WORKER_NAMES = [f"w{i}.jpg" for i in range(4)]


def _worker_setup(tmp_path, monkeypatch, runner, unreadable=(), names=WORKER_NAMES):
    run = tmp_path / "wrun"
    run.mkdir(exist_ok=True)
    (run / "manifest.json").write_text(json.dumps(_manifest(names)))
    made = []
    monkeypatch.setattr(mc, "make_runner", lambda tier, unit, device: made.append(unit) or runner)
    def load_batch(files):
        names = [None if os.path.basename(f) in unreadable else os.path.basename(f) for f in files]
        return names, names
    monkeypatch.setattr(mc, "load_batch", load_batch)
    args = types.SimpleNamespace(tier="cpu", model="liqe", out=str(run), resume=False,
                                 no_retry_failed=False, max_minutes_per_candidate=5)
    return run, args, made


def _seed_ok(run, names, key="cpu|quality|liqe"):
    """Photo records a resume takes as done."""
    for n in names:
        ec.append_partial(ec.partial_path(str(run / "results")), {"model": key, "path": n, "state": "ok", "values": {}})


def _fp(unit="liqe", tier="cpu", names=WORKER_NAMES):
    return mc.unit_fingerprint(_manifest(names), mc.TIERS[tier], unit)


def _partial(run):
    return ec.load_partial_records(ec.partial_path(str(run / "results")))


def test_worker_scores_everything_and_writes_one_unit_record(tmp_path, monkeypatch):
    runner = FakeRunner()
    run, args, _ = _worker_setup(tmp_path, monkeypatch, runner)
    assert mc.run_worker(args) == 0
    recs = _partial(run)
    assert [r["path"] for r in recs] == WORKER_NAMES and all(r["state"] == "ok" for r in recs)
    assert [r["warmup"] for r in recs] == [True, True, False, False]            # the first batch only
    unit = mc.load_units(str(run))["cpu|quality|liqe"]
    assert unit["state"] == "scored" and unit["n_done"] == 4 and runner.closed == 1


def test_worker_resume_of_a_finished_unit_loads_nothing_and_keeps_its_record(tmp_path, monkeypatch):
    run, args, _ = _worker_setup(tmp_path, monkeypatch, FakeRunner())
    mc.run_worker(args)
    before = (run / "units.jsonl").read_bytes()
    explode = FakeRunner()
    explode.load = lambda: (_ for _ in ()).throw(AssertionError("model loaded for a finished unit"))
    run2, args2, made = _worker_setup(tmp_path, monkeypatch, explode)
    args2.resume = True
    assert mc.run_worker(args2) == 0
    assert made == [] and (run / "units.jsonl").read_bytes() == before


def test_worker_partial_resume_merges_peaks_and_oom_events(tmp_path, monkeypatch):
    log_ = logging.getLogger("fake.runner")

    def behaviour(name, i):
        log_.warning("OOM on batch of 2, falling back to sequential...")
        return {"ok": True, "values": {"signals": {"s": 1.0}}}
    run, args, _ = _worker_setup(tmp_path, monkeypatch, FakeRunner(behaviour))
    key = "cpu|quality|liqe"
    _seed_ok(run, WORKER_NAMES[:2])
    (run / "units.jsonl").write_text(json.dumps(
        {"model": key, "state": "scored", "timed_out": True, "rss_peak_gib": 99.0, "nvml_peak_gib": 7.0,
         "max_reserved_gib": 6.0, "oom_events": 1, "n_done": 2, "fingerprint": _fp()}) + "\n")
    args.resume = True
    assert mc.run_worker(args) == 0
    unit = mc.load_units(str(run))[key]
    assert unit["rss_peak_gib"] == 99.0 and unit["nvml_peak_gib"] == 7.0 and unit["max_reserved_gib"] == 6.0
    assert unit["oom_events"] == 1 + 2 and unit["n_done"] == 4 and unit["timed_out"] is False
    scored = [r["path"] for r in _partial(run) if r.get("values") != {}]
    assert scored == WORKER_NAMES[2:]                                           # only the missing two ran


def test_worker_state_mapping(tmp_path, monkeypatch):
    log_ = logging.getLogger("fake.runner")

    def behaviour(name, i):
        if name == "w1.jpg":
            return {"ok": False, "values": {"error": "x"}}
        if name == "w2.jpg":
            log_.warning("OOM on single image, skipping...")
            return {"ok": False, "values": {"error": "oom"}}
        return {"ok": True, "values": {"tags": []}}                  # an empty VLM list is a scored photo
    runner = FakeRunner(behaviour)
    runner.output_kind = "vlm_tags"
    run, args, _ = _worker_setup(tmp_path, monkeypatch, runner, unreadable=("w3.jpg",))
    mc.run_worker(args)
    states = {r["path"]: r["state"] for r in _partial(run)}
    assert states == {"w0.jpg": "ok", "w1.jpg": "failed", "w2.jpg": "oom", "w3.jpg": "failed"}


def test_photo_state_empty_vlm_list_with_an_oom_fallback_is_oom():
    ok_empty = {"ok": True, "values": {"tags": []}}
    assert mc.photo_state(ok_empty, "vlm_tags", False) == "ok"
    assert mc.photo_state(ok_empty, "vlm_tags", True) == "oom"
    assert mc.photo_state(ok_empty, "clip_tags", True) == "ok"
    assert mc.photo_state(None, "scores", False) == "failed"


def test_worker_failure_is_recorded_not_raised(tmp_path, monkeypatch):
    runner = FakeRunner()
    runner.load = lambda: (_ for _ in ()).throw(RuntimeError("boom"))
    run, args, _ = _worker_setup(tmp_path, monkeypatch, runner)
    assert mc.run_worker(args) == 1
    unit = mc.load_units(str(run))["cpu|quality|liqe"]
    assert unit["state"] == "failed:RuntimeError" and "boom" in unit["error"]


def test_different_out_ignores_another_runs_partial(tmp_path, monkeypatch):
    (tmp_path / "a").mkdir()
    run_a, args_a, _ = _worker_setup(tmp_path / "a", monkeypatch, FakeRunner())
    mc.run_worker(args_a)
    assert len(_partial(run_a)) == 4
    (tmp_path / "b").mkdir()
    run_b, args_b, made = _worker_setup(tmp_path / "b", monkeypatch, FakeRunner())
    args_b.resume = True                                   # resume of ANOTHER --out starts fresh
    mc.run_worker(args_b)
    assert run_a != run_b and len(_partial(run_b)) == 4 and made == ["liqe"]


# --- run_all: fresh vs resume, download gate, env.json ---

def _run_all_setup(tmp_path, monkeypatch, jobs):
    out = tmp_path / "out"
    launched, reported = [], []
    monkeypatch.setattr(mc, "load_reference_set", lambda set_dir, limit=None: _manifest(WORKER_NAMES))
    monkeypatch.setattr(mc, "run_preflight", lambda args: [])
    monkeypatch.setattr(mc, "weight_files", lambda unit: [])
    monkeypatch.setattr(mc, "build_jobs", lambda only=None: jobs)
    monkeypatch.setattr(mc, "run_job", lambda args, job, run_dir: launched.append((job, run_dir)))
    monkeypatch.setattr(mc, "write_report", lambda *a, **k: reported.append(a))
    monkeypatch.setattr(mc, "describe_env", lambda args=None: {"licensing_policy": "default"})
    args = types.SimpleNamespace(out=str(out), set_dir="s", limit=None, resume=False, only=None,
                                 timing_repeats=0)
    return out, args, launched, reported


def test_run_all_never_deletes_and_takes_a_used_directory_only_on_resume(tmp_path, monkeypatch):
    out, args, launched, reported = _run_all_setup(tmp_path, monkeypatch, [])
    (out / "timing").mkdir(parents=True)
    (out / "timing" / "my_notes.txt").write_text("mine")
    partial = ec.partial_path(str(out / "results"))
    ec.append_partial(partial, _rec("cpu", "quality", "liqe", "a.jpg"))
    for resume in (False, True):            # --resume of a directory this harness did not make, too
        args.resume = resume
        with pytest.raises(SystemExit, match="not empty"):
            mc.run_all(args)
    assert not (out / "manifest.json").exists() and not reported
    (out / "manifest.json").write_text(json.dumps(_manifest(WORKER_NAMES)))
    args.resume = False
    with pytest.raises(SystemExit, match="not empty"):
        mc.run_all(args)
    args.resume = True
    mc.run_all(args)
    assert len(ec.load_partial_records(partial)) == 1 and (out / "timing" / "my_notes.txt").read_text() == "mine"


def test_resume_refuses_units_scored_with_other_versions(tmp_path, monkeypatch):
    out, args, _, _ = _run_all_setup(tmp_path, monkeypatch, [])
    out.mkdir()
    (out / "manifest.json").write_text(json.dumps(_manifest(WORKER_NAMES)))
    (out / "units.jsonl").write_text(json.dumps(
        {"model": "cpu|quality|liqe", "state": "scored", "libs": {"torch": "0.1", "transformers": "0.2"}}) + "\n")
    args.resume = True
    with pytest.raises(SystemExit, match="torch/transformers"):
        mc.run_all(args)


def test_run_all_marks_undownloaded_units_and_still_reports(tmp_path, monkeypatch):
    jobs = [mc.Job("cpu", "quality", "liqe", "baseline"), mc.Job("12gb", "saliency", "birefnet_hr", "candidate"),
            mc.Job("8gb", "tagging", "qwen3_5_0_8b", "candidate")]
    out, args, launched, reported = _run_all_setup(tmp_path, monkeypatch, jobs)
    monkeypatch.setattr(mc, "weight_files", lambda unit: [] if unit == "liqe" else None)
    mc.run_all(args)
    assert [j.unit for j, _ in launched] == ["liqe"] and len(reported) == 1
    units = mc.load_units(str(out))
    assert units["12gb|saliency|birefnet_hr"]["state"] == "not-preflighted"
    assert units["8gb|tagging|qwen3_5_0_8b"]["state"] == "not-preflighted"
    assert (out / "env.json").exists()
    assert mc.unit_state(units["12gb|saliency|birefnet_hr"], {}, 4) == "not-preflighted"
    assert mc.verdict("saliency", {"state": "not-preflighted"})["verdict"] == "SKIPPED"


def _fake_snapshot(cache, repo, revision, files):
    folder = cache / ("models--" + repo.replace("/", "--")) / "snapshots" / revision
    folder.mkdir(parents=True)
    for name, size in files.items():
        (folder / name).write_bytes(b"x" * size)
    return folder


def test_weight_bytes_from_a_fake_cache_and_missing_is_never_zero(tmp_path, monkeypatch):
    monkeypatch.setenv("HF_HUB_CACHE", str(tmp_path))
    monkeypatch.setenv("TORCH_HOME", str(tmp_path / "torch"))
    repo, revision = mc.PINNED_REVISIONS["birefnet_hr"]
    assert mc.weight_bytes("birefnet_hr") is None and mc.weight_bytes("topiq") is None
    folder = _fake_snapshot(tmp_path, repo, revision + "ffff", {"model.safetensors": 1234, "config.json": 9})
    assert mc.weight_bytes("birefnet_hr") == 1234
    assert mc.pinned_path("birefnet_hr") == str(folder)
    assert mc.weight_sources("birefnet_hr") == [f"{repo} @ {(revision + 'ffff')[:8]}"]
    checkpoint = tmp_path / "torch" / "hub" / "pyiqa" / "cfanet_nr_koniq_res50-9a73138b.pth"
    checkpoint.parent.mkdir(parents=True)
    checkpoint.write_bytes(b"x")
    assert mc.weight_bytes("topiq") == 1                            # pyiqa's checkpoint alone, no timm backbone
    assert mc.weight_sources("topiq") == [checkpoint.name]
    (checkpoint.parent / "liqe_koniq.pt").write_bytes(b"xx")
    assert mc.weight_bytes("liqe") is None                          # its text features are missing
    (checkpoint.parent / "liqe_text_feat.pt").write_bytes(b"x")
    assert mc.weight_bytes("liqe") == 3
    assert mc.weight_sources("liqe") == ["liqe_koniq.pt", "liqe_text_feat.pt"]
    repo, revision = mc.CLIP_L14_REPO, "abcdef0123"                 # not pinned: refs/main names the snapshot
    snapshot = _fake_snapshot(tmp_path, repo, revision, {"open_clip_model.safetensors": 5})
    _fake_snapshot(tmp_path, repo, "0123456789", {"open_clip_model.safetensors": 7})
    assert mc.weight_bytes("clip_sim") is None
    (snapshot.parent.parent / "refs").mkdir()
    (snapshot.parent.parent / "refs" / "main").write_text(revision)
    assert mc.weight_bytes("clip_sim") == 5
    assert mc.weight_sources("clip_sim") == [f"{repo} @ {revision[:8]}"]
    run, blocked = mc.preflight_blocked([mc.Job("12gb", "saliency", "birefnet_hr", "candidate"),
                                         mc.Job("8gb", "tagging", "qwen3_5_0_8b", "candidate")])
    assert [j.unit for j in run] == ["birefnet_hr"] and [j.unit for j in blocked] == ["qwen3_5_0_8b"]


def test_timing_repeats_run_each_unit_on_a_subset_per_repeat(tmp_path, monkeypatch):
    jobs = [mc.Job("cpu", "quality", "liqe", "baseline"), mc.Job("16gb", "quality", "topiq", "baseline")]
    out, args, launched, _ = _run_all_setup(tmp_path, monkeypatch, jobs)
    names = [f"w{i:02d}.jpg" for i in range(50)]
    manifest = _manifest(names)
    subset = mc.sample_ids(manifest["photos"], mc.TIMING_SUBSET, manifest["cases"])
    cpu_only = next(n for n in names if n not in subset)
    manifest["cpu_ids"] = [subset[0], cpu_only]
    monkeypatch.setattr(mc, "load_reference_set", lambda set_dir, limit=None: manifest)
    args.timing_repeats = 2
    mc.run_all(args)
    dirs = [os.path.relpath(d, out).replace("\\", "/") for _, d in launched]
    assert dirs == [".", ".", "timing/r1-cuda", "timing/r1-cpu", "timing/r2-cuda", "timing/r2-cpu"]
    cuda, cpu = (mc.read_manifest(str(out / "timing" / f"r1-{device}")) for device in ("cuda", "cpu"))
    assert len(subset) == 32 and [p["id"] for p in cuda["photos"]] == subset
    assert cpu["cpu_ids"] == [subset[0], cpu_only] and cpu_only in [p["id"] for p in cpu["photos"]]


# --- run_job: parent timeout / crash ---

def _job_setup(tmp_path, monkeypatch, exc=None, code=1, with_partial=True):
    run = tmp_path / "jrun"
    run.mkdir()
    (run / "manifest.json").write_text(json.dumps(_manifest(WORKER_NAMES)))
    if with_partial:
        _seed_ok(run, WORKER_NAMES[:3])

    def fake_run(*a, **k):
        if exc:
            raise exc
        return types.SimpleNamespace(returncode=code)
    monkeypatch.setattr(subprocess, "run", fake_run)
    args = types.SimpleNamespace(max_minutes_per_candidate=1, cap_gib=11.7, resume=False,
                                 no_retry_failed=False)
    return run, args, mc.Job("cpu", "quality", "liqe", "baseline")


def _die_after_the_record(run, monkeypatch, record, exc=None, code=1):
    """A worker that writes its unit record, then dies; -> [units.jsonl as the worker left it]."""
    written = []

    def fake_run(*a, **k):
        ec.append_partial(str(run / "units.jsonl"), record)
        written.append((run / "units.jsonl").read_bytes())
        if exc:
            raise exc
        return types.SimpleNamespace(returncode=code)
    monkeypatch.setattr(subprocess, "run", fake_run)
    return written


def test_parent_timeout_with_partial_records_is_partial_not_failed(tmp_path, monkeypatch):
    run, args, job = _job_setup(tmp_path, monkeypatch, with_partial=False)

    def fake_run(*a, **k):                                  # the worker scores three photos, then hangs
        _seed_ok(run, WORKER_NAMES[:3])
        raise subprocess.TimeoutExpired("x", 1)
    monkeypatch.setattr(subprocess, "run", fake_run)
    mc.run_job(args, job, str(run))
    rec = mc.load_units(str(run))["cpu|quality|liqe"]
    records = mc.last_records(ec.load_partial_records(ec.partial_path(str(run / "results"))), WORKER_NAMES)
    assert mc.unit_state(rec, records["cpu|quality|liqe"], 4) == "partial:3/4"


def test_parent_timeout_without_records_and_crashes_are_failed(tmp_path, monkeypatch):
    run, args, job = _job_setup(tmp_path, monkeypatch, exc=subprocess.TimeoutExpired("x", 1), with_partial=False)
    mc.run_job(args, job, str(run))
    assert mc.load_units(str(run))["cpu|quality|liqe"]["state"] == "failed:timeout"


def test_a_worker_the_system_killed_is_a_crash_not_a_timeout(tmp_path, monkeypatch):
    run, args, job = _job_setup(tmp_path, monkeypatch, code=-9)      # SIGKILL on Linux, e.g. out of memory
    mc.run_job(args, job, str(run))
    rec = mc.load_units(str(run))["cpu|quality|liqe"]
    assert rec["state"] == "failed:exit--9" and not rec.get("timed_out")


def test_parent_crash_keeps_the_earlier_peaks(tmp_path, monkeypatch):
    run, args, job = _job_setup(tmp_path, monkeypatch, code=3)
    (run / "units.jsonl").write_text(json.dumps({"model": "cpu|quality|liqe", "state": "scored",
                                                 "rss_peak_gib": 7.0, "oom_events": 2}) + "\n")
    mc.run_job(args, job, str(run))
    rec = mc.load_units(str(run))["cpu|quality|liqe"]
    assert rec["state"] == "failed:exit-3" and rec["rss_peak_gib"] == 7.0 and rec["oom_events"] == 2


def test_load_units_skips_a_half_written_trailing_line(tmp_path):
    (tmp_path / "units.jsonl").write_text(json.dumps({"model": "a", "state": "scored"}) + "\n" + '{"model": "b", "sta')
    assert list(mc.load_units(str(tmp_path))) == ["a"]


# --- sampler, cap, memory readings ---

def test_sampler_thread_is_joined_on_finish():
    sampler = mc.ResourceSampler(use_nvml=False, interval=0.01)
    sampler.start()
    peaks = sampler.finish()
    assert not sampler.is_alive() and peaks["rss_peak_gib"] > 0 and peaks["nvml_peak_gib"] is None


def test_apply_cap_wires_fraction_detect_vram_and_the_mem_get_info_standin(monkeypatch):
    from models.model_manager import ModelManager
    g = 1024 ** 3
    calls = {}
    fake_cuda = types.SimpleNamespace(
        get_device_properties=lambda i: types.SimpleNamespace(total_memory=16 * g),
        set_per_process_memory_fraction=lambda f: calls.setdefault("fraction", f), mem_get_info=None)
    monkeypatch.setitem(sys.modules, "torch", types.SimpleNamespace(cuda=fake_cuda))
    monkeypatch.setattr(ModelManager, "detect_vram", ModelManager.detect_vram)       # restored afterwards
    sampler = types.SimpleNamespace(read_used=lambda: 5 * g, baseline_bytes=1 * g)
    mc.apply_cap(8.0, sampler)
    assert calls["fraction"] == pytest.approx(0.5) and ModelManager.detect_vram() == 8.0
    assert fake_cuda.mem_get_info() == (4 * g, 8 * g)                  # cap - (used - baseline)


# --- env.json ---

def test_describe_env_has_the_hardware_and_version_fields(monkeypatch):
    props = types.SimpleNamespace(name="fake", total_memory=16 * 1024 ** 3)
    monkeypatch.setitem(sys.modules, "torch",
                        types.SimpleNamespace(cuda=types.SimpleNamespace(get_device_properties=lambda i: props)))
    monkeypatch.setattr(mc, "weight_sources", lambda unit: [])
    env = mc.describe_env()
    assert (env["gpu_name"], env["gpu_total_vram_gib"]) == ("fake", 16.0)
    assert "transformers" in env["libs"] and "torch" in env["libs"]
    assert set(env["models"]) == set(mc.UNITS)
    for key in ("python", "gpu_name", "gpu_total_vram_gib", "system_ram_gib",
                "config_sha256", "licensing_policy"):
        assert key in env


# --- production path wiring ---

def test_lite_and_4b_load_through_manager_for(monkeypatch):
    calls = []

    class Mgr:
        config = mc.build_tier_config("16gb")

        def load_model_only(self, name):
            calls.append(("load", name))
            return object()

    def fake_manager_for(self, **overrides):
        calls.append(("manager_for", overrides))
        self.manager = Mgr()
        return self.manager
    monkeypatch.setattr(mc.Runner, "manager_for", fake_manager_for)
    mc.QRealignRunner(mc.TIERS["16gb"], "qrealign_lite", "cuda").load()
    assert calls == [("manager_for", {"qrealign_size": "lite"}), ("load", "qrealign")]
    calls.clear()
    mc.VlmRunner(mc.TIERS["16gb"], "qwen3_5_4b", "cuda").load()
    assert calls == [("manager_for", {"tagging_model": "qwen3.5-4b"}), ("load", "qwen3_5_4b_tagger")]
    calls.clear()
    mc.QRealignRunner(mc.TIERS["cpu"], "qrealign_mini", "cpu").load()
    assert calls[0] == ("manager_for", {})


def test_runners_fail_a_missing_or_nan_output_but_not_an_empty_tag_list():
    pyiqa = mc.PyiqaRunner(mc.TIERS["cpu"], "liqe", "cpu")
    pyiqa.scorer = types.SimpleNamespace(score_batch=lambda imgs: [3.0, None, float("nan")])
    got = pyiqa.run([1, 2, 3], [1, 2, 3])
    assert [r["ok"] for r in got] == [True, False, False] and "signals" not in got[2]["values"]
    vlm = mc.VlmRunner(mc.TIERS["cpu"], "qwen3_5_0_8b", "cpu")
    vlm.max_tags = 5
    vlm.tagger = types.SimpleNamespace(tag_batch=lambda imgs, max_tags: [["a"], [], None])
    got = vlm.run([1, 2, 3], [1, 2, 3])
    assert [r["ok"] for r in got] == [True, True, False] and got[1]["values"]["tags"] == []
    vlm.tagger = types.SimpleNamespace(tag_batch=lambda imgs, max_tags: [["a"]])         # wrong length: unparseable
    assert [r["ok"] for r in vlm.run([1, 2], [1, 2])] == [False, False]


def test_saliency_runs_the_model_once_and_keeps_the_masks():
    inference = []

    class Scorer:
        def iter_mask_batches(self, images, batch_size=None):
            for i in range(0, len(images), 2):
                inference.append(len(images[i:i + 2]))
                yield [np.full((4, 4), 255, dtype=np.uint8) for _ in images[i:i + 2]]

        def score_batch(self, pils, cvs):
            out = []
            for sub in self.iter_mask_batches(pils):
                for j in range(len(sub)):
                    sub[j] = None                                  # the production call empties the list
                    out.append({"subject_sharpness": 1.0, "subject_bbox": [0, 0, 1, 1]})
            return out
    runner = mc.SaliencyRunner(mc.TIERS["cpu"], "birefnet_dynamic", "cpu")
    runner.scorer = Scorer()
    got = runner.run(["a", "b", "c"], [None] * 3)
    assert inference == [2, 1] and all(r["ok"] for r in got)           # one inference pass over 3 images
    assert all(r["mask"] is not None for r in got)
    assert "iter_mask_batches" not in vars(runner.scorer)               # the tee is removed again


def test_clip_features_match_the_production_pass_clip():
    """ClipRunner.features is a copy (the production method needs a processor instance); this pins them equal."""
    torch = pytest.importorskip("torch")
    from processing.multi_pass import ChunkedMultiPassProcessor
    torch.manual_seed(0)
    lin = torch.nn.Linear(12, 6)

    class OpenClipModel(torch.nn.Module):
        def encode_image(self, x):
            return lin(x.flatten(1))

    def preprocess(img):
        return torch.tensor(np.asarray(img, dtype=np.float32).reshape(-1)[:12])

    class HfModel(torch.nn.Module):
        def get_image_features(self, pixel_values=None):
            return lin(pixel_values)

    def hf_preprocess(images, return_tensors, padding):
        return {"pixel_values": torch.stack([preprocess(i) for i in images])}

    imgs = [np.arange(12, dtype=np.uint8).reshape(2, 2, 3) * (k + 1) for k in range(3)]
    for model, pre, backend in ((OpenClipModel(), preprocess, "open_clip"), (HfModel(), hf_preprocess, "transformers")):
        model_dict = {"model": model, "preprocess": pre, "backend": backend}
        stub = types.SimpleNamespace(model_manager=types.SimpleNamespace(device="cpu"),
                                     scorer=types.SimpleNamespace(aesthetic_head=None, config=None),
                                     _scan_clip_tagger=lambda md, dev: None)
        paths = [f"p{k}" for k in range(3)]
        results = {p: {} for p in paths}
        ChunkedMultiPassProcessor._pass_clip(stub, model_dict, {p: {"pixels": im} for p, im in zip(paths, imgs)}, results)
        want = np.stack([np.frombuffer(results[p]["clip_embedding"], dtype=np.float32) for p in paths])
        runner = mc.ClipRunner(mc.TIERS["cpu"], "clip_mlp", "cpu")
        runner.clip = model_dict
        got = runner.features(imgs).cpu().numpy()
        np.testing.assert_allclose(got, want, rtol=1e-6, atol=1e-6)


# --- report: one column per model; images ---

def test_review_page_has_one_column_per_model(tmp_path):
    run, manifest = _write_run(tmp_path)
    tiers = mc.analyze_run(str(run), manifest)
    results = {"env": {}, "manifest": manifest, "tiers": tiers,
               "second_look": {}}
    page = mc.render_review_html(results, "16gb")
    first = page.split("<details", 2)[1]
    table = first[first.index("<table>"):first.index("</table>")]
    headers = re.findall(r"<th>(.*?)</th>", table)
    expected = sum(len(d["baseline"]["units"]) + sum(1 for c in d["candidates"] if c.get("photos"))
                   for d in tiers["16gb"]["slots"].values())
    assert len(headers) == expected and expected >= 8
    assert table.count("<tr>") == 2                                   # a header row and ONE row of cells
    assert any("Q-ReAlign Lite" in h for h in headers)


def test_write_images_uses_the_loader_orientation_and_draws_overlays(tmp_path):
    from PIL import Image
    run, _ = _write_run(tmp_path)
    photos = tmp_path / "set" / "photos"
    photos.mkdir(parents=True)
    for k, n in enumerate(NAMES):
        im = Image.new("RGB", (200, 100), (k * 20, 50, 90))
        exif = Image.Exif()
        exif[0x0112] = 6 if k == 0 else 1                             # 6: rotate 90 degrees when displayed
        im.save(photos / n, format="JPEG", exif=exif)
    manifest = _manifest(set_dir=str(tmp_path / "set"))
    results = {"tiers": mc.analyze_run(str(run), manifest)}
    mc.write_images(str(run), manifest, results)
    with Image.open(run / "img" / f"{NAMES[0]}.jpg") as rotated, Image.open(run / "img" / f"{NAMES[1]}.jpg") as plain:
        assert rotated.size == (100, 200) and plain.size == (200, 100)
    hr = _candidate(results["tiers"], "saliency", "birefnet_hr")
    overlay = hr["photos"][NAMES[1]]["overlay"]
    assert os.path.exists(run / overlay) and overlay.startswith("overlays/16gb/birefnet_hr/")


# --- issue thresholds ---

def test_shipped_12gb_profile_is_measured_as_is():
    with open(mc.DEFAULT_CONFIG, encoding="utf-8") as f:
        shipped = json.load(f)["models"]["profiles"]["12gb"]
    models = mc.build_tier_config("12gb").config["models"]
    assert models["vram_profile"] == "12gb" and models["profiles"]["12gb"] == shipped


def test_at_least_96_percent_must_be_scored():
    assert mc.verdict("quality", _ok(n_total=100, n_failed=4))["verdict"] == "ADVANCE"
    assert mc.verdict("quality", _ok(n_total=100, n_failed=5))["verdict"] == "REJECT"


def test_at_most_2_percent_may_be_untagged():
    assert mc.verdict("tagging", _ok(n_compared=100, empty_tag_photos=2))["verdict"] == "ADVANCE"
    assert mc.verdict("tagging", _ok(n_compared=100, empty_tag_photos=3))["reasons"] == ["low-overlap"]


def test_saliency_rule_uses_the_median_iou(tmp_path, monkeypatch):
    ious = iter([0.0] * 4 + [0.9] * 6)
    monkeypatch.setattr(mc, "packed_iou", lambda a, b: next(ious))
    recs = {f"p{i}": {"state": "ok", "values": {"mask": "m", "scores": {}}} for i in range(10)}
    got = mc.saliency_metrics(recs, recs, {"m": (None, None)})
    assert got["iou_median"] == 0.9 and got["iou_mean"] == pytest.approx(0.54)
    assert got["iou_ci"][1] == 0.9                                  # the interval is on the median too


# --- VLM retry ---

def test_one_rejected_photo_does_not_fail_the_vlm_unit():
    def tag_batch(imgs, max_tags):
        if "bad" in imgs:
            raise ValueError("rejected")
        return [["a"] for _ in imgs]
    vlm = mc.VlmRunner(mc.TIERS["cpu"], "qwen3_5_0_8b", "cpu")
    vlm.max_tags, vlm.tagger = 5, types.SimpleNamespace(tag_batch=tag_batch)
    got = mc.run_photos(vlm, ["x", "bad", "y"], [None] * 3)
    assert [r["ok"] for r in got] == [True, False, True] and got[2]["values"]["tags"] == ["a"]


# --- faster option ---

def test_faster_option_never_wins_and_has_its_own_table(tmp_path):
    run, manifest = _mini_run(tmp_path, "16gb", "tagging", "qwen3_5_2b", "qwen3_5_0_8b", 4.0, 1.0, ("a", "b"))
    tiers = mc.analyze_run(str(run), manifest)
    slot = tiers["16gb"]["slots"]["tagging"]
    cand = next(c for c in slot["candidates"] if c["id"] == "qwen3_5_0_8b")
    assert cand["role"] == "faster" and cand["verdict"] == "for a human decision" and slot["winner"] is None
    md = mc.render_report_md({"env": {}, "manifest": manifest, "tiers": tiers})
    assert "#### Faster option: Qwen3.5-0.8B against Qwen3.5-2B" in md and "0/10" in md
    assert [j.role for j in mc.build_jobs() if j.unit == "qwen3_5_0_8b" and j.tier == "12gb"] == ["faster"]


# --- per-case report ---

def test_a_one_case_regression_is_flagged_while_the_slot_advances(tmp_path):
    names = [f"p{i:02d}" for i in range(40)]
    units = {"qwen3_5_2b": _tagger(lambda i: ["a", "b"]),
             "qwen3_5_4b": _tagger(lambda i: ["z"] if i < 3 else ["a", "b"])}
    run, _ = _slot_run(tmp_path, "tagging", units, names=names)
    manifest = _manifest(names, {n: ["night" if i < 3 else "day"] for i, n in enumerate(names)})
    tiers = mc.analyze_run(str(run), manifest)
    cand = _candidate(tiers, "tagging", "qwen3_5_4b")
    flags = {c["case"]: c["flags"] for c in cand["cases"]}
    assert cand["verdict"] == "ADVANCE" and flags == {"night": ["low-overlap"], "day": []}
    results = {"env": {}, "manifest": manifest, "tiers": tiers}
    md = mc.render_report_md(results)
    assert "FLAG night (3 photos): low-overlap" in md and "<img" not in md and "![" not in md
    page = mc.render_review_html(results, "16gb")
    assert page.index("technical: day") < page.index("technical: night") and "by p00" in page


def test_case_rows_flag_rules():
    ids = [f"p{i}" for i in range(6)]
    cases = {i: ["small"] if i in ("p0", "p1") else ["big"] for i in ids}
    manifest = _manifest(ids, cases, formats={"p5": "raf"})
    photos = {i: {"state": "ok"} for i in ids}
    photos["p2"] = {"state": "failed"}
    moved = {"p0": 90.0, "p1": 90.0, "p3": 25.0, "p4": 30.0, "p5": 100.0}
    big, small = mc.case_rows("quality", manifest, ids, photos, moved)
    assert big["flags"] == ["failed-photo", "rank-shift"] and big["value"] == 27.5       # RAF does not move
    assert big["most_moved"] == "p4" and small["flags"] == []                            # two photos only
    assert mc.case_rows("saliency", manifest, ids, photos, {"p3": 0.2, "p4": 0.9})[0]["flags"] \
        == ["failed-photo", "mask-differs"]


# --- golden parity ---

def _golden_dirs(tmp_path, aesthetic):
    golden, limits = tmp_path / "goldens", tmp_path / "limits"
    golden.mkdir(exist_ok=True)
    limits.mkdir(exist_ok=True)
    (golden / "16gb.json").write_text(json.dumps(
        {"manifest_sha256": "h", "environment": {"libs": {"torch": "2", "transformers": "5"}},
         "photos": {n: {"scores": {"aesthetic": aesthetic.get(n, 1.0)}, "tags": ["a"], "subject_bbox": None}
                    for n in NAMES}}))
    (limits / "16gb.json").write_text(json.dumps({"score_abs": {"_default": 0.02}, "tag_jaccard_min": 0.95,
                                                  "bbox_iou_min": 0.98}))
    return str(golden), str(limits)


def test_golden_parity_fails_on_one_perturbed_value(tmp_path):
    run, manifest = _write_run(tmp_path)
    scored = {r["path"]: r["values"]["signals"]["aesthetic"]
              for r in ec.load_partial_records(ec.partial_path(str(run / "results")))
              if r["model"] == "16gb|quality|topiq"}

    def parity(aesthetic):
        golden, limits = _golden_dirs(tmp_path, aesthetic)
        slots = mc.analyze_run(str(run), manifest, golden_dir=golden, tolerance_dir=limits)["16gb"]["slots"]
        return slots["quality"]["baseline"]["units"]["topiq"]["parity"]

    assert parity(scored) == {"status": "PASS", "compared": 10, "detail": "0 beyond tolerance"}
    bad = parity({**scored, NAMES[3]: scored[NAMES[3]] + 0.05})
    assert bad["status"] == "FAIL" and NAMES[3] in bad["detail"]
    assert parity({**scored, NAMES[3]: scored[NAMES[3]] + 0.01})["status"] == "PASS"     # inside 0.02


def test_golden_of_another_set_is_not_compared(tmp_path):
    run, manifest = _write_run(tmp_path)
    golden, limits = _golden_dirs(tmp_path, {})
    tiers = mc.analyze_run(str(run), {**manifest, "hash": "other"}, golden_dir=golden, tolerance_dir=limits)
    assert tiers["16gb"]["slots"]["quality"]["baseline"]["units"]["topiq"]["parity"]["status"] == "n/a"


# --- versions ---

def test_units_scored_with_other_versions_are_not_compared(tmp_path):
    run, manifest = _mini_run(tmp_path, "16gb", "tagging", "qwen3_5_2b", "qwen3_5_4b", 1.0, 1.5, ("a", "b"))
    def versions(units):
        units[0]["libs"] = {"torch": "2.11", "transformers": "5.25.0"}
        units[1]["libs"] = {"torch": "2.11", "transformers": "5.20.2"}
    _edit_units(run, versions)
    tiers = mc.analyze_run(str(run), manifest)
    cand = _candidate(tiers, "tagging", "qwen3_5_4b")
    assert cand["verdict"] == "SKIPPED" and cand["reasons"] == ["version-mismatch"] and not cand["metrics"]
    assert cand["speed"]["base_seconds"] is None
    md = mc.render_report_md({"env": {}, "manifest": manifest, "tiers": tiers})
    row = next(line for line in md.splitlines() if line.startswith("| Qwen3.5-4B | - |") and "compared" in line)
    assert row.endswith("| not compared | no: version-mismatch |")


def test_a_second_current_model_of_another_setup_gets_no_ratios(tmp_path):
    values = {u: lambda i, n: {} for u in ("topiq", "topiq_iaa")}
    run, manifest = _slot_run(tmp_path, "quality", values)
    def versions(units):
        units[0]["libs"] = {"torch": "2.11", "transformers": "5.25.0"}
        units[1]["libs"] = {"torch": "2.10", "transformers": "5.25.0"}
    _edit_units(run, versions)
    tiers = mc.analyze_run(str(run), manifest)
    row = tiers["16gb"]["slots"]["quality"]["baseline"]["units"]["topiq_iaa"]
    assert row["speed"]["base_seconds"] is None
    md = mc.render_report_md({"env": {}, "manifest": manifest, "tiers": tiers})
    assert any(line.startswith("| TOPIQ IAA |") and line.endswith("| not compared | no: version-mismatch |")
               for line in md.splitlines())


def test_a_timing_only_row_of_another_setup_is_skipped(tmp_path):
    run, manifest = _mini_run(tmp_path, "cpu", "tagging", "clip_sim", "minicpm_v4_7_1b", 0.01, 5.0, ("a", "b"))

    def fingerprints(units):
        units[0]["fingerprint"], units[1]["fingerprint"] = {"code": "1"}, {"code": "2"}
    _edit_units(run, fingerprints)
    cand = _candidate(mc.analyze_run(str(run), manifest), "tagging", "minicpm_v4_7_1b", "cpu")
    assert cand["role"] == "timing"
    assert (cand["verdict"], cand["reasons"], cand["speed"]["base_seconds"]) == ("SKIPPED", ["other-settings"], None)


def test_worker_records_versions_load_and_batch_size(tmp_path, monkeypatch):
    run, args, _ = _worker_setup(tmp_path, monkeypatch, FakeRunner())
    mc.run_worker(args)
    unit = mc.load_units(str(run))["cpu|quality|liqe"]
    assert set(unit["libs"]) >= {"torch", "transformers"} and unit["batch_size"] == 2
    assert unit["load_readings"] == [{"cpu_pct": 1.0, "gpu_util_pct": None, "vram_gib": None}] * 2
    assert unit["rss_start_gib"] > 0


# --- speed and load ---

def test_timing_claim_needs_ranges_that_do_not_overlap():
    assert mc.timing_claim([1.0, 1.2, 1.1], [1.15, 1.3, 1.4]) == "no measurable difference"
    assert mc.timing_claim([1.0, 1.1], [2.0, 2.1]) == "slower"
    assert mc.timing_claim([2.0, 2.1], [1.0, 1.1]) == "faster"
    assert mc.timing_claim([1.15, 1.3, 1.4], [1.0, 1.2, 1.1]) == "no measurable difference"
    assert mc.timing_claim([1.0], [2.0]) is None


def test_load_over_the_limits_marks_the_timing_untrusted():
    quiet = {"cpu_pct": 15.0, "gpu_util_pct": 10, "vram_gib": 1.5}
    busy = {"cpu_pct": 16.0, "gpu_util_pct": 11, "vram_gib": 1.6}
    assert mc.load_reasons(quiet, 1.0, "cuda") == []
    assert len(mc.load_reasons(busy, 1.0, "cuda")) == 3
    assert mc.load_reasons(busy, 1.0, "cpu") == ["cpu 16%"]


QUIET = {"cpu_pct": 1.0, "gpu_util_pct": 0, "vram_gib": None}
BUSY = {"cpu_pct": 90.0, "gpu_util_pct": 0, "vram_gib": None}


def _timed(tmp_path, base_load, cand_load, repeats=()):
    """4B at 3x the 2B's time; ``repeats``: (2B s, 4B s, load reading or (2B's, 4B's)) of each timing repeat."""
    run, manifest = _mini_run(tmp_path, "16gb", "tagging", "qwen3_5_2b", "qwen3_5_4b", 1.0, 3.0, ("a", "b"))
    def loads(units):
        units[0]["load_readings"], units[1]["load_readings"] = [base_load], [cand_load]
    _edit_units(run, loads)
    for r, (base, cand, load) in enumerate(repeats, 1):
        folder = _repeat_folder(run, r, ["p0"])
        loads = load if isinstance(load, tuple) else (load, load)
        for unit, latency, reading in (("qwen3_5_2b", base, loads[0]), ("qwen3_5_4b", cand, loads[1])):
            key = f"16gb|tagging|{unit}"
            ec.append_partial(ec.partial_path(str(folder / "results")),
                              {"model": key, "path": "p0", "state": "ok", "latency_s": latency})
            ec.append_partial(str(folder / "units.jsonl"), {"model": key, "state": "scored", "load_readings": [reading]})
    tiers = mc.analyze_run(str(run), manifest)
    cand = _candidate(tiers, "tagging", "qwen3_5_4b")
    return cand, mc.render_report_md({"env": {}, "manifest": manifest, "tiers": tiers})


@pytest.mark.parametrize("base_load,cand_load", [(QUIET, BUSY), (BUSY, QUIET)])
def test_an_untrusted_timing_of_either_side_decides_nothing(tmp_path, base_load, cand_load):
    cand, md = _timed(tmp_path, base_load, cand_load)
    assert cand["verdict"] == "ADVANCE" and cand["reasons"] == ["cost not judged (timing not trusted)"]
    assert "ADVANCE: cost not judged (timing not trusted)" in md and "no: cpu 90%" in md


def test_a_timing_without_a_load_reading_decides_nothing(tmp_path):
    """A worker killed near its last photo leaves its timings, but no reading of how busy the PC was."""
    run, manifest = _mini_run(tmp_path, "16gb", "tagging", "qwen3_5_2b", "qwen3_5_4b", 3.0, 3.0, ("a", "b"))
    _edit_units(run, lambda units: units[0].pop("load_readings"))
    tiers = mc.analyze_run(str(run), manifest)
    cand = _candidate(tiers, "tagging", "qwen3_5_4b")
    assert cand["reasons"] == ["cost not judged (timing not trusted)"]
    assert cand["speed"]["untrusted"] == ["no load reading"]


def test_quiet_repeats_decide_the_cost_when_the_main_run_was_loaded(tmp_path):
    cand, md = _timed(tmp_path, BUSY, BUSY, [(1.0, 2.0, QUIET), (1.1, 2.1, QUIET), (1.0, 9.0, BUSY)])
    assert cand["cost_compare"]["ratio"] == pytest.approx(2.05 / 1.05)          # the loaded repeat is left out
    assert cand["verdict"] == "ADVANCE" and cand["reasons"] == [] and cand["speed"]["claim"] == "slower"
    row = next(line for line in md.splitlines() if line.startswith("| Qwen3.5-4B | - | n/a | 3.00"))
    assert "| slower |" in row and row.endswith("| yes (1 timing run(s) left out) |")


def test_loaded_repeats_and_main_run_leave_the_cost_unjudged(tmp_path):
    cand, _ = _timed(tmp_path, QUIET, BUSY, [(1.0, 9.0, BUSY), (1.0, 9.0, BUSY)])
    assert cand["reasons"] == ["cost not judged (timing not trusted)"] and cand["speed"]["claim"] is None


# ===========================================================================
# A clearly worse, a clearly better and a borderline candidate per slot
# ===========================================================================

SLOT_NAMES = [f"q{i:02d}" for i in range(40)]


def _slot_run(tmp_path, slot, per_unit, names=SLOT_NAMES, tier="16gb"):
    """``per_unit``: {unit: f(i, name) -> values, or None for a failed photo}."""
    run = tmp_path / "srun"
    run.mkdir(exist_ok=True)
    for unit, values in per_unit.items():
        _add_unit(run, tier, slot, unit, names, values)
    return run, _manifest(names)


def _judge(tmp_path, slot, per_unit, unit, **kw):
    run, manifest = _slot_run(tmp_path, slot, per_unit, **kw)
    tiers = mc.analyze_run(str(run), manifest, vocab={"a", "b", "z"})
    cand = _candidate(tiers, slot, unit, kw.get("tier", "16gb"))
    return cand, mc.render_report_md({"env": {}, "manifest": manifest, "tiers": tiers})


def _quality_units(kind):
    rng = np.random.default_rng(5)
    truth = rng.normal(size=len(SLOT_NAMES))
    noisy = {k: truth + rng.normal(scale=s, size=len(SLOT_NAMES))
             for k, s in (("topiq", 0.8), ("iaa", 0.2), ("liqe", 0.2), ("mini", 0.8))}
    lite = {"worse": rng.normal(size=len(SLOT_NAMES)), "better": truth,
            "borderline": noisy["topiq"] + rng.normal(scale=0.1, size=len(SLOT_NAMES))}[kind]

    def one(**signals):
        return lambda i, n: {"signals": {k: float(v[i]) for k, v in signals.items()}}
    return {"topiq": one(aesthetic=noisy["topiq"], quality_score=noisy["topiq"]),
            "topiq_iaa": one(aesthetic_iaa=noisy["iaa"]), "liqe": one(liqe_score=noisy["liqe"]),
            "qrealign_mini": one(qrealign_aesthetic=noisy["mini"], qrealign_quality=noisy["mini"]),
            "qrealign_lite": one(qrealign_aesthetic=lite, qrealign_quality=lite)}


@pytest.mark.parametrize("kind,verdict,reasons", [
    ("worse", "HOLD", ["worse-agreement"]), ("better", "ADVANCE", []), ("borderline", "ADVANCE", [])])
def test_quality_verdict_end_to_end(tmp_path, kind, verdict, reasons):
    cand, md = _judge(tmp_path, "quality", _quality_units(kind), "qrealign_lite")
    assert (cand["verdict"], cand["reasons"]) == (verdict, reasons)
    lo, hi = cand["diff_ci"]
    assert {"worse": hi < 0 and cand["diff"] < 0, "better": lo > 0 and cand["diff"] > 0,
            "borderline": lo < 0 < hi}[kind]
    assert f"| scored | 0 | 40 | {cand['diff']:+.3f} |" in md


def _tagger(tags):
    return lambda i, n: {"tags": tags(i)}


@pytest.mark.parametrize("tags,verdict,reasons", [
    (lambda i: ["z"], "HOLD", ["low-overlap"]), (lambda i: ["a", "b"], "ADVANCE", []),
    (lambda i: ["a", "b"] if i % 10 < 3 else ["z"], "ADVANCE", [])])      # mean 0.30, interval either side
def test_tagging_verdict_end_to_end(tmp_path, tags, verdict, reasons):
    units = {"qwen3_5_2b": _tagger(lambda i: ["a", "b"]), "qwen3_5_4b": _tagger(tags)}
    cand, _ = _judge(tmp_path, "tagging", units, "qwen3_5_4b")
    assert (cand["verdict"], cand["reasons"]) == (verdict, reasons)


def _masker(tmp_path, unit, box_of):
    from PIL import Image
    folder = tmp_path / "srun" / "masks" / unit
    folder.mkdir(parents=True, exist_ok=True)

    def make(i, n):
        Image.fromarray(_mask(100, 100, box_of(i))).save(folder / f"{n}.png")
        return {"mask": f"masks/{unit}/{n}.png", "scores": {}}
    return make


_BASE_BOX = (10, 50, 10, 50)


@pytest.mark.parametrize("box_of,verdict,reasons", [
    (lambda i: (60, 90, 60, 90), "HOLD", ["subjects-differ"]),
    (lambda i: _BASE_BOX, "ADVANCE", []),
    (lambda i: (10, 50, 10, 45), "ADVANCE", []),                          # IoU 0.875: above 0.85, below 0.90
    (lambda i: _BASE_BOX if i % 2 else (10, 50, 10, 34), "ADVANCE", [])])  # median interval either side of 0.85
def test_saliency_verdict_end_to_end(tmp_path, box_of, verdict, reasons):
    units = {"birefnet_dynamic": _masker(tmp_path, "birefnet_dynamic", lambda i: _BASE_BOX),
             "birefnet_hr": _masker(tmp_path, "birefnet_hr", box_of)}
    cand, _ = _judge(tmp_path, "saliency", units, "birefnet_hr")
    assert (cand["verdict"], cand["reasons"]) == (verdict, reasons)


def test_five_percent_failed_photos_reject_through_the_analysis(tmp_path):
    units = {"qwen3_5_2b": _tagger(lambda i: ["a"]),
             "qwen3_5_4b": lambda i, n: None if i < 2 else {"tags": ["a"]}}
    cand, _ = _judge(tmp_path, "tagging", units, "qwen3_5_4b")
    assert cand["n_failed"] == 2 and cand["reasons"] == ["too-many-failed (2)"] and cand["verdict"] == "REJECT"


# --- an incomplete baseline never decides ---

def _baseline_cut(n_scored):
    units = _quality_units("better")
    full = units["topiq"]
    units["topiq"] = lambda i, n: full(i, n) if i < n_scored else None
    return units


@pytest.mark.parametrize("n_scored,verdict", [(8, "SKIPPED"), (38, "SKIPPED"), (39, "ADVANCE")])
def test_a_partial_baseline_gives_no_verdict_below_96_percent(tmp_path, n_scored, verdict):
    cand, md = _judge(tmp_path, "quality", _baseline_cut(n_scored), "qrealign_lite")
    assert cand["verdict"] == verdict and cand["n_common"] == n_scored
    if verdict == "SKIPPED":
        assert cand["reasons"] == [f"baseline-incomplete ({n_scored}/40)"]
        assert f"| {n_scored} | {cand['diff']:+.3f} |" in md


@pytest.mark.parametrize("unit", ["topiq", "liqe"])
def test_a_baseline_unit_that_never_ran_is_not_replaced_by_another(tmp_path, unit):
    units = _quality_units("worse")
    del units[unit]
    cand, _ = _judge(tmp_path, "quality", units, "qrealign_lite")
    assert cand["verdict"] == "SKIPPED" and cand["reasons"] == ["baseline-incomplete (0/40)"]


def test_the_faster_option_is_not_judged_on_a_partial_baseline_or_a_broken_run():
    assert mc.verdict("tagging", _ok(faster=True))["verdict"] == mc.FASTER_VERDICT
    worse = _ok(faster=True, jaccard_ci_hi=0.0, cost_ratio=99.0)
    assert mc.verdict("tagging", worse)["verdict"] == mc.FASTER_VERDICT
    assert mc.verdict("tagging", _ok(faster=True, state="failed:oom"))["verdict"] == "REJECT"
    assert mc.verdict("tagging", _ok(faster=True, n_total=100, n_common=8))["verdict"] == "SKIPPED"


def test_tags_outside_the_vocabulary_are_counted_in_the_report(tmp_path):
    units = {"qwen3_5_2b": _tagger(lambda i: ["a"]), "qwen3_5_4b": _tagger(lambda i: ["a", "made", "up"])}
    cand, md = _judge(tmp_path, "tagging", units, "qwen3_5_4b")
    assert cand["metrics"]["outside_vocab_cand"] == 80 and cand["metrics"]["outside_vocab_base"] == 0
    assert "Qwen3.5-4B: 80 (baseline: 0)" in md


# --- one photo's error, and what survives a late failure ---

def test_an_unreadable_photo_costs_that_photo_only(monkeypatch):
    import utils.image_loading as il
    from PIL import Image

    def load(path):
        if path == "bad":
            raise RuntimeError("RAW decode failed")
        return Image.new("RGB", (8, 8)), None
    monkeypatch.setattr(il, "load_image_from_path", load)
    pils, bounded = mc.load_batch(["a", "bad", "c"])
    assert [p is None for p in pils] == [False, True, False] and bounded[1] is None


def test_a_batch_error_costs_the_one_photo_that_raises():
    def run(pils, bounded):
        if "bad" in pils:
            raise RuntimeError("boom")
        return [{"ok": True, "values": {}} for _ in pils]
    got = mc.run_photos(types.SimpleNamespace(run=run), ["a", "bad", "c"], [1, 2, 3])
    assert [r["ok"] for r in got] == [True, False, True] and got[1]["values"]["error"] == "boom"


def test_a_licence_refusal_is_not_one_photos_error():
    def run(pils, bounded):
        raise licensing.LicenceError("no")
    with pytest.raises(licensing.LicenceError):
        mc.run_photos(types.SimpleNamespace(run=run), ["a"], [1])


def test_the_report_is_on_disk_before_the_images(tmp_path, monkeypatch):
    run, manifest = _write_run(tmp_path)

    def broken(*a):
        raise RuntimeError("RAW decode failed")
    monkeypatch.setattr(mc, "write_images", broken)
    with pytest.raises(RuntimeError):
        mc.write_report(str(run), manifest, {})
    assert (run / "results.json").exists() and "ADVANCE" in (run / "report.md").read_text(encoding="utf-8")


def test_one_broken_image_does_not_stop_the_pages(tmp_path, monkeypatch):
    import utils.image_loading as il
    from PIL import Image
    run, manifest = _write_run(tmp_path)

    def load(path):
        if path.endswith(NAMES[0]):
            raise RuntimeError("RAW decode failed")
        return Image.new("RGB", (20, 10)), None
    monkeypatch.setattr(il, "load_image_from_path", load)
    mc.write_report(str(run), manifest, {})
    assert (run / "review_16gb.html").exists() and (run / "img" / f"{NAMES[1]}.jpg").exists()


def test_the_report_is_written_before_the_timing_repeats(tmp_path, monkeypatch):
    out, args, _, reported = _run_all_setup(tmp_path, monkeypatch, [])
    pages = []
    monkeypatch.setattr(mc, "write_report", lambda *a, **k: pages.append(k.get("pages", True)))
    monkeypatch.setattr(mc, "run_timing", lambda *a: pages.append("timing"))
    args.timing_repeats = 1
    mc.run_all(args)
    assert pages == [False, "timing", True]


# --- a finished unit stays finished, and --resume repairs the rest ---

@pytest.mark.parametrize("exc,code", [(None, 0xC0000409), (subprocess.TimeoutExpired("x", 1), 0)])
def test_a_death_after_the_unit_record_does_not_touch_a_finished_unit(tmp_path, monkeypatch, exc, code):
    run, args, job = _job_setup(tmp_path, monkeypatch, exc=exc, code=code)
    key = "cpu|quality|liqe"
    ec.append_partial(ec.partial_path(str(run / "results")), {"model": key, "path": "w3.jpg", "state": "ok",
                                                             "values": {}})
    written = _die_after_the_record(run, monkeypatch, {"model": key, "state": "scored", "timed_out": False,
                                                       "n_done": 4}, exc=exc, code=code)
    mc.run_job(args, job, str(run))
    assert (run / "units.jsonl").read_bytes() == written[0]


@pytest.mark.parametrize("record", [None, {"state": "failed:exit-3"}, {"state": "scored", "timed_out": True}])
def test_resume_measures_again_a_unit_with_every_photo_but_no_good_record(tmp_path, monkeypatch, record):
    runner = FakeRunner()
    run, args, made = _worker_setup(tmp_path, monkeypatch, runner)
    key = "cpu|quality|liqe"
    _seed_ok(run, WORKER_NAMES)
    if record:
        ec.append_partial(str(run / "units.jsonl"), {"model": key, "fingerprint": _fp(), **record})
    args.resume = True
    assert mc.run_worker(args) == 0
    unit = mc.load_units(str(run))[key]
    assert made == ["liqe"] and runner.seen == WORKER_NAMES and unit["state"] == "scored" and not unit["timed_out"]


def test_a_half_written_line_does_not_swallow_the_next_record(tmp_path):
    path = str(tmp_path / "p.jsonl")
    ec.append_partial(path, {"model": "m", "path": "a"})
    with open(path, "a") as f:
        f.write('{"model": "m", "pa')
    ec.append_partial(path, {"model": "m", "path": "c"})
    assert [r["path"] for r in ec.load_partial_records(path)] == ["a", "c"]


# --- the worker ---

def test_decoding_is_not_timed(tmp_path, monkeypatch):
    run, args, _ = _worker_setup(tmp_path, monkeypatch, FakeRunner())

    def slow(files):
        time.sleep(0.3)
        return files, files
    monkeypatch.setattr(mc, "load_batch", slow)
    mc.run_worker(args)
    assert max(r["latency_s"] for r in _partial(run)) < 0.1


def test_the_time_guard_stops_a_unit(tmp_path, monkeypatch):
    run, args, _ = _worker_setup(tmp_path, monkeypatch, FakeRunner())
    args.max_minutes_per_candidate = -1
    mc.run_worker(args)
    assert not os.path.exists(run / "results.partial.jsonl") or not _partial(run)
    assert mc.load_units(str(run))["cpu|quality|liqe"]["timed_out"]


def test_each_photo_keeps_its_own_mask(tmp_path, monkeypatch):
    from PIL import Image
    runner = FakeRunner(lambda name, i: {"ok": True, "mask": np.full((4, 4), i * 50, dtype=np.uint8), "values": {}})
    run, args, _ = _worker_setup(tmp_path, monkeypatch, runner)
    args.model = "birefnet_dynamic"
    mc.run_worker(args)
    got = [int(np.asarray(Image.open(run / r["values"]["mask"]))[0, 0]) for r in _partial(run)]
    assert got == [0, 50, 100, 150]


def test_pyiqa_scores_the_bounded_image():
    pyiqa = mc.PyiqaRunner(mc.TIERS["cpu"], "liqe", "cpu")
    seen = []
    pyiqa.scorer = types.SimpleNamespace(score_batch=lambda imgs: seen.extend(imgs) or [1.0])
    pyiqa.run(["full"], ["bounded"])
    assert seen == ["bounded"]


def test_qrealign_times_the_production_call_only_on_the_bounded_image():
    calls = []

    def score_tasks(img, tasks):
        calls.append((img, tasks))
        return {t: 5.0 for t in tasks}
    runner = mc.QRealignRunner(mc.TIERS["cpu"], "qrealign_mini", "cpu")
    runner.scorer = types.SimpleNamespace(score_tasks=score_tasks)
    results = runner.run(["full"], ["bounded"])
    assert calls == [("bounded", ("aesthetic",))]                          # what the clock sees
    runner.finish(["bounded"], results)
    assert calls[1] == ("bounded", ("quality",))
    assert results[0] == {"ok": True, "values": {"signals": {"qrealign_aesthetic": 5.0, "qrealign_quality": 5.0}}}


# --- command line ---

def test_workers_run_offline():
    assert mc.worker_env({}, mc.TIERS["16gb"])["HF_HUB_OFFLINE"] == "1"


def test_a_resumed_run_passes_resume_to_the_worker(tmp_path, monkeypatch):
    run, args, job = _job_setup(tmp_path, monkeypatch)
    cmds = []
    monkeypatch.setattr(subprocess, "run", lambda cmd, **k: cmds.append(cmd) or types.SimpleNamespace(returncode=0))
    for resume in (False, True):
        args.resume = resume
        mc.run_job(args, job, str(run))
    assert "--resume" not in cmds[0] and "--resume" in cmds[1]


@pytest.mark.parametrize("mode", [["--worker", "--tier", "12gb", "--model", "topiq"], ["--set-dir", "s"]])
def test_cap_gib_reaches_the_12gb_tier(tmp_path, monkeypatch, mode):
    monkeypatch.setitem(mc.TIERS, "12gb", mc.TIERS["12gb"])
    seen = []
    for name in ("run_worker", "run_all"):
        monkeypatch.setattr(mc, name, lambda args: seen.append(mc.TIERS["12gb"].cap_gib))
    mc.main(["--out", str(tmp_path), "--cap-gib", "9.5", *mode])
    assert seen == [9.5]


def test_dry_run_names_the_units_whose_weights_are_missing(monkeypatch, capsys):
    monkeypatch.setattr(mc, "weight_files", lambda unit: None if unit == "liqe" else [])
    assert mc.main(["--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "weights not downloaded for LIQE (liqe)" in out and "TOPIQ (topiq)" not in out


# --- a killed worker, failed photos as timings, the table ratio ---

@pytest.mark.parametrize("record", [None, {"state": "failed:exit-3"}])
def test_resume_measures_a_killed_worker_again_and_only_once(tmp_path, monkeypatch, record):
    runner = FakeRunner()
    run, args, made = _worker_setup(tmp_path, monkeypatch, runner)
    key = "cpu|quality|liqe"
    _seed_ok(run, WORKER_NAMES[:3])
    if record:
        ec.append_partial(str(run / "units.jsonl"), {"model": key, "fingerprint": _fp(), **record})
    args.resume = True
    assert mc.run_worker(args) == 0
    assert runner.seen == WORKER_NAMES and mc.load_units(str(run))[key]["n_done"] == 4
    assert mc.run_worker(args) == 0                              # the repaired unit is finished
    assert made == ["liqe"]


def test_failed_photos_are_not_timings():
    records = [{"latency_s": 5.0, "state": "ok"}] * 6 + [{"latency_s": 0.001, "state": s}
                                                          for s in ("failed", "oom") * 4]
    assert mc.latency_stats(records)["median_s"] == 5.0


@pytest.mark.parametrize("state,broken", [("scored", True), ("failed:exit-3", False)])
def test_a_broken_timing_repeat_is_skipped(tmp_path, state, broken):
    run, manifest = _mini_run(tmp_path, "16gb", "tagging", "qwen3_5_2b", "qwen3_5_4b", 1.0, 5.0, ("a", "b"))
    for r in (1, 2):
        folder = _repeat_folder(run, r, [f"p{i}" for i in range(12)])
        for unit, unit_state in (("qwen3_5_2b", "scored"), ("qwen3_5_4b", state)):
            key = f"16gb|tagging|{unit}"
            for i in range(12):
                fast = unit == "qwen3_5_4b"                      # 6 quick photos, then it breaks
                ec.append_partial(ec.partial_path(str(folder / "results")),
                                  {"model": key, "path": f"p{i}", "latency_s": 0.001 if fast else 1.0,
                                   "state": "failed" if fast and broken and i >= 6 else "ok"})
            ec.append_partial(str(folder / "units.jsonl"), {"model": key, "state": unit_state, "load_readings": [QUIET]})
    cand = _candidate(mc.analyze_run(str(run), manifest), "tagging", "qwen3_5_4b")
    assert cand["cost_compare"]["ratio"] == pytest.approx(5.0)
    assert (cand["verdict"], cand["reasons"]) == ("HOLD", ["slow"])


@pytest.mark.parametrize("repeats,shown", [([(1.0, 2.0, QUIET)] * 2, "2.00x"), ([], "n/a")])
def test_the_table_ratio_uses_the_trusted_times(tmp_path, repeats, shown):
    _, md = _timed(tmp_path, BUSY, BUSY, repeats)                # the main run says 3x, under load
    row = next(line for line in md.splitlines() if line.startswith("| Qwen3.5-4B | - | n/a | 3.00"))
    assert row.split("|")[-3].split(",")[0].strip() == shown


# --- damaged mask, one bad saliency photo, missing shard, coverage ---

@pytest.mark.parametrize("damage", [b"not a png", b"\x89PNG\r\n\x1a\n\x00\x00", None])
def test_a_damaged_mask_costs_that_photo_only(tmp_path, damage):
    units = {u: _masker(tmp_path, u, lambda i: _BASE_BOX) for u in ("birefnet_dynamic", "birefnet_hr")}
    run, manifest = _slot_run(tmp_path, "saliency", units)
    mask = run / "masks" / "birefnet_hr" / "q03.png"
    if damage is None:
        mask.unlink()
    else:
        mask.write_bytes(damage)
    tiers = mc.analyze_run(str(run), manifest)
    cand = _candidate(tiers, "saliency", "birefnet_hr")
    assert (cand["n_failed"], cand["n_common"], cand["verdict"]) == (1, 39, "ADVANCE")
    assert "mask" not in cand["photos"]["q03"]
    mc.render_report_md({"env": {}, "manifest": manifest, "tiers": tiers})


def test_one_bad_saliency_photo_does_not_cost_its_batch():
    from PIL import Image

    class Scorer:
        def iter_mask_batches(self, images, batch_size=None):
            if any(im.width == 13 for im in images):
                raise ValueError("bad photo")
            yield [np.zeros((8, 8), np.uint8) for _ in images]

        def score_batch(self, pils, rebuild):
            try:
                list(self.iter_mask_batches(pils))
            except ValueError:
                return [{"subject_prominence": None} for _ in pils]
            return [{"subject_prominence": 1.0} for _ in pils]
    runner = mc.SaliencyRunner(mc.TIERS["16gb"], "birefnet_dynamic", "cpu")
    runner.scorer = Scorer()
    pils = [Image.new("RGB", (w, 8)) for w in (8, 13, 9, 10)]
    assert [r["ok"] for r in runner.run(pils, pils)] == [True, False, True, True]


def test_a_missing_shard_is_missing_weights(tmp_path, monkeypatch):
    monkeypatch.setenv("HF_HUB_CACHE", str(tmp_path))
    repo, revision = mc.PINNED_REVISIONS["qwen3_5_0_8b"]
    shards = ["model-00001-of-00002.safetensors", "model-00002-of-00002.safetensors"]
    _fake_snapshot(tmp_path, repo, revision + "x", {shards[0]: 1})
    snap = Path(mc.snapshot_dir(repo, revision))
    (snap / "model.safetensors.index.json").write_text(json.dumps({"weight_map": {"a": shards[0], "b": shards[1]}}))
    assert mc.weight_files("qwen3_5_0_8b") is None
    (snap / shards[1]).write_bytes(b"x")
    assert len(mc.weight_files("qwen3_5_0_8b")) == 2


def test_two_sides_failing_different_photos_is_not_called_an_incomplete_baseline(tmp_path):
    full = _quality_units("better")
    units = dict(full)
    units["qrealign_lite"] = lambda i, n: None if i == 0 else full["qrealign_lite"](i, n)
    units["topiq"] = lambda i, n: None if i == 1 else full["topiq"](i, n)
    cand, _ = _judge(tmp_path, "quality", units, "qrealign_lite")
    assert cand["n_common"] == 38
    assert (cand["verdict"], cand["reasons"]) == ("SKIPPED", ["too-few-common-photos (38/40)"])


# --- faults the suite did not notice ---

def test_another_programs_video_memory_distrusts_the_timing(tmp_path):
    base = {"cpu_pct": 1.0, "gpu_util_pct": 0, "vram_gib": 1.0}
    cand, _ = _timed(tmp_path, base, {**base, "vram_gib": 6.0})
    assert cand["reasons"] == ["cost not judged (timing not trusted)"]


def test_a_permissive_model_that_is_not_tied_does_not_win():
    rows = [_row("a", "no", 0.05, [-0.01, 0.1]), _row("b", "yes", -0.2, [-0.3, -0.1])]
    assert mc.pick_winner(rows, "no")["id"] == "a"


def test_a_failed_qrealign_quality_call_fails_the_photo():
    def score_tasks(img, tasks):
        if tasks == ("quality",):
            raise RuntimeError("boom")
        return {t: 5.0 for t in tasks}
    runner = mc.QRealignRunner(mc.TIERS["cpu"], "qrealign_mini", "cpu")
    runner.scorer = types.SimpleNamespace(score_tasks=score_tasks)
    results = runner.run(["full"], ["bounded"])
    runner.finish(["bounded"], results)
    assert not results[0]["ok"]


def test_the_faster_table_gives_the_reason_and_the_recovered_ooms(tmp_path):
    units = {"qwen3_5_2b": _tagger(lambda i: ["a"]), "qwen3_5_0_8b": lambda i, n: None if i < 2 else {"tags": ["a"]}}
    run, manifest = _slot_run(tmp_path, "tagging", units)
    ec.append_partial(str(run / "units.jsonl"), {"model": "16gb|tagging|qwen3_5_0_8b", "state": "scored",
                                                 "max_reserved_gib": 1.0, "oom_events": 7})
    md = mc.render_report_md({"env": {}, "manifest": manifest, "tiers": mc.analyze_run(str(run), manifest, vocab={"a"})})
    assert "| 7 | REJECT: too-many-failed (2) |" in md


# --- a really killed worker: the parent, the child process and --resume ---

_FAKE_WORKER = """
import dataclasses, importlib.util, json, os, signal, sys, time, types

spec = importlib.util.spec_from_file_location("model_candidates_ab", HARNESS)
mc = importlib.util.module_from_spec(spec)
sys.modules["model_candidates_ab"] = mc
spec.loader.exec_module(mc)

plan = json.loads(os.environ["FAKE_PLAN"])
clock, peak = [0.0], [1.0]
mc.TIERS["16gb"] = dataclasses.replace(mc.TIERS["16gb"], device="cpu")          # no torch in the worker
mc.time = types.SimpleNamespace(perf_counter=lambda: clock[0], monotonic=lambda: clock[0], sleep=time.sleep)
mc.read_load = lambda: {"cpu_pct": 90.0 if plan.get("busy") else 1.0, "gpu_util_pct": None, "vram_gib": None}
mc.load_batch = lambda files: ([os.path.basename(f) for f in files],) * 2


class Sampler:
    def __init__(self, **kw): pass
    def start(self): pass
    def finish(self): return {"rss_peak_gib": peak[0], "nvml_peak_gib": None}


class Runner:
    batch_size, output_kind, extra = 2, "vlm_tags", {}

    def load(self):
        if plan.get("fail_load"):
            raise RuntimeError("no memory to load")

    def run(self, pils, bounded):
        out = []
        for name in pils:
            with open(plan["ran"], "a") as f:
                f.write(name + "\\n")
            clock[0] += plan["seconds"]
            if name == plan.get("heavy"):
                peak[0] = 12.0
            out.append({"ok": name != plan.get("bad"), "values": {"tags": ["a"]}})
        if name == plan.get("stop_after"):
            clock[0] += 1e6                                                     # the time guard fires next
        return out

    def finish(self, bounded, results): pass
    def close(self): pass


mc.ResourceSampler, mc.make_runner = Sampler, lambda *a: Runner()
append, written = mc.append_partial, [0]


def append_and_die(path, record):
    append(path, record)
    if path.endswith(".partial.jsonl"):
        written[0] += 1
        if written[0] == plan.get("kill_after"):
            os.kill(os.getpid(), getattr(signal, "SIGKILL", signal.SIGTERM))


mc.append_partial = append_and_die
sys.exit(mc.main(sys.argv[1:]))
"""

KILL_NAMES = [f"q{i:02d}" for i in range(40)]
_BASE, _CAND = "qwen3_5_2b", "qwen3_5_4b"


def _attempts(tmp_path, monkeypatch, name, unit, attempts):
    """The other unit finished cleanly; ``unit`` runs once per plan in ``attempts``, each in its own process.

    -> (verdict, reasons, cost ratio), the photos each attempt ran, the run directory."""
    monkeypatch.setitem(mc.TIERS, "16gb", dataclasses.replace(mc.TIERS["16gb"], device="cpu"))
    wrapper = tmp_path / "fake_worker.py"
    harness = os.path.join(_REPO_ROOT, "scripts", "model_candidates_ab.py")
    wrapper.write_text(f"HARNESS = {harness!r}\nimport sys\nsys.path.insert(0, {_REPO_ROOT!r})\n" + _FAKE_WORKER)
    monkeypatch.setattr(mc, "__file__", str(wrapper))
    run = tmp_path / name
    run.mkdir()
    (run / "manifest.json").write_text(json.dumps(_manifest(KILL_NAMES)))
    ran = []

    def launch(who, plan, resume):
        seconds = plan.pop("seconds", 1.0 if who == _BASE else 3.0)
        log_ = tmp_path / f"{name}-{len(ran)}.ran"
        monkeypatch.setenv("FAKE_PLAN", json.dumps({**plan, "seconds": seconds, "ran": str(log_)}))
        args = types.SimpleNamespace(max_minutes_per_candidate=5, cap_gib=11.7, resume=resume, no_retry_failed=False)
        mc.run_job(args, mc.Job("16gb", "tagging", who, "x"), str(run))
        ran.append(log_.read_text().split() if log_.exists() else [])

    launch(_CAND if unit == _BASE else _BASE, {}, False)
    for i, plan in enumerate(attempts):
        launch(unit, dict(plan), i > 0)
    tiers = mc.analyze_run(str(run), _manifest(KILL_NAMES), vocab={"a"})
    cand = _candidate(tiers, "tagging", _CAND)
    return (cand["verdict"], cand["reasons"], cand["cost_compare"]["ratio"]), ran[1:], run


_HEAVY = {"heavy": "q20"}                       # one photo needs 12 GiB
_LOADED = {"busy": True, "seconds": 2.4}        # the baseline timed under load: 3x would read as 1.25x


_OVER, _SLOW = ("REJECT", ["over-budget"], 3.0), ("HOLD", ["slow"], 3.0)


@pytest.mark.parametrize("unit,clean,want", [(_CAND, _HEAVY, _OVER), (_BASE, {}, _SLOW)], ids=["heavy", "plain"])
def test_an_uninterrupted_unit_gets_this_outcome(tmp_path, monkeypatch, unit, clean, want):
    """What the repaired runs below are compared with."""
    got, _, _ = _attempts(tmp_path, monkeypatch, "clean", unit, [clean])
    assert got == want


@pytest.mark.parametrize("unit,want,attempts", [
    (_CAND, _OVER, [{**_HEAVY, "kill_after": 38}, {"fail_load": True}, _HEAVY]),
    (_CAND, _OVER, [{**_HEAVY, "kill_after": 38}, {**_HEAVY, "stop_after": "q09"}, _HEAVY]),
    (_CAND, _OVER, [{**_HEAVY, "kill_after": 38}, {**_HEAVY, "kill_after": 20}, _HEAVY]),
    (_BASE, _SLOW, [{**_LOADED, "kill_after": 38}, {"fail_load": True}, {}]),
    (_BASE, _SLOW, [{**_LOADED, "kill_after": 38}, {"stop_after": "q09"}, {}]),
], ids=["load-fails", "stopped", "killed-twice", "loaded-baseline-load-fails", "loaded-baseline-stopped"])
def test_a_repaired_unit_is_judged_like_an_uninterrupted_one(tmp_path, monkeypatch, unit, want, attempts):
    got, _, _ = _attempts(tmp_path, monkeypatch, "cut", unit, attempts)
    assert got == want


def test_a_retry_killed_after_its_last_photo_keeps_nothing_uncovered(tmp_path, monkeypatch):
    failed, retried = {"bad": "q07"}, {"heavy": "q07"}              # the retry of q07 is what needs 12 GiB
    got, ran, run = _attempts(tmp_path, monkeypatch, "cut", _CAND, [failed, {**retried, "kill_after": 1}])
    assert got[0] == "REJECT" and got[1][0].startswith("failed:exit")   # the old record does not cover the retry
    got, ran, _ = _attempts(tmp_path, monkeypatch, "cut2", _CAND, [failed, {**retried, "kill_after": 1}, retried])
    assert got == _OVER
    assert ran[-1] == ["q07"]


def test_a_clean_stop_resumes_without_redoing_covered_photos(tmp_path, monkeypatch):
    got, ran, run = _attempts(tmp_path, monkeypatch, "cut", _CAND, [{"stop_after": "q09"}, {}])
    assert got == _SLOW
    assert ran == [KILL_NAMES[:10], KILL_NAMES[10:]]


def test_dropping_uncovered_lines_leaves_every_other_byte(tmp_path):
    path = tmp_path / "p.jsonl"
    other, torn = b'{"model":"b",  "path": "x"}\r\n', b'{"model": "a", "pa\n'
    mine = [json.dumps({"model": "a", "path": p}).encode() + b"\n" for p in "xyz"]
    path.write_bytes(mine[0] + other + mine[1] + torn + mine[2] + other)
    mc.drop_uncovered(str(path), "a", 1)
    assert path.read_bytes() == mine[0] + other + torn + other


@pytest.mark.parametrize("index", ["", "{", "[]", "{}", '{"weight_map": {}}', '{"weight_map": 3}'])
def test_a_malformed_shard_index_is_missing_weights(tmp_path, monkeypatch, index):
    monkeypatch.setenv("HF_HUB_CACHE", str(tmp_path))
    repo, revision = mc.PINNED_REVISIONS["qwen3_5_0_8b"]
    _fake_snapshot(tmp_path, repo, revision + "x", {"model.safetensors": 1})
    (Path(mc.snapshot_dir(repo, revision)) / "model.safetensors.index.json").write_text(index)
    assert mc.weight_files("qwen3_5_0_8b") is None


def test_a_file_briefly_held_open_does_not_stop_the_repair(tmp_path, monkeypatch):
    path = tmp_path / "p.jsonl"
    path.write_bytes(b'{"model": "a"}\n')
    held, replace = [True, True], os.replace

    def locked(src, dst):
        if held:
            held.pop()
            raise PermissionError("held")
        replace(src, dst)
    monkeypatch.setattr(os, "replace", locked)
    monkeypatch.setattr(mc.time, "sleep", lambda s: None)
    mc.drop_uncovered(str(path), "a", 0)
    assert path.read_bytes() == b"" and not held


# --- found by the smoke run ---

@pytest.mark.parametrize("found", [None, "/usr/bin/exiftool"])
def test_a_run_without_exiftool_does_not_start(monkeypatch, found):
    from processing import xmp_export
    monkeypatch.setattr(xmp_export, "_resolve_exiftool", lambda: found)
    monkeypatch.setattr(mc, "load_reference_set", lambda set_dir, limit=None: _manifest())
    problems = mc.run_preflight(types.SimpleNamespace(set_dir="s", limit=None))
    assert any("exiftool not found" in p for p in problems) == (found is None)


def test_the_timing_of_a_failed_unit_is_not_trusted(tmp_path):
    run, manifest = _mini_run(tmp_path, "16gb", "tagging", "qwen3_5_2b", "qwen3_5_4b", 1.0, 3.0, ("a", "b"))
    ec.append_partial(str(run / "units.jsonl"), {"model": "16gb|tagging|qwen3_5_4b", "state": "failed:exit-3",
                                                 "load_readings": [QUIET]})
    cand = _candidate(mc.analyze_run(str(run), manifest), "tagging", "qwen3_5_4b")
    assert cand["speed"]["seconds"] is None and cand["speed"]["untrusted"] == ["no load reading"]


def test_a_unit_that_never_ran_has_no_trusted_timing(tmp_path):
    _, md = _judge(tmp_path, "tagging", {"qwen3_5_2b": _tagger(lambda i: ["a"])}, "qwen3_5_4b")
    row = next(line for line in md.splitlines() if line.startswith("| Qwen3.5-4B | - | n/a | n/a"))
    assert row.endswith("| n/a |")


# --- MiniCPM-V and the smaller / newer subject-mask models ---

_NEW_PINS = {
    "minicpm_v4_7_1b": ("openbmb/MiniCPM-V-4.7-1B", "ad9bf379"),
    "minicpm_v4_7_1b_s9": ("openbmb/MiniCPM-V-4.7-1B", "ad9bf379"),
    "birefnet_dynamic_512": ("ZhengPeng7/BiRefNet_dynamic", "78e1ef2c"),
    "birefnet_lite": ("ZhengPeng7/BiRefNet_lite", "2ae66b9b"),
    "birefnet_v2_lite": ("ZhengPeng7/BiRefNet-V2_lite-DIS5K", "d7cd1a56"),
    "birefnet_v2_hrsod": ("ZhengPeng7/BiRefNet-V2-HRSOD", "1fbdef2f"),
}


def test_the_new_units_are_pinned_and_sized():
    assert {unit: mc.PINNED_REVISIONS[unit] for unit in _NEW_PINS} == _NEW_PINS
    saliency = {u for u in mc.PINNED_REVISIONS if mc.UNITS[u].slot == "saliency"}
    assert set(mc.SALIENCY_RESOLUTION) == saliency       # every unit built outside the production loader
    assert mc.SALIENCY_RESOLUTION["birefnet_dynamic_512"] == 512
    assert mc.MINICPM_SLICES == {"minicpm_v4_7_1b": 1, "minicpm_v4_7_1b_s9": None}


@pytest.mark.parametrize("unit,commercial,weights", [
    ("minicpm_v4_7_1b", "yes", "Apache-2.0"),
    ("minicpm_v4_7_1b_s9", "yes", "Apache-2.0"),
    ("birefnet_lite", "yes", "MIT"),
    ("birefnet_v2_lite", "unclear", "MIT + DINOv3 License"),
    ("birefnet_v2_hrsod", "unclear", "MIT + DINOv3 License"),
])
def test_the_new_licences_carry_their_source(unit, commercial, weights):
    lic = mc.unit_licence(unit)
    assert (lic["commercial"], lic["weights"]) == (commercial, weights)
    assert lic["url"].startswith("https://huggingface.co/" + _NEW_PINS[unit][0])


@pytest.mark.parametrize("unit,expected", [
    ("minicpm_v4_7_1b", {"cpu": "timing", "8gb": "candidate", "12gb": "faster", "16gb": "faster"}),
    ("minicpm_v4_7_1b_s9", {"cpu": "timing", "8gb": "candidate", "12gb": "faster", "16gb": "faster"}),
    ("birefnet_v2_lite", dict.fromkeys(("cpu", "8gb", "12gb", "16gb"), "candidate")),
    ("birefnet_lite", dict.fromkeys(("cpu", "8gb"), "candidate")),
    ("birefnet_v2_hrsod", {"16gb": "candidate"}),
    ("birefnet_dynamic_512", {"cpu": "candidate"}),
])
def test_where_each_new_unit_runs_and_as_what(unit, expected):
    assert {j.tier: j.role for j in mc.build_jobs() if j.unit == unit} == expected


def test_a_timing_candidate_scores_a_few_of_the_tiers_photos():
    photos = [_photo(f"p{i:02d}", cases=("c",)) for i in range(20)]
    manifest = {"photos": photos, "cases": {"c": "g"}, "cpu_ids": [p["id"] for p in photos[:12]]}
    few = mc.job_ids(manifest, "cpu", "minicpm_v4_7_1b")
    assert len(few) == mc.FEW_PHOTOS and set(few) <= set(manifest["cpu_ids"])
    assert mc.job_ids(manifest, "cpu", "clip_sim") == manifest["cpu_ids"]
    assert len(mc.job_ids(manifest, "8gb", "minicpm_v4_7_1b")) == 20


def test_a_timing_candidate_gets_no_verdict_and_is_complete_on_its_few_photos(tmp_path):
    units = {"clip_sim": _tagger(lambda i: ["a"]), "minicpm_v4_7_1b": _tagger(lambda i: ["b"])}
    run = tmp_path / "srun"
    manifest = _manifest()
    few = mc.job_ids(manifest, "cpu", "minicpm_v4_7_1b")
    run.mkdir()
    for unit, names in (("clip_sim", manifest["cpu_ids"]), ("minicpm_v4_7_1b", few)):
        key = mc.composite_key("cpu", "tagging", unit)
        for i, name in enumerate(names):
            ec.append_partial(mc.partial_path(str(run / "results")), {
                "model": key, "tier": "cpu", "slot": "tagging", "unit": unit, "path": name, "state": "ok",
                "latency_s": 2.0, "warmup": False, "values": units[unit](i, name)})
        ec.append_partial(str(run / "units.jsonl"), {"model": key, "state": "scored"})
    data = mc.analyze_run(str(run), manifest)["cpu"]["slots"]["tagging"]
    cand = next(c for c in data["candidates"] if c["id"] == "minicpm_v4_7_1b")
    assert (cand["state"], cand["verdict"], cand["reasons"]) == ("scored", mc.TIMING_VERDICT, [])
    assert cand["metrics"] == {} and data["winner"] is None


def test_score_change_counts_movement_and_lost_subjects():
    got = mc.score_change([(5.0, 5.2), (5.0, 7.0), (6.0, 5.0), (4.0, None), (None, 3.0), (None, None)])
    assert (got["n"], got["moved"], got["lost"], got["gained"]) == (3, 2, 1, 1)
    assert got["mean_diff"] == pytest.approx((0.2 + 2.0 - 1.0) / 3)
    assert got["mean_abs_diff"] == pytest.approx((0.2 + 2.0 + 1.0) / 3)
    empty = mc.score_change([(None, None)])
    assert empty["n"] == 0 and empty["mean_abs_diff"] is None


def test_the_report_shows_the_subject_score_changes(tmp_path):
    def scored_masker(unit, sharpness):
        make = _masker(tmp_path, unit, lambda i: _BASE_BOX)
        return lambda i, n: {**make(i, n), "scores": dict.fromkeys(mc.SUBJECT_SCORES, sharpness)}
    units = {"birefnet_dynamic": scored_masker("birefnet_dynamic", 4.0),
             "birefnet_v2_lite": scored_masker("birefnet_v2_lite", 6.0)}
    cand, md = _judge(tmp_path, "saliency", units, "birefnet_v2_lite")
    assert set(cand["metrics"]["score_change"]) == set(mc.SUBJECT_SCORES)
    n = cand["n_common"]
    assert f"| {cand['label']} | bg_separation | {n} | +2.00 | 2.00 | 2.00 | {n} | 0 | 0 |" in md


def test_outside_share_and_captions_reach_the_report(tmp_path):
    def captioned(i, n):
        return {"tags": ["a", "made"], **({"caption": "A pier | at dusk."} if i == 0 else {})}
    cand, md = _judge(tmp_path, "tagging", {"qwen3_5_2b": _tagger(lambda i: ["a"]),
                                            "minicpm_v4_7_1b": captioned}, "minicpm_v4_7_1b")
    assert cand["metrics"]["outside_share_cand"] == pytest.approx(0.5)
    assert cand["metrics"]["outside_share_base"] == 0.0
    assert "Share of all answers: 50.0% (baseline: 0.0%)" in md
    assert f"| {cand['label']} | A pier / at dusk. |" in md


def test_captions_go_to_the_first_photos_of_a_captioning_unit_only():
    class Tagger:
        calls = []

        def generate(self, image, prompt, max_new_tokens):
            self.calls.append((image, prompt))
            return " words "
    runner = mc.VlmRunner(mc.TIERS["cpu"], "minicpm_v4_7_1b", "cpu")
    runner.tagger = Tagger()
    results = [{"ok": i != 1, "values": {}} for i in range(mc.CAPTION_PHOTOS + 3)]
    runner.finish(list(range(len(results))), results)
    captioned = [i for i, r in enumerate(results) if "caption" in r["values"]]
    assert captioned == [0, *range(2, mc.CAPTION_PHOTOS + 1)]
    assert results[0]["values"]["caption"] == "words" and Tagger.calls[0][1] == mc.CAPTION_PROMPT
    split = mc.VlmRunner(mc.TIERS["cpu"], "minicpm_v4_7_1b", "cpu")
    split.tagger = Tagger()
    batches = [[{"ok": True, "values": {}} for _ in range(n)] for n in (mc.CAPTION_PHOTOS - 1, 3)]
    for batch in batches:                                                 # the worker calls it once per batch
        split.finish(list(range(len(batch))), batch)
    assert sum("caption" in r["values"] for batch in batches for r in batch) == mc.CAPTION_PHOTOS
    other = mc.VlmRunner(mc.TIERS["16gb"], "qwen3_5_4b", "cuda")           # not a captioning unit
    other.tagger = Tagger()
    before, plain = len(Tagger.calls), [{"ok": True, "values": {}}]
    other.finish([0], plain)
    assert len(Tagger.calls) == before and plain[0]["values"] == {}


def test_a_failed_caption_never_fails_the_photo():
    class Tagger:
        calls = 0

        def generate(self, image, prompt, max_new_tokens):
            self.calls += 1
            if self.calls == 1:
                raise RuntimeError("generate failed")
            return "a pier"
    runner = mc.VlmRunner(mc.TIERS["cpu"], "minicpm_v4_7_1b", "cpu")
    runner.tagger = Tagger()
    results = [{"ok": True, "values": {}} for _ in range(2)]
    runner.finish([0, 1], results)
    assert results == [{"ok": True, "values": {}}, {"ok": True, "values": {"caption": "a pier"}}]


@pytest.mark.parametrize("slices", [1, None])
def test_minicpm_takes_the_production_prompt_with_thinking_off(slices):
    seen = {}

    class Processor:
        def apply_chat_template(self, turns, **kwargs):
            seen.update(turns=turns, kwargs=kwargs)
            return {"input_ids": "ids"}
    config = mc.build_tier_config("16gb")
    tagger = mc.minicpm_tagger(mc.vlm_settings(config, "minicpm_v4_7_1b"), config, slices)
    tagger.processor, tagger.model = Processor(), types.SimpleNamespace(device="cpu")
    tagger._single_image_inputs("img", tagger._build_prompt())
    from models.vlm_tagger import VLMTagger
    production = VLMTagger(mc.vlm_settings(config, "qwen3_5_2b"), config)._build_prompt()
    assert [turn[0]["content"][1]["text"] for turn in seen["turns"]] == [production]
    assert seen["kwargs"]["enable_thinking"] is False and seen["kwargs"]["downsample_mode"] == "16x"
    assert seen["kwargs"].get("max_slice_nums") == slices and ("max_slice_nums" in seen["kwargs"]) == bool(slices)


class _Param:
    def __init__(self):
        self.dtype = "torch.float32"


class _Castable:
    def __init__(self):
        self.param = _Param()

    def to(self, dtype):
        self.param.dtype = dtype

    def parameters(self):
        return iter([self.param])


def test_only_the_saliency_candidates_are_cast():
    assert mc.SALIENCY_PRECISION == {"birefnet_lite": "float16", "birefnet_v2_lite": "bfloat16",
                                     "birefnet_v2_hrsod": "bfloat16"}
    assert set(mc.SALIENCY_PRECISION) <= set(mc.SALIENCY_RESOLUTION)


@pytest.mark.parametrize("unit,device,dtype", [
    ("birefnet_v2_lite", "cuda", "bfloat16"), ("birefnet_v2_hrsod", "cuda", "bfloat16"),
    ("birefnet_lite", "cuda", "float16"), ("birefnet_lite", "cpu", "float32"), ("birefnet_dynamic", "cuda", "float32")])
def test_a_candidate_is_cast_on_the_gpu_only_and_its_precision_recorded(monkeypatch, unit, device, dtype):
    torch = types.SimpleNamespace(float16="torch.float16", bfloat16="torch.bfloat16",
                                  cuda=types.SimpleNamespace(empty_cache=lambda: None))
    monkeypatch.setitem(sys.modules, "torch", torch)
    runner = mc.SaliencyRunner(mc.TIERS["cpu" if device == "cpu" else "16gb"], unit, device)
    runner.scorer = types.SimpleNamespace(model=_Castable())
    runner.set_precision()
    assert runner.extra["dtype"] == dtype


def test_a_subject_finder_on_openvino_is_recorded_as_such_until_it_falls_back(monkeypatch):
    monkeypatch.setitem(sys.modules, "torch", types.SimpleNamespace())

    class Scorer:
        model, gives_up = None, False
        iter_mask_batches = None

        def score_batch(self, pils, rebuild):
            if self.gives_up:
                self.model = _Castable()
            return [{} for _ in pils]
    runner = mc.SaliencyRunner(mc.TIERS["cpu"], "birefnet_dynamic", "cpu")
    runner.scorer = Scorer()
    runner.set_precision()
    runner.run(["a"], [None])
    assert runner.extra["dtype"] == "openvino"
    runner.scorer.gives_up = True
    runner.run(["a"], [None])
    assert runner.extra["dtype"] == "openvino, then PyTorch"


def test_the_cost_table_names_the_precision_and_the_forward_batch(tmp_path):
    manifest = _manifest()
    run, _ = _slot_run(tmp_path, "saliency", {u: _masker(tmp_path, u, lambda i: _BASE_BOX)
                                              for u in ("birefnet_dynamic", "birefnet_v2_lite")})

    def measured(units):
        units[1].update(dtype="bfloat16", batch_size=8, forward_batch=3)
    _edit_units(run, measured)
    tiers = mc.analyze_run(str(run), manifest)
    cost = _candidate(tiers, "saliency", "birefnet_v2_lite")["cost"]
    assert (cost["dtype"], cost["forward_batch"]) == ("bfloat16", 3)
    md = mc.render_report_md({"env": {}, "manifest": manifest, "tiers": tiers})
    label = mc.UNITS["birefnet_v2_lite"].label
    cells = next(line for line in md.splitlines() if line.startswith(f"| {label} | bfloat16")).split(" | ")
    assert cells[6] == "3"                                        # the forward batch, not the harness's 8


# --- --resume reuses a unit only when nothing that shapes its result changed ---

_EARLIER = {"none": None, "not-preflighted": {"state": "not-preflighted"}, "scored": {"state": "scored"},
            "partial": {"state": "scored", "timed_out": True}, "failed": {"state": "failed:exit-3"}}
# (--resume, weights cached, fingerprint equal) -> (without earlier results, with them)
_TRUTH = {(True, True, True): ("resume", "resume"), (True, True, False): ("resume", "rerun"),
          (True, False, True): ("mark", "keep"), (True, False, False): ("mark", "mark"),
          (False, True, True): ("resume", "resume"), (False, True, False): ("resume", "resume"),
          (False, False, True): ("mark", "mark"), (False, False, False): ("mark", "mark")}


@pytest.mark.parametrize("earlier", list(_EARLIER))
@pytest.mark.parametrize("resume,cached,same", list(_TRUTH))
def test_resume_truth_table(earlier, resume, cached, same):
    want = _TRUTH[resume, cached, same][earlier not in ("none", "not-preflighted")]
    assert mc.resume_action(_EARLIER[earlier], resume, cached, same) == want


@pytest.mark.parametrize("part", ["set", "photos", "tier", "checkpoint", "config", "code", "libs", "precision",
                                  "batch"])
def test_the_fingerprint_names_what_changed(tmp_path, monkeypatch, part):
    monkeypatch.setattr(mc, "weight_sources", lambda unit: ["repo @ 11111111"])
    tier, unit, manifest = mc.TIERS["12gb"], "birefnet_v2_lite", _manifest()
    record = {"fingerprint": mc.unit_fingerprint(manifest, tier, unit)}
    other = tmp_path / "other"
    other.write_text("changed")
    if part == "set":
        manifest = {**manifest, "hash": "another"}
    elif part == "photos":
        manifest = _manifest(NAMES[:9])
    elif part == "libs":
        monkeypatch.setattr(mc, "lib_versions", lambda: {"pillow": "1"})
    elif part == "tier":
        tier = dataclasses.replace(tier, cap_gib=11.3)
    elif part == "checkpoint":
        monkeypatch.setattr(mc, "weight_sources", lambda unit: ["repo @ 22222222"])
    elif part == "config":
        monkeypatch.setattr(mc, "DEFAULT_CONFIG", str(other))
    elif part == "code":
        monkeypatch.setattr(mc, "HARNESS_PATH", str(other))
        mc.code_digest.cache_clear()
    elif part == "precision":
        monkeypatch.setitem(mc.SALIENCY_PRECISION, unit, "float16")
    else:
        monkeypatch.setattr(mc.SaliencyRunner, "batch_size", 8)
    try:
        now = mc.unit_fingerprint(manifest, tier, unit)
    finally:
        mc.code_digest.cache_clear()
    assert mc.changed_parts(record, now, True) == [part]
    assert mc.changed_parts(record, now, False) == ([] if part == "checkpoint" else [part])


def test_a_resumed_unit_with_another_fingerprint_is_scored_again_from_scratch(tmp_path, monkeypatch):
    log_ = logging.getLogger("fake.runner")
    monkeypatch.setattr(mc, "weight_sources", lambda unit: ["repo @ 11111111"])

    def behaviour(name, i):
        log_.warning("OOM on batch of 2, falling back to sequential...")
        return {"ok": True, "values": {"signals": {"s": 1.0}}}
    run, args, _ = _worker_setup(tmp_path, monkeypatch, FakeRunner(behaviour))
    mc.run_worker(args)
    assert mc.load_units(str(run))["cpu|quality|liqe"]["oom_events"] == 4
    monkeypatch.setattr(mc, "weight_sources", lambda unit: ["repo @ 22222222"])
    runner = FakeRunner()
    run, args, made = _worker_setup(tmp_path, monkeypatch, runner)
    args.resume = True
    assert mc.run_worker(args) == 0
    unit = mc.load_units(str(run))["cpu|quality|liqe"]
    assert made == ["liqe"] and runner.seen == WORKER_NAMES and [r["path"] for r in _partial(run)] == WORKER_NAMES
    assert unit["oom_events"] == 0 and unit["fingerprint"] == _fp() and len(unit["load_readings"]) == 2


@pytest.mark.parametrize("same,state", [(True, "scored"), (False, "not-preflighted")])
def test_a_resume_without_the_weights_keeps_results_of_the_same_options_only(tmp_path, monkeypatch, same, state):
    out, args, launched, _ = _run_all_setup(tmp_path, monkeypatch, [mc.Job("cpu", "quality", "liqe", "baseline")])
    monkeypatch.setattr(mc, "weight_files", lambda unit: None)
    out.mkdir()
    (out / "manifest.json").write_text(json.dumps(_manifest(WORKER_NAMES)))
    fingerprint = _fp() if same else {**_fp(), "config": "other"}
    ec.append_partial(str(out / "units.jsonl"), {"model": "cpu|quality|liqe", "state": "scored", "n_done": 4,
                                                 "fingerprint": fingerprint})
    args.resume = True
    mc.run_all(args)
    assert launched == [] and mc.load_units(str(out))["cpu|quality|liqe"]["state"] == state


def test_a_resumed_worker_that_times_out_replaces_an_earlier_failure(tmp_path, monkeypatch):
    run, args, job = _job_setup(tmp_path, monkeypatch)
    args.resume = True
    ec.append_partial(str(run / "units.jsonl"), {"model": "cpu|quality|liqe", "state": "failed:oom", "n_done": 0,
                                                 "error": "CUDA out of memory", "fingerprint": _fp()})

    def fake_run(*a, **k):                                  # the worker scores one more photo, then hangs
        _seed_ok(run, ["w3.jpg"])
        raise subprocess.TimeoutExpired("x", 1)
    monkeypatch.setattr(subprocess, "run", fake_run)
    mc.run_job(args, job, str(run))
    rec = mc.load_units(str(run))["cpu|quality|liqe"]
    assert (rec["state"], rec["timed_out"]) == ("scored", True) and "out of memory" not in rec.get("error", "")


def test_a_resumed_worker_the_parent_kills_leaves_its_timing_unjudged(tmp_path, monkeypatch):
    run, args, job = _job_setup(tmp_path, monkeypatch, with_partial=False)
    args.resume = True
    partial = ec.partial_path(str(run / "results"))

    def score(names):
        for n in names:
            ec.append_partial(partial, {"model": "cpu|quality|liqe", "path": n, "state": "ok", "values": {},
                                        "latency_s": 1.0})
    score(WORKER_NAMES[:2])                                 # the first run: read, and quiet
    ec.append_partial(str(run / "units.jsonl"), {"model": "cpu|quality|liqe", "state": "scored", "n_done": 2,
                                                 "load_readings": [QUIET], "fingerprint": _fp()})

    def fake_run(*a, **k):
        score(WORKER_NAMES[2:])
        raise subprocess.TimeoutExpired("x", 1)
    monkeypatch.setattr(subprocess, "run", fake_run)
    mc.run_job(args, job, str(run))
    assert mc.load_units(str(run))["cpu|quality|liqe"]["load_readings"] == [QUIET]      # kept for a later resume
    tiers = mc.analyze_run(str(run), _manifest(WORKER_NAMES))
    speed = tiers["cpu"]["slots"]["quality"]["baseline"]["units"]["liqe"]["speed"]
    assert speed["untrusted"] == ["no load reading"] and speed["seconds"] is None


def test_a_resume_that_ends_clears_the_mark_of_a_killed_one(tmp_path, monkeypatch):
    run, args, _ = _worker_setup(tmp_path, monkeypatch, FakeRunner())
    args.resume = True
    ec.append_partial(str(run / "units.jsonl"), {"model": "cpu|quality|liqe", "state": "scored", "n_done": 0, "unread": True,
                                                 "load_readings": [QUIET], "fingerprint": _fp()})
    assert mc.run_worker(args) == 0
    unit = mc.load_units(str(run))["cpu|quality|liqe"]
    assert unit["n_done"] == len(WORKER_NAMES) and not unit["unread"]


def test_a_failure_the_worker_recorded_itself_is_left_as_it_is(tmp_path, monkeypatch):
    run, args, job = _job_setup(tmp_path, monkeypatch)

    def fake_run(*a, **k):
        ec.append_partial(str(run / "units.jsonl"), {"model": "cpu|quality|liqe", "state": "failed:RuntimeError"})
        return types.SimpleNamespace(returncode=1)
    monkeypatch.setattr(subprocess, "run", fake_run)
    mc.run_job(args, job, str(run))
    assert [r["state"] for r in ec.load_partial_records(str(run / "units.jsonl"))] == ["failed:RuntimeError"]


def test_a_worker_that_dies_after_changed_options_leaves_no_old_figures(tmp_path, monkeypatch):
    run, args, job = _job_setup(tmp_path, monkeypatch, code=3)
    args.resume = True
    ec.append_partial(str(run / "units.jsonl"), {"model": "cpu|quality|liqe", "state": "scored", "n_done": 3,
                                                 "rss_peak_gib": 7.0, "fingerprint": {**_fp(), "tier": "other"}})
    mc.run_job(args, job, str(run))
    rec = mc.load_units(str(run))["cpu|quality|liqe"]
    assert _partial(run) == [] and rec["state"] == "failed:exit-3" and rec.get("rss_peak_gib") is None
    assert rec["fingerprint"] == _fp()


# --- the paths that produce the MiniCPM and subject-mask figures ---

@pytest.mark.parametrize("unit,slices", [("minicpm_v4_7_1b", 1), ("minicpm_v4_7_1b_s9", None)])
def test_each_minicpm_unit_loads_with_its_own_slice_count(monkeypatch, unit, slices):
    made = []
    monkeypatch.setattr(mc, "pinned_path", lambda unit: "snapshot")
    monkeypatch.setattr(mc, "minicpm_tagger", lambda settings, config, n: made.append((settings["model_path"], n))
                        or types.SimpleNamespace(load=lambda: None))
    mc.VlmRunner(mc.TIERS["cpu"], unit, "cpu").load()
    assert made == [("snapshot", slices)]


def test_minicpm_tags_come_from_the_answer_alone(monkeypatch):
    pytest.importorskip("transformers")
    from models import vlm_tagger
    monkeypatch.setattr(vlm_tagger, "torch", types.SimpleNamespace(no_grad=contextlib.nullcontext))
    seen, decoded = {}, []
    answers = {(7,): "pier, dusk", (8,): "cat"}

    class Processor:
        def apply_chat_template(self, turns, **kwargs):
            return {"input_ids": np.zeros((len(turns), 3))}

        def decode(self, row, skip_special_tokens):
            decoded.append(list(row))
            return answers[tuple(row)]

    class Model:
        device = "cpu"

        def generate(self, **kwargs):
            seen.update(kwargs)
            return [np.array([1, 2, 3, 7]), np.array([1, 2, 3, 8])]
    config = mc.build_tier_config("16gb")
    tagger = mc.minicpm_tagger(mc.vlm_settings(config, "minicpm_v4_7_1b"), config, 1)
    tagger.processor, tagger.model = Processor(), Model()
    assert tagger.tag_batch(["a", "b"], 5) == [["pier", "dusk"], ["cat"]]
    assert decoded == [[7], [8]] and seen["do_sample"] is False and seen["max_new_tokens"] == 100
    assert len(seen["stopping_criteria"]) == 1


@pytest.mark.parametrize("unit,device,resolution,dtype", [
    ("birefnet_dynamic_512", "cpu", 512, "float32"), ("birefnet_v2_lite", "cuda", 1024, "bfloat16")])
def test_a_saliency_candidate_loads_at_its_size_and_precision(monkeypatch, unit, device, resolution, dtype):
    from models import saliency_scorer
    made = {}

    class Scorer:
        def __init__(self, resolution, **kwargs):
            made.update(kwargs)
            self.resolution = resolution
            self.model = _Castable()

        def load(self):
            made["loaded"] = True
    monkeypatch.setattr(saliency_scorer, "SaliencyScorer", Scorer)
    monkeypatch.setattr(mc, "pinned_path", lambda unit: "snapshot")
    monkeypatch.setitem(sys.modules, "torch", types.SimpleNamespace(
        float16="torch.float16", bfloat16="torch.bfloat16", cuda=types.SimpleNamespace(empty_cache=lambda: None)))
    runner = mc.SaliencyRunner(mc.TIERS["cpu" if device == "cpu" else "16gb"], unit, device)
    runner.load()
    assert (made["model_name"], made["loaded"]) == ("snapshot", True)
    assert runner.extra == {"resolution": resolution, "dtype": dtype}


def test_the_forward_batch_learnt_while_running_reaches_the_unit_record(tmp_path, monkeypatch):
    runner = FakeRunner()
    runner.extra = {}

    def behaviour(name, i):
        runner.extra["forward_batch"] = 3
        return {"ok": True, "values": {"signals": {"s": 1.0}}}
    runner.behaviour = behaviour
    run, args, _ = _worker_setup(tmp_path, monkeypatch, runner)
    mc.run_worker(args)
    assert mc.load_units(str(run))["cpu|quality|liqe"]["forward_batch"] == 3


# --- a timing-only unit, in the worker and the parent ---

_MANY = [f"w{i:02d}.jpg" for i in range(12)]


def test_the_worker_gives_a_timing_unit_its_few_photos_only(tmp_path, monkeypatch):
    runner = FakeRunner()
    run, args, _ = _worker_setup(tmp_path, monkeypatch, runner, names=_MANY)
    args.model = "minicpm_v4_7_1b"
    mc.run_worker(args)
    few = mc.job_ids(_manifest(_MANY), "cpu", "minicpm_v4_7_1b")
    assert len(few) == mc.FEW_PHOTOS < len(_MANY) and runner.seen == few


def test_a_finished_timing_unit_survives_a_non_zero_exit(tmp_path, monkeypatch):
    run, args, _ = _job_setup(tmp_path, monkeypatch, code=3, with_partial=False)
    (run / "manifest.json").write_text(json.dumps(_manifest(_MANY)))
    key = "cpu|tagging|minicpm_v4_7_1b"
    few = mc.job_ids(_manifest(_MANY), "cpu", "minicpm_v4_7_1b")
    _seed_ok(run, few, key)
    written = _die_after_the_record(run, monkeypatch, {"model": key, "state": "scored", "n_done": len(few)}, code=3)
    mc.run_job(args, mc.Job("cpu", "tagging", "minicpm_v4_7_1b", "timing"), str(run))
    assert (run / "units.jsonl").read_bytes() == written[0]


# --- what may be compared with what ---

def test_the_load_is_read_again_after_the_unit_has_unloaded(tmp_path, monkeypatch):
    runner = FakeRunner()
    cpu = [1.0]
    monkeypatch.setattr(mc, "read_load", lambda: {"cpu_pct": cpu[0], "gpu_util_pct": None, "vram_gib": 1.0})
    runner.close = lambda: cpu.__setitem__(0, 90.0)
    run, args, _ = _worker_setup(tmp_path, monkeypatch, runner)
    mc.run_worker(args)
    before, after = mc.load_units(str(run))["cpu|quality|liqe"]["load_readings"]
    assert (before["cpu_pct"], before["vram_gib"]) == (1.0, 1.0)
    assert (after["cpu_pct"], after["vram_gib"]) == (90.0, None) and mc.load_reasons(after, 1.0, "cuda") == ["cpu 90%"]


def test_one_sides_quiet_repeat_is_not_compared_with_the_others_main_run(tmp_path):
    cand, _ = _timed(tmp_path, QUIET, QUIET, [(1.0, 2.0, (BUSY, QUIET))])
    assert (cand["speed"]["base_seconds"], cand["speed"]["seconds"]) == (1.0, 3.0)
    assert cand["cost_compare"]["ratio"] == pytest.approx(3.0)


def test_a_busy_repeat_is_left_out_of_the_spread_and_counted(tmp_path):
    cand, md = _timed(tmp_path, BUSY, BUSY, [(1.0, 2.0, QUIET), (1.1, 2.1, QUIET), (1.0, 9.0, BUSY)])
    assert cand["speed"]["runs"] == [2.0, 2.1] and cand["speed"]["runs_left_out"] == 1
    row = next(line for line in md.splitlines() if line.startswith("| Qwen3.5-4B | - | n/a | 3.00"))
    assert "| 2.05 (2.00-2.10) |" in row and row.endswith("yes (1 timing run(s) left out) |")


@pytest.mark.parametrize("unit", ["birefnet_v2_lite"])
def test_a_permissive_row_that_overlaps_the_leader_is_a_tie(unit):
    rows = [_row(unit, "no", 0.951, [0.940, 0.960]), _row("birefnet_lite", "yes", 0.950, [0.939, 0.961])]
    assert mc.pick_winner(rows, "yes")["id"] == "birefnet_lite"


@pytest.mark.parametrize("slot", ["tagging", "saliency", "quality"])
def test_photos_with_an_unrepeatable_decode_do_not_decide(tmp_path, slot):
    raf = {0, 1, 2}
    if slot == "tagging":
        units = {"qwen3_5_2b": _tagger(lambda i: ["a", "b"]),
                 "qwen3_5_4b": _tagger(lambda i: ["z"] if i in raf else ["a", "b"])}
        unit = "qwen3_5_4b"
    elif slot == "saliency":
        units = {"birefnet_dynamic": _masker(tmp_path, "birefnet_dynamic", lambda i: _BASE_BOX),
                 "birefnet_hr": _masker(tmp_path, "birefnet_hr",
                                        lambda i: (60, 90, 60, 90) if i in raf else _BASE_BOX)}
        unit = "birefnet_hr"
    else:
        units, unit = _quality_units("better"), "qrealign_lite"
    run, _ = _slot_run(tmp_path, slot, units)
    manifest = _manifest(SLOT_NAMES, formats={SLOT_NAMES[i]: "raf" for i in raf})
    tiers = mc.analyze_run(str(run), manifest, vocab={"a", "b", "z"})
    cand = _candidate(tiers, slot, unit)
    left = [n for i, n in enumerate(SLOT_NAMES) if i not in raf]
    assert sorted(cand["metrics"]["per_photo"]) == left and cand["n_common"] == len(SLOT_NAMES)
    if slot == "tagging":
        assert cand["metrics"]["n"] == len(left) and cand["metrics"]["jaccard_mean"] == 1.0
    elif slot == "saliency":
        assert cand["metrics"]["iou_mean"] == 1.0
    else:
        assert {t["n"] for t in cand["metrics"]["tasks"].values()} == {len(left)}
    md = mc.render_report_md({"env": {}, "manifest": manifest, "tiers": tiers})
    assert "3 photo(s) whose decode is not repeatable (RAF) are left out" in md


# --- what s/photo includes ---

def test_the_clip_runner_times_the_encoder_pass_on_its_own(monkeypatch):
    clock = iter([10.0, 11.5, 20.0, 20.5])
    monkeypatch.setattr(mc, "time", types.SimpleNamespace(perf_counter=lambda: next(clock)))
    runner = mc.ClipRunner(mc.TIERS["cpu"], "clip_sim", "cpu")
    runner.features = lambda pils: types.SimpleNamespace(
        cpu=lambda: types.SimpleNamespace(numpy=lambda: np.zeros((len(pils), 2))))
    runner.tagger = types.SimpleNamespace(get_tags_from_embedding=lambda *a: ["a"])
    runner.threshold, runner.max_tags = 0.1, 5
    runner.run([1], [1])
    runner.run([1], [1])
    assert runner.encoder_s == 2.0


def test_the_encoder_time_is_recorded_per_photo(tmp_path, monkeypatch):
    runner = FakeRunner()

    def behaviour(name, i):
        runner.encoder_s += 0.25
        return {"ok": True, "values": {"signals": {"s": 1.0}}}
    runner.behaviour = behaviour
    run, args, _ = _worker_setup(tmp_path, monkeypatch, runner)
    mc.run_worker(args)
    assert [r["encoder_s"] for r in _partial(run)] == [0.25] * 4       # 0.5 s per batch of 2


def test_the_report_gives_the_clip_tagger_time_with_and_without_the_encoder(tmp_path):
    run, manifest = _mini_run(tmp_path, "cpu", "tagging", "clip_sim", "qwen3_5_0_8b", 0.5, 5.0, ("a", "b"))
    path = run / "results.partial.jsonl"
    records = ec.load_partial_records(str(path))
    for r in records:
        if r["model"] == "cpu|tagging|clip_sim":
            r["encoder_s"] = 0.4
    path.write_text("".join(json.dumps(r) + "\n" for r in records))
    tiers = mc.analyze_run(str(run), manifest)
    md = mc.render_report_md({"env": {}, "manifest": manifest, "tiers": tiers})
    assert "(0.50; 0.100 without the image encoder)" in md
    assert "in the main run it took 0.500 s/img with it and 0.100 without." in md
    assert "s/photo is preprocessing, inference and post-processing" in md


# --- a limited run says what it is worth ---

@pytest.mark.parametrize("n,head", [(8, "SMOKE RUN"), (39, "SMOKE RUN"), (40, "REDUCED SET"), (160, "REDUCED SET")])
def test_a_limited_run_is_a_smoke_run_only_when_its_tiers_are_tiny(tmp_path, n, head):
    names = [f"p{i:03d}" for i in range(n)]
    run, manifest = _slot_run(tmp_path, "tagging", {"qwen3_5_2b": _tagger(lambda i: ["a"])}, names=names)
    manifest.update(limit=n, n_scored=529, cpu_ids=names[:3])      # the CPU tier did not run: it does not count
    md = mc.render_report_md({"env": {}, "manifest": manifest, "tiers": mc.analyze_run(str(run), manifest)})
    assert f"**{head}: {n} photos only (--limit {n}).**" in md
    assert (f"scored {n} of the 529 photos" in md) == (head == "REDUCED SET")
    if n == 160:
        assert "about 1.8 times as wide" in md


# ===========================================================================
# Second review round
# ===========================================================================

def test_an_unclear_licence_never_wins():
    rows = [_row("unclear", "unclear", 0.5, [0.4, 0.6]), _row("permissive", "yes", 0.1, [0.0, 0.2])]
    assert mc.pick_winner(rows, "yes")["id"] == "permissive"
    assert mc.pick_winner(rows[:1], "yes") is None


@pytest.mark.parametrize("edited", ["utils/pil_preprocessing.py", "config/scoring_config.py", "models/x.py"])
def test_the_code_digest_covers_the_production_packages(tmp_path, monkeypatch, edited):
    target = tmp_path / edited
    target.parent.mkdir()
    target.write_text("old")
    monkeypatch.setattr(mc, "_ROOT", str(tmp_path))
    mc.code_digest.cache_clear()
    before = mc.code_digest()
    target.write_text("new")
    mc.code_digest.cache_clear()
    after = mc.code_digest()
    mc.code_digest.cache_clear()
    assert before != after


def _fingerprinted(tmp_path, base, cand):
    run, manifest = _mini_run(tmp_path, "16gb", "tagging", "qwen3_5_2b", "qwen3_5_4b", 1.0, 3.0, ("a", "b"))

    def fingerprints(units):
        units[0]["fingerprint"], units[1]["fingerprint"] = base, cand
    _edit_units(run, fingerprints)
    tiers = mc.analyze_run(str(run), manifest)
    return _candidate(tiers, "tagging", "qwen3_5_4b"), mc.render_report_md({"env": {}, "manifest": manifest, "tiers": tiers})


@pytest.mark.parametrize("part", mc.SHARED_PARTS)
def test_results_made_with_other_settings_are_not_compared(tmp_path, part):
    cand, md = _fingerprinted(tmp_path, {part: "1"}, {part: "2"})
    assert (cand["verdict"], cand["reasons"]) == ("SKIPPED", ["other-settings"])
    assert cand["speed"]["base_seconds"] is None and "cost_compare" not in cand
    row = next(line for line in md.splitlines() if line.startswith("| Qwen3.5-4B | - | n/a | 3.00"))
    assert row.endswith("| not compared | no: other-settings |")


def test_a_unit_part_of_the_fingerprint_does_not_stop_a_comparison(tmp_path):
    cand, _ = _fingerprinted(tmp_path, {"code": "1", "checkpoint": "a", "batch": 4},
                             {"code": "1", "checkpoint": "b", "batch": 2})
    assert (cand["verdict"], cand["reasons"]) == ("HOLD", ["slow"])     # judged: 3x the baseline's time


def test_the_lines_of_a_not_preflighted_baseline_are_not_compared(tmp_path):
    run, manifest = _mini_run(tmp_path, "16gb", "tagging", "qwen3_5_2b", "qwen3_5_4b", 1.0, 3.0, ("a", "b"))
    _edit_units(run, lambda units: units[0].update(state="not-preflighted"))
    cand = _candidate(mc.analyze_run(str(run), manifest), "tagging", "qwen3_5_4b")
    assert cand["n_common"] == 0 and cand["speed"]["base_seconds"] is None


def _repeated(tmp_path, repeat_fields, main_fields=None, photos=10):
    """Two timing repeats that say 4B takes 9x the 2B's time, against a main run that says 3x."""
    run, manifest = _mini_run(tmp_path, "16gb", "tagging", "qwen3_5_2b", "qwen3_5_4b", 1.0, 3.0, ("a", "b"))
    _edit_units(run, lambda units: [u.update(main_fields or {}) for u in units])
    for r in (1, 2):
        folder = _repeat_folder(run, r, [f"p{i}.jpg" for i in range(10)])
        for unit, latency in (("qwen3_5_2b", 1.0), ("qwen3_5_4b", 9.0)):
            _add_unit(folder, "16gb", "tagging", unit, [f"p{i}.jpg" for i in range(photos)],
                      lambda i, n: {"tags": ["a"]}, latency=latency, **repeat_fields)
    return _candidate(mc.analyze_run(str(run), manifest), "tagging", "qwen3_5_4b")


@pytest.mark.parametrize("repeat,left_out,ratio", [
    ({"fingerprint": {"code": "old", "photos": "s"}}, 2, 3.0),
    ({"fingerprint": {"code": "new", "photos": "subset"}}, 0, 9.0)])
def test_a_timing_repeat_of_other_settings_is_left_out(tmp_path, repeat, left_out, ratio):
    cand = _repeated(tmp_path, repeat, {"fingerprint": {"code": "new", "photos": "s"}})
    assert cand["speed"]["runs_left_out"] == left_out
    assert cand["cost_compare"]["ratio"] == pytest.approx(ratio)


@pytest.mark.parametrize("repeat,photos", [({"timed_out": True}, 10), ({}, 6)], ids=["stopped", "short"])
def test_a_timing_repeat_stopped_part_way_is_skipped(tmp_path, repeat, photos):
    cand = _repeated(tmp_path, repeat, photos=photos)
    assert cand["speed"]["runs"] == [] and cand["cost_compare"]["ratio"] == pytest.approx(3.0)


def test_medians_are_taken_over_the_photos_both_sides_timed(tmp_path):
    run = tmp_path / "run"
    run.mkdir()
    names = [f"w{i:02d}.jpg" for i in range(12)]
    manifest = _manifest(names)
    few = mc.job_ids(manifest, "cpu", "minicpm_v4_7_1b")
    timed = set(few[2:])
    _add_unit(run, "cpu", "tagging", "clip_sim", names, lambda i, n: {"tags": ["a"]},
              latency=lambda i: 2.0 if names[i] in timed else 1.0)
    _add_unit(run, "cpu", "tagging", "minicpm_v4_7_1b", few, lambda i, n: {"tags": ["a"]}, latency=4.0, warmup=2)
    speed = _candidate(mc.analyze_run(str(run), manifest), "tagging", "minicpm_v4_7_1b", "cpu")["speed"]
    assert (speed["seconds"], speed["base_seconds"]) == (4.0, 2.0)


def test_repeats_too_take_their_medians_over_the_shared_photos(tmp_path):
    run, manifest = _mini_run(tmp_path, "16gb", "tagging", "qwen3_5_2b", "qwen3_5_4b", 1.0, 3.0, ("a", "b"))
    names = ["p0", "p1", "p2", "p3"]
    for r in (1, 2):
        folder = _repeat_folder(run, r, names)
        # shared: p2 only. Over it the 4B is faster (6 s to 9 s); over each side's own photos it looks slower
        _add_unit(folder, "16gb", "tagging", "qwen3_5_2b", names, lambda i, n: {},
                  latency=lambda i: (1.0, 1.0, 9.0, None)[i])
        _add_unit(folder, "16gb", "tagging", "qwen3_5_4b", names, lambda i, n: {},
                  latency=lambda i: 20.0 if i == 3 else 6.0, warmup=2)
    cand = _candidate(mc.analyze_run(str(run), manifest), "tagging", "qwen3_5_4b")
    assert cand["speed"]["claim"] == "faster" and cand["speed"]["runs"] == [6.0, 6.0]
    assert cand["cost_compare"]["ratio"] == pytest.approx(6.0 / 9.0)


def test_no_ratio_when_no_photo_was_timed_on_both_sides(tmp_path):
    run = tmp_path / "run"
    run.mkdir()
    names = [f"p{i}.jpg" for i in range(10)]
    _add_unit(run, "16gb", "tagging", "qwen3_5_2b", names[:5], lambda i, n: {"tags": ["a"]})
    _add_unit(run, "16gb", "tagging", "qwen3_5_4b", names[5:], lambda i, n: {"tags": ["a"]}, latency=9.0)
    for r in (1, 2):
        folder = _repeat_folder(run, r, names[:5])
        _add_unit(folder, "16gb", "tagging", "qwen3_5_2b", names[:5], lambda i, n: {})
        _add_unit(folder, "16gb", "tagging", "qwen3_5_4b", names[5:], lambda i, n: {}, latency=9.0)
    cand = _candidate(mc.analyze_run(str(run), _manifest(names)), "tagging", "qwen3_5_4b")
    assert cand["speed"]["runs"] == [] and cand["speed"]["claim"] is None
    assert cand["cost_compare"]["ratio"] is None and cand["speed"]["seconds"] is None
    assert cand["speed"]["untrusted"] == [mc.NO_SHARED_PHOTOS]


@pytest.mark.parametrize("exc,code,state", [(None, 3, "failed:exit-3"),
                                            (subprocess.TimeoutExpired("x", 1), 0, "failed:timeout")])
def test_a_retry_that_dies_before_its_first_line_is_recorded(tmp_path, monkeypatch, exc, code, state):
    run, args, job = _job_setup(tmp_path, monkeypatch, exc=exc, code=code)
    key = "cpu|quality|liqe"
    ec.append_partial(ec.partial_path(str(run / "results")), {"model": key, "path": "w3.jpg", "state": "failed",
                                                             "values": {}})
    ec.append_partial(str(run / "units.jsonl"), {"model": key, "state": "scored", "n_done": 4, "fingerprint": _fp()})
    args.resume = True
    mc.run_job(args, job, str(run))
    assert mc.load_units(str(run))[key]["state"] == state


def test_a_resume_with_nothing_to_score_keeps_the_record_on_a_bad_exit(tmp_path, monkeypatch):
    run, args, job = _job_setup(tmp_path, monkeypatch, code=3)
    key = "cpu|quality|liqe"
    _seed_ok(run, WORKER_NAMES[3:])
    ec.append_partial(str(run / "units.jsonl"), {"model": key, "state": "scored", "n_done": 4, "fingerprint": _fp()})
    args.resume = True
    before = (run / "units.jsonl").read_bytes()
    mc.run_job(args, job, str(run))
    assert (run / "units.jsonl").read_bytes() == before


class _NoSampler:
    """A sampler that reads nothing, for a worker whose torch is a fake."""
    others = None

    def __init__(self, **kwargs):
        pass

    def start(self):
        pass

    def finish(self):
        return {"rss_peak_gib": 1.0, "nvml_peak_gib": 1.0, "others_cpu_pct": self.others}


@pytest.mark.parametrize("tier,cap", [("8gb", 7.5), ("12gb", 11.7), ("16gb", None)])
def test_the_worker_caps_only_a_capped_cuda_tier(tmp_path, monkeypatch, tier, cap):
    order = []
    cuda = types.SimpleNamespace(reset_peak_memory_stats=lambda: None, synchronize=lambda: None,
                                 max_memory_reserved=lambda: 3 * 1024 ** 3)
    monkeypatch.setitem(sys.modules, "torch", types.SimpleNamespace(cuda=cuda))
    monkeypatch.setitem(mc.TIERS, "12gb", dataclasses.replace(mc.TIERS["12gb"], cap_gib=11.7))
    monkeypatch.setattr(mc, "apply_cap", lambda gib, sampler: order.append(gib))
    monkeypatch.setattr(mc, "ResourceSampler", _NoSampler)
    monkeypatch.setattr(mc, "read_load", lambda: dict(QUIET))
    runner = FakeRunner()
    runner.load = lambda: order.append("load")
    run, args, _ = _worker_setup(tmp_path, monkeypatch, runner)
    args.tier = tier
    assert mc.run_worker(args) == 0
    unit = mc.load_units(str(run))[f"{tier}|quality|liqe"]
    assert order == ([] if cap is None else [cap]) + ["load"]
    assert (unit["cap_gib"], unit["max_reserved_gib"]) == (cap, 3.0)


def test_an_offloaded_unit_scores_no_photo(tmp_path, monkeypatch):
    runner = FakeRunner()
    runner.extra = {"offload": True}
    run, args, _ = _worker_setup(tmp_path, monkeypatch, runner)
    assert mc.run_worker(args) == 1
    unit = mc.load_units(str(run))["cpu|quality|liqe"]
    assert runner.seen == [] and _partial(run) == [] and (unit["state"], unit["offload"]) == ("failed:offload", True)


@pytest.mark.parametrize("device_map,offload", [({"a": "cpu"}, True), ({"a": 0}, False)])
def test_the_vlm_loader_reports_offload(monkeypatch, device_map, offload):
    tagger = types.SimpleNamespace(model=types.SimpleNamespace(hf_device_map=device_map))

    def fake_manager_for(self, **overrides):
        self.manager = types.SimpleNamespace(config=mc.build_tier_config("16gb"), load_model_only=lambda n: tagger)
        return self.manager
    monkeypatch.setattr(mc.Runner, "manager_for", fake_manager_for)
    runner = mc.VlmRunner(mc.TIERS["16gb"], "qwen3_5_4b", "cuda")
    runner.load()
    assert runner.extra["offload"] is offload


class _CardFull(Exception):
    pass


@pytest.mark.parametrize("error,state", [(RuntimeError("CUDA out of memory"), "failed:oom"),
                                         (_CardFull("no room"), "failed:oom"),
                                         (ValueError("out of memory"), "failed:ValueError")])
def test_an_out_of_memory_worker_is_told_apart(tmp_path, monkeypatch, error, state):
    fake = types.SimpleNamespace(cuda=types.SimpleNamespace(OutOfMemoryError=_CardFull), OutOfMemoryError=_CardFull)
    monkeypatch.setitem(sys.modules, "torch", fake)
    monkeypatch.setattr(mc, "ResourceSampler", _NoSampler)
    runner = FakeRunner()

    def load():
        raise error
    runner.load = load
    run, args, _ = _worker_setup(tmp_path, monkeypatch, runner)
    assert mc.run_worker(args) == 1
    assert mc.load_units(str(run))["cpu|quality|liqe"]["state"] == state


def test_the_sampler_keeps_the_worst_window_of_the_other_processes(monkeypatch):
    import psutil
    shares = iter([0.0, 40.0, 95.0, 30.0])
    own = iter([0.0, 2.0, 4.0, 6.0])            # CPU seconds: 2 s of 8 cores over 5 s is 5 %
    monkeypatch.setattr(psutil, "cpu_percent", lambda interval=None: next(shares))
    monkeypatch.setattr(psutil, "cpu_count", lambda: 8)
    sampler = mc.ResourceSampler(use_nvml=False)
    monkeypatch.setattr(sampler, "tree_cpu_s", lambda: next(own))
    for now in (100.0, 102.0, 105.0, 110.0, 115.0):      # 102 is inside the first window: nothing is read
        sampler.watch_others(now)
    assert sampler.finish()["others_cpu_pct"] == pytest.approx(90.0)


def test_the_sampler_thread_watches_the_others_and_reads_the_tail(monkeypatch):
    sampler = mc.ResourceSampler(use_nvml=False, interval=0.01)
    calls, seen = [], threading.Event()
    monkeypatch.setattr(sampler, "watch_others",
                        lambda now, last=False: (calls.append((last, threading.current_thread())), seen.set()))
    sampler.start()
    assert seen.wait(5)
    sampler.finish()
    assert calls[0][0] is False and calls[-1][0] is True
    assert {thread for _, thread in calls} == {sampler}     # psutil keeps its CPU state per thread


def test_a_program_busy_in_the_unfinished_window_is_seen(monkeypatch):
    import psutil
    shares = iter([0.0, 95.0])
    monkeypatch.setattr(psutil, "cpu_percent", lambda interval=None: next(shares))
    sampler = mc.ResourceSampler(use_nvml=False)
    monkeypatch.setattr(sampler, "tree_cpu_s", lambda: 0.0)
    sampler.watch_others(100.0)
    sampler.watch_others(100.5, last=True)      # too short to say anything
    assert sampler.others_cpu_pct is None
    sampler.watch_others(104.0, last=True)
    assert sampler.finish()["others_cpu_pct"] == pytest.approx(95.0)


def test_the_last_line_of_a_photo_decides_whether_it_is_retried():
    lines = [{"model": "m", "path": "a.jpg", "state": "ok"}, {"model": "m", "path": "a.jpg", "state": "failed"},
             {"model": "m", "path": "b.jpg", "state": "oom"}, {"model": "m", "path": "b.jpg", "state": "ok"}]
    assert mc.photos_to_score(lines, 4, "m", ["a.jpg", "b.jpg"]) == ["a.jpg"]
    assert mc.photos_to_score(lines, 3, "m", ["a.jpg", "b.jpg"]) == ["a.jpg", "b.jpg"]     # the 4th does not stand


def test_the_sampler_counts_its_own_process_tree(monkeypatch):
    sampler = mc.ResourceSampler(use_nvml=False)
    times = types.SimpleNamespace(user=1.0, system=2.0)
    child = types.SimpleNamespace(cpu_times=lambda: times)
    monkeypatch.setattr(sampler, "_proc", types.SimpleNamespace(cpu_times=lambda: times,
                                                                children=lambda recursive: [child]))
    assert sampler.tree_cpu_s() == 6.0


def test_a_program_busy_during_the_unit_distrusts_its_timing(tmp_path, monkeypatch):
    monkeypatch.setattr(mc, "ResourceSampler", type("Busy", (_NoSampler,), {"others": 90.0}))
    monkeypatch.setattr(mc, "read_load", lambda: dict(QUIET))
    run, args, _ = _worker_setup(tmp_path, monkeypatch, FakeRunner())
    mc.run_worker(args)
    unit = mc.load_units(str(run))["cpu|quality|liqe"]
    assert [w for r in unit["load_readings"] for w in mc.load_reasons(r, None, "cpu")] == ["cpu 90%"]
    assert "others_cpu_pct" not in unit


@pytest.mark.parametrize("box,want,status", [
    (None, None, "PASS"), ([0.1, 0.1, 0.5, 0.5], [0.1, 0.1, 0.5, 0.5], "PASS"),
    ([0.1, 0.1, 0.5, 0.5], None, "FAIL"), (None, [0.1, 0.1, 0.5, 0.5], "FAIL"),
    ([0.1, 0.1, 0.5, 0.5], [0.1, 0.1, 0.5, 0.6], "FAIL")])
def test_golden_parity_of_subject_boxes(box, want, status):
    records = {"p": {"state": "ok", "values": {"bbox": box}}}
    got = mc.golden_parity("saliency", records, {"p": {"subject_bbox": want}}, mc.Tolerances({"bbox_iou_min": 0.98}), {})
    assert got["status"] == status


@pytest.mark.parametrize("floor,status", [(0.5, "PASS"), (0.51, "FAIL")])
def test_golden_parity_of_tags(floor, status):
    records = {"p": {"state": "ok", "values": {"tags": ["a"]}}}
    got = mc.golden_parity("tagging", records, {"p": {"tags": ["a", "b"]}},
                           mc.Tolerances({"tag_jaccard_min": floor}), {})
    assert got["status"] == status


def test_the_minicpm_loader_pads_left_and_loads_in_the_set_dtype(monkeypatch):
    from models import vlm_tagger
    made = []
    processor = types.SimpleNamespace(tokenizer=types.SimpleNamespace(padding_side="right"))
    monkeypatch.setattr(vlm_tagger, "_ensure_imports", lambda: None)
    monkeypatch.setattr(vlm_tagger, "AutoProcessor", types.SimpleNamespace(from_pretrained=lambda path: processor))
    monkeypatch.setattr(vlm_tagger, "keep_channels_last", lambda p: setattr(p, "wrapped", True) or p)
    monkeypatch.setattr(vlm_tagger, "torch", types.SimpleNamespace(bfloat16="torch.bfloat16"))
    model = types.SimpleNamespace(from_pretrained=lambda path, **kw: made.append((path, kw)) or "model")
    monkeypatch.setitem(sys.modules, "transformers", types.SimpleNamespace(AutoModelForImageTextToText=model))
    config = mc.build_tier_config("16gb")
    settings = {**mc.vlm_settings(config, "minicpm_v4_7_1b"), "model_path": "snapshot"}
    tagger = mc.minicpm_tagger(settings, config, 1)
    tagger.load()
    tagger.load()
    assert made == [("snapshot", {"dtype": "torch.bfloat16", "device_map": "auto"})]
    assert tagger.processor is processor and processor.wrapped
    assert processor.tokenizer.padding_side == "left"


@pytest.mark.parametrize("mode", ["--dry-run", "--preflight"])
def test_cap_gib_reaches_the_dry_run_and_the_preflight(tmp_path, monkeypatch, mode):
    monkeypatch.setitem(mc.TIERS, "12gb", mc.TIERS["12gb"])
    seen = []
    monkeypatch.setattr(mc, "print_matrix", lambda: seen.append(mc.TIERS["12gb"].cap_gib))
    monkeypatch.setattr(mc, "run_preflight", lambda args: seen.append(mc.TIERS["12gb"].cap_gib) or [])
    monkeypatch.setattr(mc, "missing_weights", lambda jobs: [])
    extra = [] if mode == "--dry-run" else ["--out", str(tmp_path), "--set-dir", "s"]
    mc.main([mode, "--cap-gib", "9.5", *extra])
    assert seen == [9.5]


def _fake_nvml(used):
    reading = iter(used)
    return (types.SimpleNamespace(
        nvmlDeviceGetMemoryInfo=lambda dev: types.SimpleNamespace(used=next(reading) * 1024 ** 3),
        nvmlDeviceGetUtilizationRates=lambda dev: types.SimpleNamespace(gpu=7)), "device")


def test_the_nvml_peak_is_counted_above_the_baseline(monkeypatch):
    monkeypatch.setattr(mc, "_nvml_handle", lambda: _fake_nvml([1, 5, 2]))
    sampler = mc.ResourceSampler(use_nvml=True)
    sampler.sample()
    assert sampler.finish()["nvml_peak_gib"] == 4.0


def test_read_load_reads_the_processor_and_the_card(monkeypatch):
    import psutil
    monkeypatch.setattr(psutil, "cpu_percent", lambda interval=None: 3.0)
    monkeypatch.setattr(mc, "_nvml_handle", lambda: _fake_nvml([2]))
    assert _REAL_READ_LOAD() == {"cpu_pct": 3.0, "gpu_util_pct": 7, "vram_gib": 2.0}


def test_the_analysis_decodes_each_mask_once(tmp_path, monkeypatch):
    run, manifest = _write_run(tmp_path)
    decoded, load = [], mc.load_mask
    monkeypatch.setattr(mc, "load_mask", lambda run_dir, rel: decoded.append(rel) or load(run_dir, rel))
    mc.analyze_run(str(run), manifest)
    assert len(decoded) == len(set(decoded)) == 2 * len(NAMES)
