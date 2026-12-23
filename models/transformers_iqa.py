"""Shared lifecycle and score scaling of the transformers-loaded IQA scorers.

AestheticV25Scorer and DeQAScorer mirror PyIQAScorer's interface; this mixin
holds what the two had copied verbatim. A subclass provides ``model``,
``processor``, ``_loaded`` and ``score_range``.
"""


class TransformersIQAScorer:
    model: object
    processor: object
    _loaded: bool
    score_range: tuple

    def _release_model(self) -> bool:
        """Free the model/processor and release VRAM; False when nothing was loaded."""
        if not self._loaded:
            return False

        import torch

        if self.model is not None:
            if hasattr(self.model, "cpu"):
                try:
                    self.model.cpu()
                except NotImplementedError:
                    pass
            del self.model
            self.model = None
        self.processor = None
        self._loaded = False
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
        return True

    def _normalize_score(self, raw_score) -> float:
        """Normalize a raw MOS to the 0-10 range.

        Maps ``score_range`` linearly onto (0, 10) so endpoints land at 0.0 and
        10.0 — identical in style to PyIQAScorer so all IQA scorers share one
        downstream convention.

        Args:
            raw_score: Raw score (tensor, numpy scalar, or Python number).

        Returns:
            Normalized score in 0-10 as a Python float.
        """
        if hasattr(raw_score, "item"):
            raw_score = raw_score.item()
        raw_score = float(raw_score)

        min_val, max_val = self.score_range

        # Clamp to expected range before normalizing.
        raw_score = max(float(min_val), min(float(max_val), raw_score))

        if max_val > min_val:
            normalized = (raw_score - min_val) / (max_val - min_val)
        else:
            normalized = raw_score

        result = float(normalized * 10.0)
        return max(0.0, min(10.0, result))
