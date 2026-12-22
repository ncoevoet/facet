"""CPU-only tests for scripts/model_candidates_ab.py (model-candidate A/B harness).

Pure-function surface plus the analysis and report writers over a synthetic run
directory. No model is loaded, nothing is downloaded and the GPU is never touched.
"""

import hashlib
import importlib.util
import json
import logging
import os
import re
import subprocess
import sys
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
    assert mc.tier_capacity(mc.TIERS["8gb"]) == pytest.approx(6.2)
    assert mc.tier_capacity(mc.TIERS["12gb"]) == pytest.approx(10.4)
    assert mc.tier_capacity(mc.TIERS["16gb"]) == pytest.approx(14.7)
    assert mc.tier_capacity(mc.TIERS["cpu"]) == 8.0


def test_matrix_golden_table():
    golden = {
        "cpu": {("quality", "qrealign_mini"): "run", ("quality", "qrealign_lite"): "skip:over-capacity",
                ("tagging", "qwen3_5_0_8b"): "run", ("saliency", "birefnet_hr"): "skip:over-capacity"},
        "8gb": {("quality", "qrealign_lite"): "skip:over-capacity", ("tagging", "qwen3_5_0_8b"): "run",
                ("tagging", "qwen3_5_2b"): "skip:over-capacity", ("saliency", "birefnet_hr"): "skip:over-capacity"},
        "12gb": {("quality", "qrealign_lite"): "run", ("quality", "deqa"): "skip:over-capacity",
                 ("tagging", "qwen3_5_4b"): "run", ("tagging", "qwen3_5_0_8b"): "run",
                 ("saliency", "birefnet_hr"): "run"},
        "16gb": {("quality", "qrealign_lite"): "run", ("quality", "deqa"): "skip:over-capacity",
                 ("tagging", "qwen3_5_4b"): "run", ("tagging", "qwen3_5_0_8b"): "run",
                 ("saliency", "birefnet_hr"): "run"},
    }
    for tier, expected in golden.items():
        assert {k: r.outcome for k, r in _rows(tier).items()} == expected, tier


def test_matrix_roles_and_mini_placement():
    assert _rows("8gb")[("tagging", "qwen3_5_2b")].role == "reference"
    assert _rows("12gb")[("quality", "deqa")].role == "reference"
    assert not [r for r in _rows("8gb").values() if r.slot == "quality" and r.outcome == "run"]
    assert ("quality", "qrealign_mini") in _rows("cpu")
    for tier in ("8gb", "12gb", "16gb"):
        assert ("quality", "qrealign_mini") not in _rows(tier)               # a baseline there, not a candidate
        assert "qrealign_mini" in mc.BASELINES[tier]["quality"]
    assert "qrealign_mini" not in mc.BASELINES["cpu"]["quality"]


def test_matrix_single_rule_follows_the_margin(monkeypatch):
    monkeypatch.setattr(mc, "ATTEMPT_MARGIN_GB", 0.0)
    assert _rows("12gb")[("saliency", "birefnet_hr")].outcome == "skip:over-capacity"   # 10.5 > 10.4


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


def test_mask_iou_identical_disjoint_empty():
    a = _mask(100, 100, (10, 50, 10, 50))
    assert mc.mask_iou(a, a) == 1.0
    assert mc.mask_iou(a, _mask(100, 100, (60, 90, 60, 90))) == 0.0
    z = np.zeros((40, 40), dtype=np.uint8)
    assert mc.mask_iou(z, z) == 1.0


def test_mask_iou_resizes_to_common_grid():
    small = _mask(100, 100, (0, 50, 0, 100))
    big = _mask(400, 400, (0, 200, 0, 400))
    assert mc.mask_iou(small, big) == pytest.approx(1.0)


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


def test_tier_floor_median_and_none():
    a = [1, 2, 3, 4, 5, 6]
    assert mc.tier_floor({"x": a}) is None
    assert mc.tier_floor({"x": a, "y": a, "z": a[::-1]}) == pytest.approx(-1.0)   # pairs: +1, -1, -1
    assert mc.tier_floor({"x": a, "y": a}) == pytest.approx(1.0)


def test_verdict_does_not_read_tier_floor():
    facts = {"state": "scored", "fits": True, "cost_ratio": 1.0, "task_ci_hi": {"aesthetic": 0.1}}
    assert mc.verdict("quality", facts) == mc.verdict("quality", {**facts, "tier_floor": -5.0})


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

