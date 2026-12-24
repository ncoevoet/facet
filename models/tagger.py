"""
Facet Tagger Module

Uses CLIP/SigLIP embeddings to generate semantic tags for images based on
similarity to predefined tag vocabulary.
"""


from typing import Any
import hashlib
import importlib
import logging
import os
from pathlib import Path

import numpy as np

from config.category_filter import SORTED_VISION_TAGS
from models.weights import pretrained_model_path
from utils import bytes_to_embedding, string_to_tags, tags_to_string
from utils.held_files import replace_file
from utils.prepare_ahead import note_error

logger = logging.getLogger("facet.tagger")

_tokenizer_cache: dict[tuple[Any, Any], Any] = {}

# Part of the text vector cache key. Raise it when the text forward or the normalisation in
# _encode_tokens changes, or how _tokenize or load_siglip_text_encoder prepare it: the
# vectors kept on disk are then stale.
TEXT_VECTORS_REVISION = 1

# Prompts per CLIP (open_clip) text forward on CPU and CUDA. The whole tag
# vocabulary in one was the memory peak of a scan on small cards. SigLIP 2 keeps
# one forward: in fp16, parts changed a tag. Part of the text vector cache key.
TEXT_ENCODE_BATCH = 64


def _get_tokenizer(backend, model_name):
    """Return a cached tokenizer for ``(backend, model_name)``.

    ``from_pretrained``/``get_tokenizer`` are expensive and stateless, so a
    process-level cache avoids re-instantiating once per moment prompt and once
    per caption-backfill chunk.
    """
    key = (backend, model_name)
    tokenizer = _tokenizer_cache.get(key)
    if tokenizer is None:
        if backend == 'transformers':
            from transformers import AutoTokenizer
            tokenizer = AutoTokenizer.from_pretrained(model_name)
        else:
            import open_clip
            tokenizer = open_clip.get_tokenizer(model_name or 'ViT-L-14')
        _tokenizer_cache[key] = tokenizer
    return tokenizer


def _tokenize(model_name, backend, texts):
    """What a text tower is given for ``texts``: the single tokenizer call."""
    tokenizer = _get_tokenizer(backend, model_name)
    if backend == 'transformers':
        return tokenizer(
            texts, padding="max_length", max_length=64, truncation=True,
            return_tensors="pt",
        )
    return tokenizer(texts)


def _token_parts(backend, device, tokens, rows):
    """``tokens`` (``rows`` prompts), for CLIP in parts of TEXT_ENCODE_BATCH."""
    import torch

    if (backend != 'open_clip' or rows <= TEXT_ENCODE_BATCH
            or torch.device(device).type not in ('cpu', 'cuda')):
        yield tokens
        return
    for start in range(0, rows, TEXT_ENCODE_BATCH):
        yield tokens[start:start + TEXT_ENCODE_BATCH]


def _encode_tokens(model, backend, device, tokens, rows):
    """L2-normalized text vectors of ``_tokenize``'s output.

    Raise TEXT_VECTORS_REVISION when the forward or the normalisation changes.
    """
    import torch

    features = []
    with torch.no_grad():
        for part in _token_parts(backend, device, tokens, rows):
            part = part.to(device)
            if backend == 'transformers':
                text_features = model.get_text_features(**part)
                if not isinstance(text_features, torch.Tensor):
                    text_features = text_features.pooler_output
            else:
                text_features = model.encode_text(part)
            features.append(text_features)
    text_features = torch.cat(features) if len(features) > 1 else features[0]
    return text_features / text_features.norm(dim=-1, keepdim=True)


def encode_text_prompts(model, model_name, backend, device, texts):
    """Return L2-normalized text embeddings for ``texts`` in the image space.

    Shared by the tagger and the narrative-moment classifier so the SigLIP
    ``max_length=64`` padding rule (dynamic padding collapses similarities to
    noise) lives in exactly one place.
    """
    tokens = _tokenize(model_name, backend, texts)
    return _encode_tokens(model, backend, device, tokens, len(texts))


def _tensor_bytes(tensor):
    import torch

    return tensor.detach().cpu().contiguous().flatten().view(torch.uint8).numpy().tobytes()


def _vector_digest(vectors):
    header = repr((tuple(vectors.shape), str(vectors.dtype))).encode('utf-8')
    return hashlib.sha256(header + _tensor_bytes(vectors)).hexdigest()


