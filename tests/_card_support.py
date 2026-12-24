"""A pretend graphics card under the models of a scan. PyTorch is not needed.

It adds up what the loaded models take beside other programs, lets a load or a step fail for lack
of room, and records every load, unload and reading of its memory.
"""

import processing.multi_pass as multi_pass
from utils.prepare_ahead import note_error

GIB = 1024 ** 3
OOM = RuntimeError("CUDA out of memory. Tried to allocate 2.00 GiB")


class _Model:
    pass


class PretendCard:
    """Put before a model manager that has ``device``, ``models`` and ``events``.

    The subclass gives the arithmetic: ``figures(name)`` are the bytes of a model's weights as
    PyTorch counts them, of its working memory while it runs, and of what it takes outside PyTorch.
    """

    def insert(self, size, others=0):
        """A card of ``size`` bytes, of which other programs hold ``others``."""
        self.size, self.others, self.readable, self.peak, self.readings = int(size), int(others), True, 0, 0

    def detect_vram(self):
        """As the real one: the card is reported also when ``FACET_DEVICE=cpu`` keeps the models off it."""
        return self.size / GIB

    def _sum(self, part):
        return sum(self.figures(name)[part] for name in self.models)

    def reserved(self):
        return self._sum(0)

    def free(self):
        return self.size - self.others - self._sum(0) - self._sum(2)

    def _fits(self, needed):
        return self.device != "cuda" or needed <= self.free()

    def work(self, name):
        working = self.figures(name)[1]
        if not self._fits(working):
            raise OOM
        self.peak = max(self.peak, self.reserved() + working)

    def reset_peak(self):
        self.peak = self.reserved()

    def load_model_only(self, name):
        if name not in self.models:
            self.events.append(("load", name))
            weights, _, outside = self.figures(name)
            if name in self.fail_load or not self._fits(weights + outside):
                note_error(MemoryError(name))  # as the real one: the loaders hide why
                return None
            self.models[name] = _Model()
        return self.models[name]

    def unload_model(self, name, reclaim=True):
        if self.models.pop(name, None) is not None:
            self.events.append(("unload", name))

    def unload_all(self, keep_cached=()):
        self.events.append(("unload_all",))
        self.models.clear()

    def loads(self, name):
        return self.events.count(("load", name))

    def connect(self, monkeypatch, cuda):
        """Let the scan read this card, through ``cuda`` (``torch.cuda`` or a stand-in) and the driver.

        The pretend models write no tags, so the text half of SigLIP 2, which sorts them, is not built.
        """
        def counted(value):
            def read():
                self.readings += 1
                return value()
            return read

        monkeypatch.setattr(multi_pass, "build_vision_tag_sorter", lambda config, model_manager: None)
        monkeypatch.setattr(multi_pass, "free_card_bytes", counted(lambda: self.free() if self.readable else None))
        for name, value in (("memory_reserved", self.reserved), ("max_memory_reserved", lambda: self.peak),
                            ("reset_peak_memory_stats", self.reset_peak)):
            monkeypatch.setattr(cuda, name, counted(value), raising=False)