def test_count_failed_rules():
    # an empty tag list is a valid output with zero tags, for CLIP and for a VLM alike; None is a failure
    assert mc.count_failed("vlm_tags", [["a"], [], ["b"], None]) == 1
    assert mc.count_failed("clip_tags", [[], ["a"], []]) == 0
    assert mc.count_failed("masks", [np.zeros(2), None, None]) == 2
    nothing = {"subject_sharpness": None, "subject_bbox": None}
    some = {"subject_sharpness": 1.0, "subject_bbox": None}
    assert mc.count_failed("saliency", [nothing, some]) == 1
    assert mc.count_failed("scores", [1.0, None, 3.0]) == 1
    with pytest.raises(ValueError):
        mc.count_failed("nope", [])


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


# --- tier config / planner ---

_ROUTE_BASE = ["clip", "topiq", "topiq_iaa", "topiq_nr_face", "liqe", "qrealign", "saliency",
               "qwen3_5_tagger", "samp_net", "insightface"]
GOLDEN_ROUTES = {
    ("cpu", "base"): ["clip", "topiq_iaa", "topiq_nr_face", "liqe", "saliency", "samp_net", "insightface"],
    ("8gb", "base"): ["clip", "topiq_iaa", "topiq_nr_face", "liqe", "qrealign", "saliency", "samp_net",
                      "insightface"],
    ("12gb", "base"): _ROUTE_BASE,
    ("16gb", "base"): _ROUTE_BASE,
    ("12gb", "4b"): [m if m != "qwen3_5_tagger" else "qwen3_5_4b_tagger" for m in _ROUTE_BASE],
    ("16gb", "4b"): [m if m != "qwen3_5_tagger" else "qwen3_5_4b_tagger" for m in _ROUTE_BASE],
    ("12gb", "lite"): _ROUTE_BASE,
    ("16gb", "lite"): _ROUTE_BASE,
}


@pytest.mark.parametrize("tier,variant", sorted(GOLDEN_ROUTES))
def test_planner_route_lists_golden(tier, variant):
    _, models = mc.planner_model_list(mc.TIERS[tier].profile, variant)
    assert models == GOLDEN_ROUTES[(tier, variant)]


def test_lite_variant_changes_planner_vram_and_passes():
    plan = mc.planner_passes("16gb", 16.0, "lite")
    assert "qrealign" in plan["models"]
    assert plan["passes"][0] == ["qrealign", "saliency"]        # 10 GB Lite packs first
    assert mc.planner_passes("16gb", 16.0, "base")["passes"][0][0] == "qwen3_5_tagger"