def _weight_sum(value):
    """Sum of all bytes of a tensor as 64-bit integers, on its device.

    Integers, because the rounding of a float sum depends on the number of threads.
    64-bit, because torch first copies a tensor of narrower ones to that size. The last
    bytes are filled up with zeros to one more integer.
    """
    import torch

    data = value.detach().contiguous().flatten().view(torch.uint8)
    if data.storage_offset() % 8:   # part of a larger tensor: torch reads int64 at multiples of 8 only
        data = data.clone()
    words = len(data) // 8 * 8
    total = data[:words].view(torch.int64).sum()
    if words < len(data):   # rare, and these steps for every tensor double the time on a graphics card
        tail = data.new_zeros(8)
        tail[:len(data) - words] = data[words:]
        total = total + tail.view(torch.int64).sum()
    return total


def _vocabulary_key(model, model_name, backend, device, token_lists):
    """Digest of everything the text vectors of ``token_lists`` depend on.

    The tokens stand for the vocabulary, its order and the tokenizer, their shapes
    for what is encoded together. Every weight of the text side counts through one
    sum per tensor, so a checkpoint that differs in a single value is told apart.
    """
    import torch

    library = importlib.import_module('transformers' if backend == 'transformers' else 'open_clip')
    state = model.state_dict()
    digest = hashlib.sha256(repr((
        TEXT_VECTORS_REVISION, TEXT_ENCODE_BATCH, torch.__version__, library.__version__, backend, model_name,
        torch.device(device).type,
        [(name, tuple(value.shape), str(value.dtype)) for name, value in state.items()],
    )).encode('utf-8'))
    for tokens in token_lists:
        for name, value in (sorted(tokens.items()) if backend == 'transformers' else [('ids', tokens)]):
            digest.update(repr((name, tuple(value.shape))).encode('utf-8'))
            digest.update(_tensor_bytes(value))
    # Stacked: one read from the card, not one per tensor. `visual.` is CLIP's image side.
    sums = [_weight_sum(value) for name, value in state.items() if not name.startswith('visual.')]
    digest.update(_tensor_bytes(torch.stack(sums)))
    return digest.hexdigest()


# Read by the image side only, and downloaded after the text side was used.
_IMAGE_SIDE_FILES = ('preprocessor_config.json', 'processor_config.json')
_WEIGHT_FILES = ('.safetensors', '.bin')


def _model_files(model_name):
    """(name, real path, size, time) of a Hugging Face model's files on this computer, or None."""
    from transformers.utils import cached_file

    try:
        folder = Path(cached_file(model_name, 'config.json', local_files_only=True)).parent
        files = []
        for path in sorted(folder.iterdir()):
            if path.is_file() and path.name not in _IMAGE_SIDE_FILES:
                real = path.resolve()  # the cache links to files named after their content
                stat = real.stat()
                files.append((path.name, str(real), stat.st_size, stat.st_mtime_ns))
    except OSError:  # also what cached_file raises for a model it does not find
        return None
    return files if any(name.endswith(_WEIGHT_FILES) for name, *_ in files) else None


def _files_key(model_name, backend, device, text_lists):
    """``_vocabulary_key`` without the model: its files on disk stand for its weights and tokenizer.

    None when they cannot be found, and for CLIP: open_clip does not say which file it loads.
    """
    files = _model_files(model_name) if backend == 'transformers' else None
    if files is None:
        return None
    import tokenizers
    import torch
    import transformers

    return hashlib.sha256(repr((
        TEXT_VECTORS_REVISION, torch.__version__, transformers.__version__, tokenizers.__version__, model_name,
        torch.device(device).type, files, [list(texts) for texts in text_lists],
    )).encode('utf-8')).hexdigest()


def _vectors_path(name, model_name, backend):
    slug = ''.join(c if c.isalnum() else '_' for c in f'{backend}_{model_name}')
    return pretrained_model_path(f'{name}_vectors_{slug}.pt')


