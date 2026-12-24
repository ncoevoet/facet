"""The passes planned for a graphics card, and a scan whose models all fit into one pass.

One pass: every model stays loaded between the chunks, and a shortage of card memory splits the
pass for the rest of the scan. Otherwise the plan has the lowest peak, then the fewest passes.
A pretend card does the arithmetic with the planner's own figures; PyTorch is not needed.
"""

import logging
import sys
import threading
import types
import weakref

import pytest

import processing.multi_pass as multi_pass
from config import ScoringConfig
from config_resolve import defaults_path
from models.model_manager import ModelManager
from processing.routing import route_models
from tests._card_support import GIB, PretendCard
from utils import system_memory
from utils.prepare_ahead import note_error

SPLIT = [{"qwen3_5_tagger"}, {"clip", "topiq", "saliency", "topiq_nr_face"},
         {"liqe", "topiq_iaa", "insightface", "samp_net"}]
EVERY = set().union(*SPLIT)
SMALL = ("samp_net", "insightface")


class _Card(PretendCard, ModelManager):
    """The real planner of a shipped profile, and a card its models are loaded on."""

    def __init__(self, vram, others, profile):
        config = ScoringConfig(defaults_path(), validate=False)
        config.config["models"]["vram_profile"] = profile or config.profile_for_vram(vram)
        super().__init__(config, memory_provider=lambda: types.SimpleNamespace(available=1024 * GIB))
        self.insert(vram * GIB, others * GIB)
        self.vram, self.events, self.fail_load, self.saved = vram, [], set(), []

    def roster(self):
        return route_models(self.config.config, self.get_active_profile(),
                            self.config.get_extended_iqa_settings(), lambda needed: self.vram >= needed)

    def plan(self):
        return self.group_passes_by_vram(self.roster(), self.vram)

    def figures(self, name):
        alone, held = (int(figure * GIB) for figure in self._vram_alone_and_held(name))
        return (0, alone - held, held) if name == "insightface" else (held, alone - held, 0)

    def ran(self):
        """(chunk, model, models on the card) of every finished step."""
        return [event[1:] for event in self.events if event[0] == "ran"]


@pytest.fixture
def make_card(monkeypatch):
    """``make_card(vram, others)``: a card, both in GiB, in a computer without PyTorch."""
    def make(vram=15.99, others=0.0, device="cuda", profile=None, ram=64.0):
        monkeypatch.setattr("models.model_manager._ensure_torch", lambda: None)
        monkeypatch.setattr("utils.device.get_device", lambda: device)
        monkeypatch.setattr(system_memory, "memory_limit_bytes", lambda: None)
        monkeypatch.setattr(ModelManager, "detect_system_ram_gb", staticmethod(lambda: ram))
        monkeypatch.setattr(ModelManager, "detect_available_ram_gb", staticmethod(lambda: ram))
        return _Card(vram, others, profile)
    return make


@pytest.fixture
def scan(monkeypatch, caplog):
    """``scan(card, chunks, during)``: a scan planned by the scan itself; ``during(chunk, model)`` precedes each step."""
    caplog.set_level(logging.INFO, logger="facet.multi_pass")

    def run(card, chunks=4, during=None, on_error=None, saved=True):
        torch = types.SimpleNamespace(cuda=types.SimpleNamespace(
            is_available=lambda: True, empty_cache=lambda: None, device_count=lambda: 0))
        monkeypatch.setitem(sys.modules, "torch", torch)
        monkeypatch.setattr(multi_pass, "torch", torch)
        card.connect(monkeypatch, torch.cuda)
        monkeypatch.setattr("analyzers.form_facet.warmup", lambda: None)
        settings = {"ram_chunk_size": 1, "load_workers": 1, "auto_tuning": {"enabled": False}}
        scorer = types.SimpleNamespace(config=card.config, flush_person_centroids=lambda: None)
        proc = multi_pass.ChunkedMultiPassProcessor(
            scorer, card, {**card.config.config, "processing": settings}, on_error=on_error)
        proc.DECODE_AHEAD = False

        def step(name, model, images, results):
            chunk = proc.metrics["chunks_processed"]
            if during is not None:
                during(chunk, name)
            card.work(name)
            card.events.append(("ran", chunk, name, set(card.models)))

        monkeypatch.setattr(proc, "_run_model_pass", step)
        monkeypatch.setattr(proc, "_fetch_exif", lambda paths, stop_event: {})
        monkeypatch.setattr(proc, "_load_images", lambda paths, **kwargs: {
            path: {"pixels": None, "width": 1000, "height": 500} for path in paths})
        monkeypatch.setattr(proc, "_compute_aggregates", lambda results, images: None)
        monkeypatch.setattr(proc, "_save_results", lambda results, images: card.saved.extend(
            path for path in images if multi_pass.SCAN_FAILED_KEY not in results[path]))
        proc.process_directory([f"/p/{i}.jpg" for i in range(chunks)], show_progress=False)
        assert sorted(ran[:2] for ran in card.ran()) == sorted(
            (chunk, name) for chunk in range(chunks) for group in proc.pass_groups for name in group
            if name not in card.fail_load)
        assert card.saved == [f"/p/{i}.jpg" for i in range(chunks)] * saved
        return proc
    return run


