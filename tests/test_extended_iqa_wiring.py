"""No-GPU wiring tests for the optional extended-IQA scan-time writers
(processing/multi_pass).

The real qrealign / aesthetic_v25 / deqa scorers need a GPU, so these tests only
verify the routing the scan depends on: config gating in _select_models, the
model->column map, and that _pass_pyiqa writes a stub scorer's score to the
dedicated column (never clobbering the primary 'aesthetic').
"""

import pytest

from processing.multi_pass import ChunkedMultiPassProcessor


class _FakeMM:
    def __init__(self, profile):
        self._p = profile

    def get_active_profile(self):
        return self._p


class _FakeCfg:
    def __init__(self, ext):
        self._ext = ext

    def get_extended_iqa_settings(self):
        return self._ext


class _FakeScorer:
    def __init__(self, ext):
        self.config = _FakeCfg(ext)


def _proc(ext):
    """A ChunkedMultiPassProcessor with just the attrs _select_models reads."""
    proc = ChunkedMultiPassProcessor.__new__(ChunkedMultiPassProcessor)
    proc.config = {}
    proc.available_vram = 16.0
    proc.model_manager = _FakeMM({
        "aesthetic_model": "clip-mlp",
        "supplementary_pyiqa": [],
        "saliency_enabled": False,
        "tagging_model": "clip",
        "composition_model": "none",
    })
    proc.scorer = _FakeScorer(ext)
    return proc


def test_column_map_routes_extended_to_dedicated_columns():
    cm = ChunkedMultiPassProcessor.PYIQA_COLUMN_MAP
    # Q-ReAlign is native (own pass handler writing qrealign_score), not a pyiqa model.
    assert "qrealign" not in cm
    assert "qrealign" not in ChunkedMultiPassProcessor.PYIQA_MODELS
    assert cm["aesthetic_v25"] == "aesthetic_v25"
    assert cm["deqa"] == "deqa_score"
    assert {"aesthetic_v25", "deqa"} <= set(ChunkedMultiPassProcessor.PYIQA_MODELS)


def test_select_models_gates_extended_on_config():
    off = _proc({"qrealign": False, "aesthetic_v25": False, "deqa": False})._select_models()
    assert not ({"qrealign", "aesthetic_v25", "deqa"} & set(off))

    on = _proc({"qrealign": True, "aesthetic_v25": True, "deqa": False})._select_models()
    assert "qrealign" in on
    assert "aesthetic_v25" in on
    assert "deqa" not in on   # disabled flag stays out


def _settings(tmp_path, ext, profile=None, weight=0):
    """get_extended_iqa_settings() for a minimal config with this iqa_extended."""
    import json
    from config import ScoringConfig

    cfg = tmp_path / "c.json"
    doc = {"categories": [{"name": "default", "weights": {"qrealign_percent": weight}}], "iqa_extended": ext}
    if profile is not None:
        doc["models"] = {"vram_profile": profile}
    cfg.write_text(json.dumps(doc))
    return ScoringConfig(str(cfg), validate=False).get_extended_iqa_settings()


def test_qrealign_auto_is_off_when_nothing_needs_the_score(tmp_path):
    """'auto' (the default) with no qrealign weight and default licensing: off everywhere."""
    # Explicit "auto" and an absent key must behave identically.
    assert _settings(tmp_path, {"qrealign": "auto"}, profile="legacy")["qrealign"] is False
    assert _settings(tmp_path, {}, profile="legacy")["qrealign"] is False

    for profile in ("8gb", "12gb", "16gb", "24gb"):
        assert _settings(tmp_path, {"qrealign": "auto"}, profile=profile)["qrealign"] is False
        assert _settings(tmp_path, {}, profile=profile)["qrealign"] is False


def test_qrealign_auto_is_on_for_a_weighted_category_except_on_legacy(tmp_path):
    assert _settings(tmp_path, {}, profile="legacy", weight=5)["qrealign"] is False
    for profile in ("8gb", "12gb", "16gb", "24gb"):
        assert _settings(tmp_path, {}, profile=profile, weight=5)["qrealign"] is True
        assert _settings(tmp_path, {"qrealign": False}, profile=profile, weight=5)["qrealign"] is False