def _read_vectors(path, key, rows, device):
    """The vectors stored for ``key``, or None when there is nothing usable."""
    import torch

    try:
        stored = torch.load(path, map_location=device, weights_only=True)
        if stored['key'] != key:
            return None
        vectors = stored['vectors']
        if (vectors.ndim == 2 and len(vectors) == rows and vectors.is_floating_point()
                and _vector_digest(vectors) == stored['sha256']):
            return vectors
        logger.warning("Ignoring the damaged text vector cache %s", path)
    except FileNotFoundError:
        pass
    except Exception as e:
        note_error(e)
        logger.warning("Ignoring the unreadable text vector cache %s: %s", path, e)
    return None


def _write_vectors(path, key, vectors):
    import torch

    # Not tempfile.mkstemp: on Windows it can retry almost forever in a folder
    # that may not be written.
    temp_path = f'{path}.{os.getpid()}.tmp'
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        stored = vectors.cpu()
        with open(temp_path, 'wb') as out:
            torch.save({'key': key, 'vectors': stored, 'sha256': _vector_digest(stored)}, out)
        replace_file(temp_path, path, cache=True)
    except Exception as e:
        note_error(e)
        logger.debug("Text vector cache not written to %s: %s", path, e)
        try:
            os.remove(temp_path)
        except OSError:
            pass  # never created, or held by another program


def _keeps_vectors(device):
    import torch

    return torch.device(device).type in ('cpu', 'cuda')


def stored_vocabulary(model_name, backend, device, name, text_lists):
    """What ``encode_vocabulary`` returns on ``device``, on the CPU and without the model.

    None when it is not on disk or cannot be told to be current: the model must encode it.
    """
    key = _files_key(model_name, backend, device, text_lists) if _keeps_vectors(device) else None
    if key is None:
        return None
    rows = [len(texts) for texts in text_lists]
    vectors = _read_vectors(_vectors_path(name, model_name, backend), key, sum(rows), 'cpu')
    return None if vectors is None else vectors.split(rows)


def encode_vocabulary(model, model_name, backend, device, name, text_lists):
    """``encode_text_prompts`` of each of ``text_lists``, kept on disk between runs.

    Encoding a few hundred prompts takes CLIP ViT-L-14 about 14 s on a 6-core
    CPU, in every scan. One file per vocabulary (``name``) and model, replaced
    when its key changes: that of the model's files if they are found, so that
    ``stored_vocabulary`` can use it, else that of its weights. Each list is encoded
    by itself, because the last digits of a vector depend on what is encoded with it.
    A cache that cannot be read or written only costs the encode. CPU and CUDA only:
    nobody has tried it on Apple MPS.
    """
    import torch

    if not isinstance(model, torch.nn.Module) or not _keeps_vectors(device):
        return (encode_text_prompts(model, model_name, backend, device, texts) for texts in text_lists)

    rows = [len(texts) for texts in text_lists]
    token_lists = [_tokenize(model_name, backend, texts) for texts in text_lists]

    def encode():
        return torch.cat([_encode_tokens(model, backend, device, tokens, count)
                          for tokens, count in zip(token_lists, rows)])

    try:
        key = (_files_key(model_name, backend, device, text_lists)
               or _vocabulary_key(model, model_name, backend, device, token_lists))
        path = _vectors_path(name, model_name, backend)
    except Exception as e:
        note_error(e)
        logger.warning("Text vector cache not used: %s", e)
        return encode().split(rows)

    vectors = _read_vectors(path, key, sum(rows), device)
    if vectors is None:
        vectors = encode()
        _write_vectors(path, key, vectors)
    return vectors.split(rows)


def _vocabulary_prompts(tag_vocabulary):
    """``(tag of each prompt, prompts)`` of a tag vocabulary: a tag has one prompt per description."""
    pairs = [(tag, f"a photo of {desc}") for tag, descriptions in tag_vocabulary.items() for desc in descriptions]
    return [tag for tag, _ in pairs], [text for _, text in pairs]