@pytest.fixture
def split_lines(caplog):
    return lambda: [r.getMessage() for r in caplog.records if "passes instead of one" in r.getMessage()]


class TestPlan:
    @pytest.mark.parametrize("vram, passes", [
        (7.99, [{"clip"}, {"saliency", "liqe", "topiq_iaa"}, {"topiq_nr_face", "samp_net", "insightface"}]),
        (11.7, SPLIT), (14.0, SPLIT), (15.99, [EVERY]),
        (23.99, [EVERY - {"qwen3_5_tagger"} | {"qwen3_5_4b_tagger"}])])
    def test_the_documented_passes(self, make_card, vram, passes):
        assert [set(group) for group in make_card(vram).plan()] == passes

    @pytest.mark.parametrize("vram", [7.8, 8.2])
    def test_the_small_models_come_last_so_that_they_can_stay_loaded(self, make_card, vram):
        assert set(SMALL) <= set(make_card(vram, profile="12gb").plan()[-1])

    @pytest.mark.parametrize("vram, passes", [(10.59, 3), (10.6, 1), (15.29, 3), (15.3, 1), (20.09, 2), (20.1, 1)])
    def test_the_documented_sizes_from_which_all_models_run_in_one_pass(self, make_card, vram, passes):
        assert len(make_card(vram).plan()) == passes

    @pytest.mark.parametrize("vram", [7.99, 9.99, 11.7, 14.0, 20.0])
    def test_the_lowest_peak_comes_first_and_then_the_fewest_passes(self, make_card, vram):
        card = make_card(vram)
        plan, models = card.plan(), sorted(card.roster(), key=card.get_model_vram, reverse=True)
        lowest = max(map(card.get_model_vram, models))
        assert max(map(card.get_pass_vram, plan)) == lowest

        def fits_into(count, left, groups):
            if not left:
                return True
            model, *rest = left
            places = [i for i, group in enumerate(groups) if card.get_pass_vram([*group, model]) <= lowest]
            return any(fits_into(count, rest, [*groups[:i], [*groups[i], model], *groups[i + 1:]]) for i in places) or (
                len(groups) < count and fits_into(count, rest, [*groups, [model]]))

        assert fits_into(len(plan), models, []) and not fits_into(len(plan) - 1, models, [])

    def test_a_model_too_large_for_the_card_does_not_raise_the_other_passes(self, make_card):
        """CLIP needs 4.3 GiB alone and the plan of a 6 GiB card may use 3."""
        plan = make_card(6.0).plan()
        assert ["clip"] in plan and all(make_card(6.0).get_pass_vram(group) <= 3 for group in plan if group != ["clip"])

    def test_a_pass_needs_all_weights_and_the_working_memory_of_one(self, make_card):
        card = make_card()
        assert card.get_pass_vram(["topiq"]) == card.get_model_vram("topiq") == 3.5
        assert card.get_pass_vram(["topiq", "saliency"]) == 3.5 + 0.5
        assert card.get_pass_vram(["deqa", "saliency"]) == 16 + 2.9  # no measured weights: it counts in full

    def test_clip_counts_as_the_model_the_profile_loads(self, make_card):
        assert [make_card(vram).get_model_vram("clip") for vram in (7.99, 15.99)] == [4.3, 3.5]

    def test_weights_are_part_of_what_a_model_needs(self):
        assert all(0 < held < ModelManager.MODEL_VRAM_REQUIREMENTS[name]
                   for name, held in ModelManager.MODEL_VRAM_WEIGHTS.items())