@pytest.mark.parametrize("tier,expected", [
    ("cpu", ("legacy", "ViT-L-14", False)),
    ("8gb", ("8gb", "ViT-L-14", True)),
    ("12gb", ("12gb", "google/siglip2-so400m-patch16-naflex", True)),
    ("16gb", ("16gb", "google/siglip2-so400m-patch16-naflex", True)),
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


def test_licensing_mode_env_cannot_change_the_plan(monkeypatch):
    clean = mc.planner_model_list("16gb")[1]
    monkeypatch.setenv("FACET_LICENSING_MODE", "commercial")
    assert mc.planner_model_list("16gb")[1] == clean            # the harness pins the default policy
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
    assert mc.verdict("quality", _ok(extra_pass=True)) == {"verdict": "HOLD", "reasons": ["extra-pass"]}


def test_verdict_recovered_oom_caps_at_hold():
    assert mc.verdict("quality", _ok(oom_events=2)) == {"verdict": "HOLD", "reasons": ["needs-oom-fallback"]}


def test_verdict_partial_cannot_advance():
    r = mc.verdict("quality", _ok(state="partial:30/49", timed_out=True))
    assert r["verdict"] == "REJECT" and "timeout" in r["reasons"][0]


def test_verdict_reference_and_skipped_never_advance():
    assert mc.verdict("quality", {"state": "skipped:over-capacity", "reference": True})["verdict"] == "REFERENCE"
    assert mc.verdict("quality", {"state": "skipped:over-capacity"})["verdict"] == "SKIPPED"


def test_fits_budget():
    t = mc.TIERS["12gb"]
    assert mc.fits_budget(t, 10.39, 12.29, None)                        # at pass capacity, inside cap + allowance
    assert not mc.fits_budget(t, 10.41, 5.0, None)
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
    clear = [_row("nc", "no", 0.2, [0.1, 0.3]), _row("ok", "yes", 0.01, [-0.1, 0.1])]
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
    assert [j.unit for j in jobs if j.tier == "8gb" and j.role == "candidate"] == ["qwen3_5_0_8b"]
    assert not any(j.unit in ("deqa", "birefnet_hr") and j.tier in ("cpu", "8gb") for j in jobs)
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


def _write_run(tmp_path, bad_candidate=False):
    from PIL import Image
    run = tmp_path / "run"
    run.mkdir()
    manifest = _manifest()
    rng = np.random.default_rng(1)
    truth = rng.normal(size=len(NAMES))
    partial = ec.partial_path(str(run / "results"))
    units = []

    def add_unit(tier, slot, unit, per_photo, state="scored", **extra):
        key = mc.composite_key(tier, slot, unit)
        for i, name in enumerate(NAMES):
            ec.append_partial(partial, {"model": key, "tier": tier, "slot": slot, "unit": unit, "path": name,
                                        "state": "ok", "latency_s": 1.0 + (0.5 if i == 0 else 0.0),
                                        "warmup": i < 2, "values": per_photo(i, name)})
        units.append({"model": key, "tier": tier, "slot": slot, "unit": unit, "state": state, "load_s": 2.0,
                      "max_reserved_gib": 5.0, "nvml_peak_gib": 6.0, "rss_peak_gib": 3.0, "oom_events": 0,
                      "offload": False, "timed_out": False, **extra})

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
    add_unit("16gb", "tagging", "qwen3_5_2b", lambda i, n: {"tags": ["a", "b", "c"], "caption": "<script>alert(1)</script>"})
    add_unit("16gb", "tagging", "qwen3_5_4b", lambda i, n: {"tags": ["a", "b", "d"], "caption": "fine"},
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
    with open(run / "units.jsonl", "w") as f:
        for u in units:
            f.write(json.dumps(u) + "\n")
    return run, manifest


def test_analyze_run_states_metrics_and_verdicts(tmp_path):
    run, manifest = _write_run(tmp_path)
    tiers = mc.analyze_run(str(run), manifest, vocab={"a", "b", "c", "d"})
    t16 = tiers["16gb"]["slots"]
    lite = next(c for c in t16["quality"]["candidates"] if c["id"] == "qrealign_lite")
    assert lite["state"] == "scored" and lite["verdict"] in ("ADVANCE", "HOLD")
    assert set(lite["metrics"]["tasks"]) == {"aesthetic", "quality"}
    assert lite["metrics"]["tasks"]["aesthetic"]["anchors"] == ["aesthetic", "aesthetic_iaa"]
    assert lite["cost"]["median_s"] == 1.0 and lite["cost"]["n_warmup"] == 2     # warm-up excluded
    deqa = next(c for c in t16["quality"]["candidates"] if c["id"] == "deqa")
    assert deqa["state"] == "skipped:over-capacity" and deqa["verdict"] == "REFERENCE"
    four_b = next(c for c in t16["tagging"]["candidates"] if c["id"] == "qwen3_5_4b")
    assert four_b["metrics"]["jaccard_mean"] == pytest.approx(0.5) and four_b["verdict"] == "ADVANCE"
    hr = next(c for c in t16["saliency"]["candidates"] if c["id"] == "birefnet_hr")
    assert hr["metrics"]["iou_mean"] == 1.0 and hr["diff"] == 1.0 and hr["verdict"] == "ADVANCE"
    assert t16["quality"]["tier_floor"] is not None
    # a unit that never ran is reported, not dropped
    assert tiers["12gb"]["slots"]["quality"]["candidates"][0]["state"] == "not-run"


def test_offload_rejects_the_candidate(tmp_path):
    run, manifest = _write_run(tmp_path, bad_candidate=True)
    four_b = next(c for c in mc.analyze_run(str(run), manifest)["16gb"]["slots"]["tagging"]["candidates"]
                  if c["id"] == "qwen3_5_4b")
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
               "planner_passes": {},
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
    assert "chip-no" in page                                    # TOPIQ baseline is non-commercial
    md = mc.render_report_md(results)
    assert md == mc.render_report_md(results)
    assert "ADVANCE" in md and "Proposed:" in md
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


# --- failure decision: one function ---

def test_output_failed_is_the_single_decision():
    assert not mc.output_failed("vlm_tags", [])
    assert mc.output_failed("vlm_tags", None)
    assert mc.output_failed("scores", None) and not mc.output_failed("scores", 0.0)
    assert mc.output_failed("saliency", {"a": None}) and not mc.output_failed("saliency", {"a": 0.0, "b": None})
    assert mc.output_failed("masks", None)
    with pytest.raises(ValueError):
        mc.output_failed("nope", 1)


# --- cost rule ---

def test_cost_rule_same_and_cross_family():
    assert mc.cost_rule("qrealign_lite", "qrealign_mini") == "applied"
    assert mc.cost_rule("qwen3_5_4b", "qwen3_5_2b") == "applied"
    assert mc.cost_rule("birefnet_hr", "birefnet_dynamic") == "applied"
    assert mc.cost_rule("qrealign_mini", "clip_mlp") == mc.CROSS_FAMILY
    assert mc.cost_rule("qwen3_5_0_8b", "clip_sim") == mc.CROSS_FAMILY
    assert set(mc.UNITS) <= set(mc.FAMILY)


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
    partial = ec.partial_path(str(run / "results"))
    units = []
    for unit, lat, tags in ((base, base_lat, base_tags), (cand, cand_lat, cand_tags)):
        key = mc.composite_key(tier, slot, unit)
        for i, n in enumerate(names):
            ec.append_partial(partial, {"model": key, "path": n, "state": "ok", "latency_s": lat, "warmup": i < 2,
                                        "values": {"tags": list(tags(i) if callable(tags) else tags), "caption": None}})
        units.append({"model": key, "tier": tier, "slot": slot, "unit": unit, "state": "scored",
                      "max_reserved_gib": 1.0, "nvml_peak_gib": 1.0, "rss_peak_gib": 2.0, "oom_events": 0})
    with open(run / "units.jsonl", "w") as f:
        f.write("".join(json.dumps(u) + "\n" for u in units))
    return run, manifest


def test_cross_family_pair_records_both_costs_and_skips_the_multiplier(tmp_path):
    run, manifest = _mini_run(tmp_path, "cpu", "tagging", "clip_sim", "qwen3_5_0_8b", 0.01, 5.0, ("a", "b"))
    tiers = mc.analyze_run(str(run), manifest)
    cand = next(c for c in tiers["cpu"]["slots"]["tagging"]["candidates"] if c["id"] == "qwen3_5_0_8b")
    cc = cand["cost_compare"]
    assert cc["rule"] == mc.CROSS_FAMILY and cc["candidate_s_per_image"] == 5.0 and cc["baseline_s_per_image"] == 0.01
    assert "slow" not in cand["reasons"] and cand["verdict"] == "ADVANCE"
    results = {"env": {}, "manifest": manifest, "tiers": tiers, "planner_passes": {},
               "second_look": {}}
    assert "cost_rule=not-applied:cross-family" in mc.render_report_md(results)
    assert "not-applied:cross-family" in mc.render_review_html(results, "cpu")


def test_same_family_pair_keeps_the_multiplier(tmp_path):
    run, manifest = _mini_run(tmp_path, "16gb", "tagging", "qwen3_5_2b", "qwen3_5_4b", 1.0, 3.0, ("a", "b"))
    tiers = mc.analyze_run(str(run), manifest)
    cand = next(c for c in tiers["16gb"]["slots"]["tagging"]["candidates"] if c["id"] == "qwen3_5_4b")
    assert cand["cost_compare"]["rule"] == "applied" and cand["cost_compare"]["ratio"] == pytest.approx(3.0)
    assert cand["verdict"] == "HOLD" and "slow" in cand["reasons"]


# --- empty VLM tag lists ---

def test_empty_vlm_lists_are_scored_photos_that_can_hold_low_overlap(tmp_path):
    tags = lambda i: [] if i < 3 else ["a", "b"]    # noqa: E731
    run, manifest = _mini_run(tmp_path, "cpu", "tagging", "clip_sim", "qwen3_5_0_8b", 0.01, 5.0, tags)
    cand = next(c for c in mc.analyze_run(str(run), manifest)["cpu"]["slots"]["tagging"]["candidates"]
                if c["id"] == "qwen3_5_0_8b")
    assert cand["metrics"]["empty_tag_photos"] == 3 and cand["metrics"]["n"] == 10     # kept, not dropped
    assert cand["n_failed"] == 0
    assert cand["verdict"] == "HOLD" and "low-overlap" in cand["reasons"]


# --- merge of a resumed unit's record ---

def test_merge_unit_records_max_peaks_and_summed_ooms():
    prev = {"state": "scored", "nvml_peak_gib": 9.0, "rss_peak_gib": 3.0, "max_reserved_gib": 8.0,
            "oom_events": 2, "n_done": 30, "offload": False, "error": "old", "timed_out": True}
    new = {"state": "scored", "nvml_peak_gib": 4.0, "rss_peak_gib": 5.0, "max_reserved_gib": None,
           "oom_events": 1, "n_done": 19, "offload": False, "timed_out": False}
    out = mc.merge_unit_records(prev, new)
    assert (out["nvml_peak_gib"], out["rss_peak_gib"], out["max_reserved_gib"]) == (9.0, 5.0, 8.0)
    assert out["oom_events"] == 3 and out["n_done"] == 49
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

    def close(self):
        self.closed += 1


WORKER_NAMES = [f"w{i}.jpg" for i in range(4)]


def _worker_setup(tmp_path, monkeypatch, runner, unreadable=()):
    run = tmp_path / "wrun"
    run.mkdir(exist_ok=True)
    (run / "manifest.json").write_text(json.dumps(_manifest(WORKER_NAMES)))
    made = []
    monkeypatch.setattr(mc, "make_runner", lambda tier, unit, device: made.append(unit) or runner)
    def load_batch(files):
        names = [None if os.path.basename(f) in unreadable else os.path.basename(f) for f in files]
        return names, names
    monkeypatch.setattr(mc, "load_batch", load_batch)
    args = types.SimpleNamespace(tier="cpu", model="liqe", out=str(run), resume=False,
                                 no_retry_failed=False, max_minutes_per_candidate=5)
    return run, args, made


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
    for n in WORKER_NAMES[:2]:
        ec.append_partial(ec.partial_path(str(run / "results")), {"model": key, "path": n, "state": "ok", "values": {}})
    (run / "units.jsonl").write_text(json.dumps(
        {"model": key, "state": "scored", "timed_out": True, "rss_peak_gib": 99.0, "nvml_peak_gib": 7.0,
         "max_reserved_gib": 6.0, "oom_events": 1, "n_done": 2}) + "\n")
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
    run_a, args_a, _ = _worker_setup(tmp_path / "a" if (tmp_path / "a").mkdir() is None else tmp_path, monkeypatch,
                                     FakeRunner())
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
    monkeypatch.setattr(mc, "build_jobs", lambda only=None: jobs)
    monkeypatch.setattr(mc, "run_job", lambda args, job, run_dir: launched.append((job, run_dir)))
    monkeypatch.setattr(mc, "write_report", lambda *a, **k: reported.append(a))
    monkeypatch.setattr(mc, "describe_env", lambda args=None: {"licensing_policy": "default"})
    args = types.SimpleNamespace(out=str(out), set_dir="s", limit=None, resume=False, only=None,
                                 timing_repeats=0)
    return out, args, launched, reported


def test_run_all_fresh_run_truncates_and_resume_keeps(tmp_path, monkeypatch):
    out, args, _, _ = _run_all_setup(tmp_path, monkeypatch, [])
    out.mkdir()
    partial = ec.partial_path(str(out / "results"))
    ec.append_partial(partial, _rec("cpu", "quality", "liqe", "a.jpg"))
    (out / "units.jsonl").write_text("")
    args.resume = True
    mc.run_all(args)
    assert len(ec.load_partial_records(partial)) == 1 and (out / "units.jsonl").exists()
    args.resume = False
    mc.run_all(args)
    assert not os.path.exists(partial) and not (out / "units.jsonl").exists()


def test_resume_refuses_units_scored_with_other_versions(tmp_path, monkeypatch):
    out, args, _, _ = _run_all_setup(tmp_path, monkeypatch, [])
    out.mkdir()
    (out / "units.jsonl").write_text(json.dumps(
        {"model": "cpu|quality|liqe", "state": "scored", "libs": {"torch": "0.1", "transformers": "0.2"}}) + "\n")
    args.resume = True
    with pytest.raises(SystemExit, match="torch/transformers"):
        mc.run_all(args)


def test_run_all_marks_undownloaded_units_and_still_reports(tmp_path, monkeypatch):
    jobs = [mc.Job("cpu", "quality", "liqe", "baseline"), mc.Job("12gb", "saliency", "birefnet_hr", "candidate"),
            mc.Job("8gb", "tagging", "qwen3_5_0_8b", "candidate")]
    out, args, launched, reported = _run_all_setup(tmp_path, monkeypatch, jobs)
    monkeypatch.setenv("HF_HUB_CACHE", str(tmp_path / "empty"))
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
    run, blocked = mc.preflight_blocked([mc.Job("12gb", "saliency", "birefnet_hr", "candidate"),
                                         mc.Job("8gb", "tagging", "qwen3_5_0_8b", "candidate")])
    assert [j.unit for j in run] == ["birefnet_hr"] and [j.unit for j in blocked] == ["qwen3_5_0_8b"]


def test_timing_repeats_run_each_unit_on_a_subset_per_repeat(tmp_path, monkeypatch):
    jobs = [mc.Job("cpu", "quality", "liqe", "baseline"), mc.Job("16gb", "quality", "topiq", "baseline")]
    out, args, launched, _ = _run_all_setup(tmp_path, monkeypatch, jobs)
    args.timing_repeats = 2
    mc.run_all(args)
    dirs = [os.path.relpath(d, out).replace("\\", "/") for _, d in launched]
    assert dirs == [".", ".", "timing/r1-cuda", "timing/r1-cpu", "timing/r2-cuda", "timing/r2-cpu"]


# --- run_job: parent timeout / crash ---

def _job_setup(tmp_path, monkeypatch, exc=None, code=1, with_partial=True):
    run = tmp_path / "jrun"
    run.mkdir()
    (run / "manifest.json").write_text(json.dumps(_manifest(WORKER_NAMES)))
    key = "cpu|quality|liqe"
    if with_partial:
        for n in WORKER_NAMES[:3]:
            ec.append_partial(ec.partial_path(str(run / "results")), {"model": key, "path": n, "state": "ok", "values": {}})

    def fake_run(*a, **k):
        if exc:
            raise exc
        return types.SimpleNamespace(returncode=code)
    monkeypatch.setattr(subprocess, "run", fake_run)
    args = types.SimpleNamespace(max_minutes_per_candidate=1, cap_gib=11.7, resume=False,
                                 no_retry_failed=False)
    return run, args, mc.Job("cpu", "quality", "liqe", "baseline")


def test_parent_timeout_with_partial_records_is_partial_not_failed(tmp_path, monkeypatch):
    run, args, job = _job_setup(tmp_path, monkeypatch, exc=subprocess.TimeoutExpired("x", 1))
    mc.run_job(args, job, str(run))
    rec = mc.load_units(str(run))["cpu|quality|liqe"]
    records = mc.last_records(ec.load_partial_records(ec.partial_path(str(run / "results"))), WORKER_NAMES)
    assert mc.unit_state(rec, records["cpu|quality|liqe"], 4) == "partial:3/4"


def test_parent_timeout_without_records_and_crashes_are_failed(tmp_path, monkeypatch):
    run, args, job = _job_setup(tmp_path, monkeypatch, exc=subprocess.TimeoutExpired("x", 1), with_partial=False)
    mc.run_job(args, job, str(run))
    assert mc.load_units(str(run))["cpu|quality|liqe"]["state"] == "failed:exit--9"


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


def test_uncapped_mem_check_records_both_readings():
    g = 1024 ** 3
    torch_ = types.SimpleNamespace(cuda=types.SimpleNamespace(mem_get_info=lambda: (14 * g, 16 * g)))
    sampler = types.SimpleNamespace(read_used=lambda: 2 * g, baseline_bytes=1 * g)
    got = mc.uncapped_mem_check(sampler, torch_)
    assert got["standin_free_bytes"] == 15 * g and got["real_free_bytes"] == 14 * g and got["total_bytes"] == 16 * g
    assert got["within_tolerance"]                                     # 1 GiB apart: inside max(5%, 1 GiB)
    far = types.SimpleNamespace(cuda=types.SimpleNamespace(mem_get_info=lambda: (10 * g, 16 * g)))
    assert not mc.uncapped_mem_check(sampler, far)["within_tolerance"]


# --- env.json ---

def test_hf_snapshot_commits_reads_the_cache_refs(tmp_path, monkeypatch):
    monkeypatch.setenv("HF_HUB_CACHE", str(tmp_path / "hub"))
    ref = tmp_path / "hub" / "models--Qwen--Qwen3.5-2B" / "refs"
    ref.mkdir(parents=True)
    (ref / "main").write_text("abc123\n")
    (tmp_path / "hub" / "models--none--x").mkdir()
    assert mc.hf_snapshot_commits() == {"Qwen/Qwen3.5-2B": "abc123"}
    monkeypatch.setenv("HF_HUB_CACHE", str(tmp_path / "missing"))
    assert mc.hf_snapshot_commits() == {}


def test_describe_env_has_the_hardware_and_version_fields():
    env = mc.describe_env()
    assert "transformers" in env["libs"] and "torch" in env["libs"]
    assert env["pinned_revisions"]["ZhengPeng7/BiRefNet_HR"] == "076862d2"
    for key in ("python", "gpu_name", "gpu_total_vram_gib", "system_ram_gib",
                "hf_commits", "config_sha256", "licensing_policy"):
        assert key in env


# --- production path wiring ---

def test_lite_and_4b_load_through_manager_for(monkeypatch):
    calls = []

    class Mgr:
        config = mc.build_tier_config("16gb")

        def load_model_only(self, name):
            calls.append(("load", name))
            return object()

    def fake_manager_for(self, profile=None, **overrides):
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


def test_runners_decide_failure_through_output_failed():
    pyiqa = mc.PyiqaRunner(mc.TIERS["cpu"], "liqe", "cpu")
    pyiqa.scorer = types.SimpleNamespace(score_batch=lambda imgs: [3.0, None])
    got = pyiqa.run([1, 2], [1, 2])
    assert [r["ok"] for r in got] == [True, False] and got[1]["values"] == {}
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
    assert len(runner.last_masks) == 3 and all(m is not None for m in runner.last_masks)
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
        ChunkedMultiPassProcessor._pass_clip(stub, model_dict, {p: {"pil": im} for p, im in zip(paths, imgs)}, results)
        want = np.stack([np.frombuffer(results[p]["clip_embedding"], dtype=np.float32) for p in paths])
        runner = mc.ClipRunner(mc.TIERS["cpu"], "clip_mlp", "cpu")
        runner.clip = model_dict
        got = runner.features(imgs).cpu().numpy()
        np.testing.assert_allclose(got, want, rtol=1e-6, atol=1e-6)


# --- report: one column per model; images ---

def test_review_page_has_one_column_per_model(tmp_path):
    run, manifest = _write_run(tmp_path)
    tiers = mc.analyze_run(str(run), manifest)
    results = {"env": {}, "manifest": manifest, "tiers": tiers, "planner_passes": {},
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
    hr = next(c for c in results["tiers"]["16gb"]["slots"]["saliency"]["candidates"] if c["id"] == "birefnet_hr")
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
    monkeypatch.setattr(mc, "load_mask", lambda run, rel: np.zeros((8, 8), dtype=np.uint8))
    monkeypatch.setattr(mc, "mask_iou", lambda a, b: next(ious))
    recs = {f"p{i}": {"state": "ok", "values": {"mask": "m", "scores": {}}} for i in range(10)}
    got = mc.saliency_metrics(str(tmp_path), recs, recs)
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
    got = vlm.run(["x", "bad", "y"], [None] * 3)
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
    cases = {n: ["night" if i < 3 else "day"] for i, n in enumerate(names)}
    run, _ = _mini_run(tmp_path, "16gb", "tagging", "qwen3_5_2b", "qwen3_5_4b", 1.0, 1.5,
                       lambda i: ["z"] if i < 3 else ["a", "b"])
    partial = ec.partial_path(str(run / "results"))
    os.remove(partial)
    for unit, lat in (("qwen3_5_2b", 1.0), ("qwen3_5_4b", 1.5)):
        for i, n in enumerate(names):
            tags = ["z"] if unit == "qwen3_5_4b" and i < 3 else ["a", "b"]
            ec.append_partial(partial, {"model": mc.composite_key("16gb", "tagging", unit), "path": n,
                                        "state": "ok", "latency_s": lat, "values": {"tags": tags, "caption": None}})
    manifest = _manifest(names, cases)
    tiers = mc.analyze_run(str(run), manifest)
    cand = next(c for c in tiers["16gb"]["slots"]["tagging"]["candidates"] if c["id"] == "qwen3_5_4b")
    flags = {c["case"]: c["flags"] for c in cand["cases"]}
    assert cand["verdict"] == "ADVANCE" and flags == {"night": ["low-overlap"], "day": []}
    results = {"env": {}, "manifest": manifest, "tiers": tiers, "planner_passes": {}}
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
    units = [json.loads(line) for line in (run / "units.jsonl").read_text().splitlines()]
    units[0]["libs"] = {"torch": "2.11", "transformers": "5.25.0"}
    units[1]["libs"] = {"torch": "2.11", "transformers": "5.20.2"}
    (run / "units.jsonl").write_text("".join(json.dumps(u) + "\n" for u in units))
    cand = next(c for c in mc.analyze_run(str(run), manifest)["16gb"]["slots"]["tagging"]["candidates"]
                if c["id"] == "qwen3_5_4b")
    assert cand["verdict"] == "SKIPPED" and cand["reasons"] == ["version-mismatch"] and not cand["metrics"]


def test_worker_records_versions_load_and_batch_size(tmp_path, monkeypatch):
    run, args, _ = _worker_setup(tmp_path, monkeypatch, FakeRunner())
    mc.run_worker(args)
    unit = mc.load_units(str(run))["cpu|quality|liqe"]
    assert set(unit["libs"]) >= {"torch", "transformers"} and unit["batch_size"] == 2
    assert unit["load_before"] == [{"cpu_pct": 1.0, "gpu_util_pct": None, "vram_gib": None}]
    assert unit["rss_start_gib"] > 0


# --- speed and load ---

def test_timing_claim_needs_ranges_that_do_not_overlap():
    assert mc.timing_claim([1.0, 1.2, 1.1], [1.15, 1.3, 1.4]) == "no measurable difference"
    assert mc.timing_claim([1.0, 1.1], [2.0, 2.1]) == "slower"
    assert mc.timing_claim([2.0, 2.1], [1.0, 1.1]) == "faster"
    assert mc.timing_claim([1.15, 1.3, 1.4], [1.0, 1.2, 1.1]) == "no measurable difference"
    assert mc.timing_claim([1.0], [2.0]) is None


def test_load_over_the_limits_marks_the_timing_untrusted(tmp_path):
    quiet = {"cpu_pct": 15.0, "gpu_util_pct": 10, "vram_gib": 1.5}
    busy = {"cpu_pct": 16.0, "gpu_util_pct": 11, "vram_gib": 1.6}
    assert mc.load_reasons(quiet, 1.0, "cuda") == []
    assert len(mc.load_reasons(busy, 1.0, "cuda")) == 3
    assert mc.load_reasons(busy, 1.0, "cpu") == ["cpu 16%"]
    run, manifest = _mini_run(tmp_path, "16gb", "tagging", "qwen3_5_2b", "qwen3_5_4b", 1.0, 1.5, ("a", "b"))
    units = [json.loads(line) for line in (run / "units.jsonl").read_text().splitlines()]
    units[0]["load_before"], units[1]["load_before"] = [quiet], [busy]
    (run / "units.jsonl").write_text("".join(json.dumps(u) + "\n" for u in units))
    for r, (base, cand) in enumerate(((1.0, 2.0), (1.1, 2.1)), 1):
        folder = run / "timing" / f"r{r}-cuda"
        folder.mkdir(parents=True)
        for unit, latency in (("qwen3_5_2b", base), ("qwen3_5_4b", cand)):
            ec.append_partial(ec.partial_path(str(folder / "results")),
                              {"model": f"16gb|tagging|{unit}", "path": "p0", "state": "ok", "latency_s": latency})
    tiers = mc.analyze_run(str(run), manifest)
    slot = tiers["16gb"]["slots"]["tagging"]
    got = next(c for c in slot["candidates"] if c["id"] == "qwen3_5_4b")["speed"]
    assert got["runs"] == [2.0, 2.1] and got["claim"] == "slower" and got["untrusted"]
    md = mc.render_report_md({"env": {}, "manifest": manifest, "tiers": tiers})
    assert "2.05 (2.00-2.10) | slower" in md and "no: cpu 16%" in md