class VisionTagSorter:
    """Sorts the tags a vision model wrote for a photo by how well they fit it, best first.

    How well a tag fits is the similarity of the photo's stored vector and the text vector of
    the tag, the best one for a tag with several prompts. Words outside the vocabulary come
    last, in the order they were written. No tag is added or dropped.
    """

    def __init__(self, prompt_tags, text_vectors):
        self._prompt_tags = prompt_tags
        self._vectors = np.asarray(text_vectors, dtype=np.float32)
        self._warned = False

    def sort(self, tags_str, embedding_bytes):
        """The ``photos.tags`` and ``photos.tag_model`` to store for a photo.

        Without a vector of this model the tags stay as they are and the model is None.
        """
        if not tags_str:
            return tags_str, None
        embedding = bytes_to_embedding(embedding_bytes, self._vectors.shape[1])
        if embedding is None:
            if not self._warned:
                self._warned = True
                logger.warning(
                    "Photos without a stored vector of the current embedding model keep their tags in the "
                    "order of the vision model, and all of them decide the category. --recompute-embeddings "
                    "makes the vectors, --tag-untagged then sorts the tags.")
            return tags_str, None
        fit: dict[str, float] = {}
        for tag, similarity in zip(self._prompt_tags, (self._vectors @ embedding).tolist()):
            fit[tag] = max(similarity, fit.get(tag, similarity))
        tags = sorted(string_to_tags(tags_str), key=lambda tag: fit.get(tag, -np.inf), reverse=True)
        return tags_to_string(tags), SORTED_VISION_TAGS


def build_vision_tag_sorter(config, model_manager):
    """The active profile's ``VisionTagSorter``, or None when its tags cannot be sorted.

    Only SigLIP 2 sorts. Its text half is loaded only when the vectors of the tags are not on
    disk, and is gone from memory again on return: call this before another model is loaded.
    """
    clip_config = config.get_clip_config()
    backend, model_name = clip_config.get('backend'), clip_config.get('model_name')
    if backend != 'transformers':
        return None
    prompt_tags, texts = _vocabulary_prompts(config.get_tag_vocabulary())
    if not texts:
        return None
    sorter = None
    encoder = None
    try:
        vectors = stored_vocabulary(model_name, backend, model_manager.device, 'tag', [texts])
        if vectors is None:
            encoder = model_manager.load_text_encoder()
            if not encoder:
                raise RuntimeError("the text encoder did not load")
            vectors = encode_vocabulary(
                encoder['model'], model_name, backend, model_manager.device, 'tag', [texts])
        [matrix] = vectors
        sorter = VisionTagSorter(prompt_tags, matrix.float().cpu().numpy())
        del matrix, vectors
    except Exception as e:
        note_error(e)
        logger.warning("The tags of the vision model keep their order and all of them decide the category, "
                       "because SigLIP 2 could not sort them: %s", e)
    if encoder:
        del encoder  # or this reference would keep it alive past the unload
        model_manager.unload_model(model_manager.text_encoder_name)
    return sorter