class TestOnePass:
    def test_with_room_every_model_loads_once_and_is_unloaded_with_the_last_chunk(self, make_card, scan, split_lines):
        card = make_card()
        proc = scan(card)
        assert {name: card.loads(name) for name in EVERY} == dict.fromkeys(EVERY, 1)
        assert all(on_card == EVERY for _, _, on_card in card.ran())
        assert proc.metrics["kept_loaded_chunks"] == 3 and split_lines() == []
        last_step = max(i for i, event in enumerate(card.events) if event[0] == "ran")
        assert sorted(card.events[last_step + 1:-1]) == [("unload", name) for name in sorted(EVERY)]
        assert card.events[-1] == ("unload_all",)

    def test_out_of_memory_runs_the_step_alone_and_splits_the_plan(self, make_card, scan, split_lines, caplog):
        reports, card = [], make_card()

        def during(chunk, name):
            if (chunk, name) == (1, "clip"):
                card.others = 4 * GIB  # TOPIQ needs 3.3 beside weights of 9.0

        proc = scan(card, during=during, on_error=lambda *failure: reports.append(failure))
        assert [len(on_card) for chunk, name, on_card in card.ran() if chunk == 1] == [9, 9] + [1] * 7
        assert [set(group) for group in proc.pass_groups] == SPLIT and reports == []
        assert [card.loads(name) for name in SMALL] == [4, 4], "nothing stays after an out-of-memory error"
        assert split_lines() == [
            "3 passes instead of one for the rest of the scan: topiq ran out of memory beside the other models"]
        assert not [r for r in caplog.records if "inference failed" in r.getMessage()]

    @pytest.mark.parametrize("others, reason, loads", [
        (0, "saliency", [5, 5]), (10.2, "insightface", [4, 5])], ids=["one model", "a full card"])
    def test_a_model_that_only_loads_alone_is_not_a_failed_chunk(
            self, make_card, scan, split_lines, caplog, others, reason, loads):
        reports, card = [], make_card()
        load = card.load_model_only

        def load_model_only(name):
            if name == "saliency":  # fails at the first try; there is room again from the second one on
                first = not card.loads(name)
                card.others, card.fail_load = int(others * GIB) * first, {name} if first else set()
            return load(name)

        card.load_model_only = load_model_only
        proc = scan(card, on_error=lambda *failure: reports.append(failure))
        assert [len(on_card) for chunk, name, on_card in card.ran() if chunk == 0] == [1] * 9
        assert [set(group) for group in proc.pass_groups] == SPLIT and reports == []
        assert [card.loads(name) for name in SMALL] == loads, "nothing stays after an out-of-memory error"
        assert split_lines() == [
            f"3 passes instead of one for the rest of the scan: {reason} did not load beside the other models"]
        assert not [r for r in caplog.records if "failed to load" in r.getMessage()]

    @pytest.mark.parametrize("second", ["saliency", "insightface"])  # an optional and a required model
    def test_a_required_model_that_loads_in_the_smaller_plan_does_not_fail_the_chunk(self, make_card, scan, second):
        reports, card = [], make_card()
        load = card.load_model_only

        def load_model_only(name):
            card.fail_load = {name} if name in ("qwen3_5_tagger", second) and card.loads(name) == 0 else set()
            return load(name)

        card.load_model_only = load_model_only
        proc = scan(card, on_error=lambda *failure: reports.append(failure))
        assert [set(group) for group in proc.pass_groups] == SPLIT and reports == []
        assert [name for chunk, name, _ in card.ran() if chunk == 0].count("qwen3_5_tagger") == 1

    def test_a_required_model_that_does_not_load_alone_either_fails_every_chunk(self, make_card, scan):
        reports, card = [], make_card()
        card.fail_load = {"topiq"}
        proc = scan(card, chunks=3, on_error=lambda *failure: reports.append(failure), saved=False)
        assert [set(group) for group in proc.pass_groups] == SPLIT
        assert reports == [(f"/p/{i}.jpg", "topiq", "required model pass failed: topiq") for i in range(3)]

    @pytest.mark.parametrize("missing", [{"samp_net"}, {"saliency"}, {"liqe", "saliency", "samp_net"}],
                             ids=lambda missing: "+".join(sorted(missing)))
    def test_an_optional_model_that_never_loads_does_not_cost_the_one_pass_plan(
            self, make_card, scan, split_lines, caplog, missing):
        card = make_card()
        card.fail_load = missing
        proc = scan(card, chunks=3)
        assert max(card.loads(name) for name in EVERY - missing) == 2
        assert proc.metrics["kept_loaded_chunks"] == 2 and split_lines() == []
        warnings = [r.getMessage() for r in caplog.records if r.levelno >= logging.WARNING]
        assert sorted(warnings) == sorted(
            f"Supplementary model '{name}' failed to load, skipping." for name in missing for _ in range(3))
        stay = [r.getMessage() for r in caplog.records if "Stay loaded" in r.getMessage()]
        assert stay == ["Stay loaded between chunks: " + ", ".join(sorted(EVERY - missing))]

    def test_an_optional_model_is_tried_again_on_an_empty_card(self, make_card, scan):
        left, loaded, card = [], [], make_card()
        card.fail_load = {"saliency"}
        load = card.load_model_only

        def load_model_only(name):
            if name == "saliency" and card.loads(name) == 1:
                left.append(sum(model() is not None for model in loaded))
            model = load(name)
            if model is not None:
                loaded.append(weakref.ref(model))
            return model

        card.load_model_only = load_model_only
        scan(card)
        assert left == [0]

    def test_a_decode_out_of_memory_counts_also_while_an_optional_model_fails_to_load(
            self, make_card, scan, split_lines):
        card = make_card()
        card.fail_load = {"samp_net"}
        load = card.load_model_only

        def load_model_only(name):
            if name == "samp_net" and card.loads(name) == 0:
                decode = threading.Thread(target=note_error, args=(MemoryError("a photo"),))
                decode.start()
                decode.join()
            return load(name)

        card.load_model_only = load_model_only
        scan(card)
        assert split_lines() == ["3 passes instead of one for the rest of the scan: "
                                 "a step ran out of memory or a model did not load"]

    def test_a_step_out_of_memory_still_splits_when_an_optional_model_never_loads(self, make_card, scan, split_lines):
        card = make_card()
        card.fail_load = {"samp_net"}

        def during(chunk, name):
            if (chunk, name) == (1, "clip"):
                card.others = 4 * GIB

        proc = scan(card, during=during)
        assert [set(group) for group in proc.pass_groups] == SPLIT and len(split_lines()) == 1
        assert card.loads("insightface") == 5

    @pytest.mark.parametrize("listed", [[], None], ids=["empty", "no key"])
    @pytest.mark.parametrize("room", [True, False])
    def test_without_listed_models_nothing_stays(self, make_card, scan, split_lines, listed, room):
        reports, card = [], make_card()
        profile = card.get_active_profile()
        del profile["keep_loaded"]
        if listed is not None:
            profile["keep_loaded"] = listed

        def during(chunk, name):
            if (chunk, name) == (1, "clip") and not room:
                card.others = 4 * GIB

        proc = scan(card, during=during, on_error=lambda *failure: reports.append(failure))
        assert {name: card.loads(name) for name in EVERY} == {
            name: 4 if room or name in ("qwen3_5_tagger", "clip", "topiq") else 5 for name in EVERY}
        assert proc.metrics["kept_loaded_chunks"] == 0 and reports == []
        assert (len(proc.pass_groups), len(split_lines())) == ((1, 0) if room else (3, 1))

    def test_too_little_room_splits_the_plan_and_the_small_models_stay_later(self, make_card, scan, split_lines):
        card = make_card(others=1.5)
        proc = scan(card, chunks=5)
        assert all(on_card == EVERY for chunk, _, on_card in card.ran() if chunk == 0)
        assert [set(group) for group in proc.pass_groups] == SPLIT
        assert split_lines() == ["3 passes instead of one for the rest of the scan: too little card memory is free"]
        assert [card.loads(name) for name in ("clip", *SMALL)] == [5, 2, 2]

    @pytest.mark.parametrize("chunks", [1, 3])
    @pytest.mark.parametrize("others, readable, reason", [
        (2.0, True, None), (2.2, True, "too little card memory is free"),
        (0.0, False, "nvidia-smi does not say how much card memory is free")])
    def test_the_free_card_memory_is_asked_for_before_the_first_load(
            self, make_card, scan, split_lines, chunks, others, readable, reason):
        """The plan needs 12.3 GiB of 15.99, and a tenth of the card must stay free beside it."""
        card, before = make_card(others=others), []
        card.readable = readable
        load = card.load_model_only

        def load_model_only(name):
            before.append(split_lines())
            return load(name)

        card.load_model_only = load_model_only
        scan(card, chunks=chunks)
        first_chunk = [on_card for chunk, _, on_card in card.ran() if chunk == 0]
        if reason is None:
            assert before[0] == [] and first_chunk == [EVERY] * 9
        else:
            assert before[0] == split_lines() == [f"3 passes instead of one for the rest of the scan: {reason}"]
            assert first_chunk == [group for group in map(set, card.split_pass(card.roster())) for _ in group]

    def test_a_scan_on_the_cpu_is_planned_by_ram_also_beside_a_card(self, make_card, scan):
        """``FACET_DEVICE=cpu`` on a PC with a CUDA card: 21 GB of RAM do not hold all models at once."""
        plans = []
        for vram in (15.99, 0.0):
            card = make_card(vram, device="cpu", profile="16gb", ram=21.0)
            proc = scan(card, chunks=1)
            plans.append((proc.pass_groups, proc.available_vram, card._cpu_plan))
        assert plans[0] == plans[1]
        assert len(plans[0][0]) == 2 and plans[0][1] == 0.0
        assert set().union(*plans[0][0]) == EVERY - {"qwen3_5_tagger"}

    @pytest.mark.parametrize("device", ["cpu", "mps"])
    def test_off_cuda_nothing_is_kept_or_split(self, make_card, scan, split_lines, device):
        card = make_card(device=device)
        proc = scan(card, chunks=3)
        assert len(proc.pass_groups) == 1 and split_lines() == [] and card.readings == 0
        assert {card.loads(name) for name in proc.pass_groups[0]} == {3}