@pytest.mark.parametrize("values, on", [((0, 5), True), ((None, "5"), False), ((None, 5), True)])
def test_qrealign_auto_reads_every_category_and_tolerates_bad_values(tmp_path, values, on):
    import json
    from config import ScoringConfig

    cfg = tmp_path / "c.json"
    cfg.write_text(json.dumps({"models": {"vram_profile": "16gb"}, "categories": [
        {"name": f"c{i}", "weights": {"qrealign_percent": value}} for i, value in enumerate(values)]}))
    assert ScoringConfig(str(cfg), validate=False).get_extended_iqa_settings()["qrealign"] is on


def test_qrealign_auto_is_unchanged_in_commercial_mode(tmp_path):
    import licensing

    licensing.set_policy("commercial")
    try:
        assert _settings(tmp_path, {}, profile="legacy")["qrealign"] is False
        for profile in ("8gb", "12gb", "16gb", "24gb"):
            assert _settings(tmp_path, {}, profile=profile)["qrealign"] is True
    finally:
        licensing.reset_policy()


@pytest.mark.parametrize("weight,listed", [(0, False), (5, True)])
def test_doctor_and_scan_queue_share_the_auto_rule(weight, listed):
    import licensing
    from diagnostics import _components_in_use

    cfg = {"categories": [{"name": "default", "weights": {"qrealign_percent": weight}}],
           "models": {"profiles": {"16gb": {}}}}
    ids = _components_in_use(cfg, "16gb", licensing.Policy("default", False))
    assert ("qrealign_native" in ids) is listed


def test_qrealign_explicit_bool_overrides_the_profile(tmp_path):
    # ON where 'auto' would say off...
    assert _settings(tmp_path, {"qrealign": True}, profile="legacy")["qrealign"] is True
    # ...and OFF where 'auto' would say on.
    assert _settings(tmp_path, {"qrealign": False}, profile="16gb")["qrealign"] is False


@pytest.mark.parametrize("on", [True, False])
def test_explicit_qrealign_does_not_look_for_a_gpu(tmp_path, monkeypatch, on):
    """Detecting the profile imports torch, and an explicit setting does not depend on it."""
    from config import ScoringConfig

    searches = []
    monkeypatch.setattr(ScoringConfig, "detect_gpu_vram_gb", lambda *_: searches.append(1) or 16.0)
    assert _settings(tmp_path, {"qrealign": on}, profile="auto")["qrealign"] is on
    assert not searches
    assert _settings(tmp_path, {"qrealign": "auto"}, profile="auto", weight=5)["qrealign"] is True
    assert searches


def test_extended_iqa_settings_are_plain_bools(tmp_path):
    """Downstream gating is `if ext.get(k)` — never a variant string to re-parse."""
    s = _settings(tmp_path, {"qrealign": "auto", "aesthetic_v25": True}, profile="16gb")
    assert set(s) == {"qrealign", "aesthetic_v25", "deqa"}
    for key, value in s.items():
        assert isinstance(value, bool), f"{key} is {type(value).__name__}, not bool"
    assert s["aesthetic_v25"] is True
    assert s["deqa"] is False   # absent -> off (plain bool, no tri-state)


def test_qrealign_auto_honors_the_env_profile_override(tmp_path, monkeypatch):
    """FACET_VRAM_PROFILE is folded in by _load_config, so 'auto' sees it too."""
    monkeypatch.setenv("FACET_VRAM_PROFILE", "legacy")
    assert _settings(tmp_path, {"qrealign": "auto"}, profile="16gb", weight=5)["qrealign"] is False
    monkeypatch.setenv("FACET_VRAM_PROFILE", "16gb")
    assert _settings(tmp_path, {"qrealign": "auto"}, profile="legacy", weight=5)["qrealign"] is True


def test_pass_pyiqa_writes_dedicated_extended_column():
    proc = ChunkedMultiPassProcessor.__new__(ChunkedMultiPassProcessor)

    class _Scorer:
        def score_batch(self, imgs):
            return [7.5 for _ in imgs]

    images = {"/p.jpg": {"pixels": object()}}
    results = {"/p.jpg": {}}
    proc._pass_pyiqa(_Scorer(), "deqa", images, results)
    assert results["/p.jpg"]["deqa_score"] == 7.5
    # An extended model must NOT clobber the primary aesthetic/quality columns.
    assert "aesthetic" not in results["/p.jpg"]
    assert "quality_score" not in results["/p.jpg"]