class CLIPTagger:
    """
    Generates semantic tags for images using stored CLIP/SigLIP embeddings.
    Compares image embeddings against precomputed text embeddings for tag vocabulary.
    Tag vocabulary is loaded from config's weights.*.tags - no hardcoded defaults.
    """

    def __init__(self, clip_model=None, device='cuda', config=None, model_name=None,
                 backend='open_clip'):
        """
        Initialize the tagger.

        Args:
            clip_model: CLIP/SigLIP model instance
            device: torch device ('cuda' or 'cpu')
            config: ScoringConfig instance for loading vocabulary dynamically
            model_name: Model name for tokenizer (e.g. 'ViT-L-14', 'google/siglip2-...')
            backend: 'open_clip' or 'transformers'
        """
        self.model = clip_model
        self.device = device
        self.config = config
        self.model_name = model_name
        self.backend = backend
        self.text_embeddings = None
        self.tag_names = None
        # Rows whose stored embedding came from a different image tower. Counted
        # rather than logged per photo: a library can hold thousands of them.
        self.skipped_dim_mismatch = 0

        # Load vocabulary from config
        self._load_vocabulary()

        if clip_model is not None:
            self._precompute_text_embeddings()

    def _load_vocabulary(self):
        """Load tag vocabulary from config."""
        if self.config:
            self.tag_vocabulary = self.config.get_tag_vocabulary()
            self.art_tags = self.config.get_art_tags()
        else:
            # No config = empty vocabulary (will skip tagging)
            self.tag_vocabulary = {}
            self.art_tags = set()

    def _precompute_text_embeddings(self):
        """Precompute text embeddings for all tag vocabulary."""

        if self.model is None:
            return

        self.tag_names, all_texts = _vocabulary_prompts(self.tag_vocabulary)
        [self.text_embeddings] = encode_vocabulary(
            self.model, self.model_name, self.backend, self.device, 'tag', [all_texts])

    def get_tags_from_embedding(self, clip_embedding_bytes, threshold=0.25, max_tags=5):
        """
        Get tags from a stored CLIP embedding (bytes).

        Args:
            clip_embedding_bytes: CLIP embedding as bytes (768 or 1152 floats)
            threshold: Minimum similarity threshold for a tag (default: 0.25)
            max_tags: Maximum number of tags to return (default: 5)

        Returns:
            List of tag names sorted by relevance
        """
        if self.text_embeddings is None or clip_embedding_bytes is None:
            return []

        embedding = bytes_to_embedding(clip_embedding_bytes)

        # A library outlives the profile that filled it: switching vram_profile
        # swaps the image tower (CLIP 768 <-> SigLIP 1152) while rows written by
        # the previous one stay exactly as they were. This tagger's text tower
        # matches only the active profile, so a row from the other one cannot be
        # scored against it. Unguarded, that matmul raised a bare shape
        # RuntimeError that killed the caller's entire pass -- a scan's whole
        # post-processing tail, tagging through vec population -- rather than
        # skipping the one photo it could not tag. Checked before the tensor is
        # built, so a row being discarded never costs a device copy.
        expected_dim = self.text_embeddings.shape[-1]
        if len(embedding) != expected_dim:
            self.skipped_dim_mismatch += 1
            if self.skipped_dim_mismatch == 1:
                logger.warning(
                    "Skipping photos whose stored embedding is %d-dim: this tagger's text "
                    "tower is %d-dim. Re-embed them under the active profile "
                    "(--recompute-embeddings) to have them tagged.",
                    len(embedding), expected_dim)
            return []

        import torch

        # Convert bytes back to tensor, matching text_embeddings dtype
        image_features = torch.tensor(embedding).unsqueeze(0).to(self.device)
        image_features = image_features.to(self.text_embeddings.dtype)

        # Compute cosine similarity with all text embeddings
        with torch.no_grad():
            similarities = (image_features @ self.text_embeddings.T).squeeze(0)

        # Get best similarity for each unique tag
        tag_scores = {}
        for i, (tag_name, sim) in enumerate(zip(self.tag_names, similarities.cpu().numpy())):
            if tag_name not in tag_scores or sim > tag_scores[tag_name]:
                tag_scores[tag_name] = float(sim)

        # Filter by threshold and sort by score
        filtered_tags = [(tag, score) for tag, score in tag_scores.items() if score >= threshold]
        filtered_tags.sort(key=lambda x: x[1], reverse=True)

        # Return top N tag names
        return [tag for tag, _ in filtered_tags[:max_tags]]

    def get_tags_with_scores(self, clip_embedding_bytes, threshold=0.20):
        """
        Get tags with their similarity scores (for debugging/tuning).

        Args:
            clip_embedding_bytes: CLIP embedding as bytes
            threshold: Minimum similarity threshold

        Returns:
            Dict of tag -> score for tags above threshold
        """
        if self.text_embeddings is None or clip_embedding_bytes is None:
            return {}

        import torch

        embedding = bytes_to_embedding(clip_embedding_bytes)
        image_features = torch.tensor(embedding).unsqueeze(0).to(self.device)
        image_features = image_features.to(self.text_embeddings.dtype)

        with torch.no_grad():
            similarities = (image_features @ self.text_embeddings.T).squeeze(0)

        tag_scores = {}
        for i, (tag_name, sim) in enumerate(zip(self.tag_names, similarities.cpu().numpy())):
            if tag_name not in tag_scores or sim > tag_scores[tag_name]:
                tag_scores[tag_name] = float(sim)

        return {tag: round(score, 3) for tag, score in tag_scores.items() if score >= threshold}

    def is_artwork(self, clip_embedding_bytes, threshold=0.24):
        """
        Check if image contains artwork (painting/statue/sculpture/drawing/cartoon).

        Args:
            clip_embedding_bytes: CLIP embedding as bytes
            threshold: Minimum similarity threshold for art detection (default: 0.24)

        Returns:
            True if any art-related tag is detected above threshold
        """
        tags = self.get_tags_from_embedding(clip_embedding_bytes, threshold=threshold, max_tags=10)
        return bool(set(tags) & self.art_tags)