def test_recompute_iqa_labels_a_metal_run_and_keeps_one_model_per_pass(
    tmp_path, caplog, monkeypatch
):
    """A Metal recompute must be logged as accelerated, and stay one-model-per-pass.

    ``detect_vram`` reports 0.0GB on Apple Metal, which the old label rendered
    as "CPU" on a machine that really was GPU-accelerated. The packing stays
    deliberately conservative there: unified memory is system RAM shared with
    the OS, so co-loading every model is not the same bet as co-loading them in
    a dedicated VRAM budget.
    """
    import logging

    import pytest

    pytest.importorskip("torch", reason="recompute_iqa_from_thumbnails imports pyiqa_scorer, which needs torch")

    import models.model_manager as mm
    from db import get_connection
    from db.schema import init_database
    from processing.scorer import Facet
    from tests.conftest import insert_photo

    db = str(tmp_path / "iqa.db")
    init_database(db)
    with get_connection(db) as conn:
        insert_photo(conn, {"path": "/p.jpg", "filename": "p.jpg", "thumbnail": b"thumb"})
        conn.commit()

    monkeypatch.setattr(mm.ModelManager, "detect_vram", staticmethod(lambda: 0.0))
    monkeypatch.setattr(mm.ModelManager, "detect_accelerator", staticmethod(lambda: "mps"))
    monkeypatch.setattr(mm.ModelManager, "detect_system_ram_gb", staticmethod(lambda: 36.0))

    executed = []
    monkeypatch.setattr(
        Facet, "_run_iqa_pass",
        lambda self, model_names, batch_size, counters: executed.append(list(model_names)),
    )

    facet = Facet(db_path=db, lightweight=True)
    with caplog.at_level(logging.INFO):
        facet.recompute_iqa_from_thumbnails()

    assert "| mps accelerator, unified memory (36GB) |" in caplog.text
    assert executed == [[model] for model, _ in facet._IQA_MODELS]


def test_qrealign_spec_pins_the_validated_aesthetic_head():
    """The A/B that chose Q-ReAlign scored task_='aesthetic'; pyiqa's default is
    'quality'. The spec must pin the validated head or the shipped column is a
    different (ceiling-compressed) distribution than the one that was measured."""
    import inspect
    from models.qrealign_native import QReAlignNativeScorer

    # The native scorer's default task is the validated aesthetic head, and the
    # multi-pass column handler asks for 'aesthetic' explicitly.
    assert inspect.signature(QReAlignNativeScorer.score).parameters['task'].default == 'aesthetic'
    # scripts/qrealign_ab.py is the record of what was validated.
    import re
    from pathlib import Path
    ab = Path(__file__).resolve().parent.parent / "scripts" / "qrealign_ab.py"
    m = re.search(r'^SCORE_TASK\s*=\s*"([^"]+)"', ab.read_text(encoding="utf-8"), re.M)
    assert m and m.group(1) == 'aesthetic'


def test_spec_task_is_forwarded_as_a_per_call_kwarg(monkeypatch):
    """CONTRACT: pyiqa's InferenceModel.forward passes **kwargs to the net, so
    the task head is only selectable per call — setting it on .net does nothing.
    Every inference entry point (score_image AND score_batch) must forward it."""
    import pytest

    pytest.importorskip("torch", reason="models.pyiqa_scorer imports torch")
    from PIL import Image
    from models import pyiqa_scorer
    from models.pyiqa_scorer import PyIQAScorer

    # No shipped spec carries a task head any more; the machinery stays, so
    # exercise it with a spec that does.
    monkeypatch.setitem(pyiqa_scorer.PYIQA_MODELS, 'task_demo',
                        {**pyiqa_scorer.PYIQA_MODELS['topiq'], 'task': 'aesthetic'})

    class _KwargCapturingModel:
        def __init__(self):
            self.kwargs = []

        def __call__(self, batch, **kwargs):
            self.kwargs.append(kwargs)
            return batch.mean(dim=[1, 2, 3], keepdim=False).unsqueeze(1)

    def _scorer(name):
        s = PyIQAScorer(name, device='cpu')
        s.model = _KwargCapturingModel()
        s._loaded = True
        return s

    img = Image.new("RGB", (32, 32), (128, 128, 128))

    qr = _scorer('task_demo')
    qr.score_image(img)
    qr.score_batch([img, img])
    assert qr.model.kwargs == [{'task_': 'aesthetic'}] * 3

    # A spec without a 'task' must keep calling the model with no extra kwargs
    # (batchable models go through the stacked-tensor path too).
    topiq = _scorer('topiq')
    topiq.score_image(img)
    topiq.score_batch([img, img])
    assert topiq.model.kwargs == [{}, {}]        # 1 serial + 1 stacked forward


def test_photos_schema_has_extended_iqa_columns(tmp_path):
    """The persistence path writes these columns, so the schema must define them
    (guards against the save INSERT and the column being out of sync)."""
    import sqlite3
    from db.schema import init_database

    db = str(tmp_path / "s.db")
    init_database(db)
    conn = sqlite3.connect(db)
    cols = {r[1] for r in conn.execute("PRAGMA table_info(photos)")}
    conn.close()
    assert {"aesthetic_v25", "qrealign_score", "deqa_score"} <= cols
    # Q-Align was replaced by Q-ReAlign: a fresh DB must not carry its column.
    assert "qalign_score" not in cols


def test_qrealign_sizes_match_the_schema_and_each_has_a_budget():
    """A size must be configurable (schema) AND budgeted (ModelManager) AND loadable (MODELS).

    The stale 'pro' entry was loadable but neither configurable nor budgeted: a 9B model
    that would have been planned as the 0.8B Mini.
    """
    import json
    from pathlib import Path

    from models.model_manager import ModelManager
    from models.qrealign_native import MODELS

    schema = json.loads((Path(__file__).resolve().parent.parent / "config"
                         / "scoring_config.schema.json").read_text(encoding="utf-8"))

    def find(node):
        if isinstance(node, dict):
            if "qrealign_size" in node:
                return node["qrealign_size"]
            for value in node.values():
                hit = find(value)
                if hit is not None:
                    return hit
        elif isinstance(node, list):
            for value in node:
                hit = find(value)
                if hit is not None:
                    return hit
        return None

    assert set(MODELS) == set(find(schema)["enum"])
    # mini uses the table entry, every other size needs its own budget constant.
    assert {s for s in MODELS if s != "mini"} == {"lite"}
    assert ModelManager.QREALIGN_LITE_VRAM_GB > ModelManager.MODEL_VRAM_REQUIREMENTS["qrealign"]
    assert ModelManager.QREALIGN_LITE_RAM_GB > ModelManager.MODEL_RAM_REQUIREMENTS["qrealign"]


@pytest.mark.parametrize("size, qrealign", [("mini", 3.4), ("lite", 12.4)])
def test_recompute_iqa_counts_the_memory_the_scan_planner_counts(size, qrealign):
    from types import SimpleNamespace

    from processing.scorer import Facet

    facet = Facet.__new__(Facet)
    facet.config = SimpleNamespace(get_qrealign_size=lambda: size)
    models = [name for name, _ in Facet._BASE_IQA_MODELS] + ["qrealign"]
    assert [facet._iqa_model_vram_gb(name) for name in models] == [1.4, 1.0, 1.8, qrealign]


def test_recompute_iqa_qrealign_gets_a_real_device(monkeypatch):
    """--recompute-iqa builds a lightweight Facet (device None); Q-ReAlign must not get None."""
    from types import SimpleNamespace

    import licensing
    from processing.scorer import Facet

    built = []

    class Stub:
        def __init__(self, size, device):
            built.append(device)

        def load(self):
            return self

    monkeypatch.setattr(licensing, 'require', lambda feature: None)
    monkeypatch.setattr('models.qrealign_native.QReAlignNativeScorer', Stub)
    monkeypatch.setattr('utils.device.get_device', lambda: 'cuda')
    facet = Facet.__new__(Facet)
    facet.device = None
    facet.config = SimpleNamespace(get_qrealign_size=lambda: 'mini')

    facet._make_iqa_scorer('qrealign')

    assert built == ['cuda']
