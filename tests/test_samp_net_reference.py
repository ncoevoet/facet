"""SAMP-Net gives the numbers of the authors' code: its weights only mean something with that network.

``fixtures/samp_net_reference.json`` holds what the code published with the weights
(github.com/bcmi/Image-Composition-Assessment-Dataset-CADB, SAMPNet/) returns for the made-up
parameters, inputs and picture below. It needs no download.
"""

import json
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

torch = pytest.importorskip("torch")

from models.composition_patterns import COMPOSITION_PATTERNS  # noqa: E402
from models.samp_net import SAMPNet, SAMPNetScorer, SAMPPModule  # noqa: E402
from utils.composition_input import spectral_saliency  # noqa: E402

REFERENCE = json.loads((Path(__file__).parent / 'fixtures' / 'samp_net_reference.json').read_text())


def _fill(module):
    rng = np.random.RandomState(0)
    with torch.no_grad():
        for name, values in sorted(module.named_parameters()):
            if not name.startswith('backbone'):
                values.copy_(torch.from_numpy(
                    rng.standard_normal(tuple(values.shape)) * 2 / np.sqrt(values[0].numel())))
    return module.eval()


def _inputs(channels, size):
    rng = np.random.RandomState(1)
    return (torch.from_numpy(rng.uniform(size=(2, channels, 7, 7))).float(),
            torch.from_numpy(rng.uniform(size=(2, 1, size, size))).float())


def _picture(width, height):
    y, x = np.mgrid[0:height, 0:width] / max(width, height)
    red = 128 + 100 * np.sin(9 * x) * np.cos(7 * y)
    green = np.where((x - .6) ** 2 + (y - .3) ** 2 < .02, 240, 60)
    return Image.fromarray(np.stack([red, green, 200 * x], 2).astype(np.uint8))


@pytest.fixture(scope='module')
def network():
    return _fill(SAMPNet())


@pytest.fixture(scope='module')
def weights(network, tmp_path_factory):
    """The network's weights as a file (183 MB), written once."""
    path = tmp_path_factory.mktemp('samp_net') / 'samp_net.pth'
    torch.save(network.state_dict(), path)
    return str(path)


@pytest.mark.parametrize('index', range(8), ids=COMPOSITION_PATTERNS)
def test_each_pattern_pools_the_regions_the_weights_were_trained_on(index):
    module = _fill(SAMPPModule(4, 3))
    features, saliency = _inputs(4, 56)
    only_this_one = (200.0 * torch.eye(8)[index]).expand(2, 8)
    with torch.no_grad():
        pooled = module(features, saliency, only_this_one)
    torch.testing.assert_close(pooled, torch.tensor(REFERENCE['patterns'][index]), rtol=1e-4, atol=1e-5)


def test_the_score_shares_go_through_the_attention_fusion(network):
    features, saliency = _inputs(512, 224)
    with torch.no_grad():
        weights, shares = network.rate(features, saliency)
    torch.testing.assert_close(weights, torch.tensor(REFERENCE['weights']), rtol=1e-4, atol=1e-5)
    torch.testing.assert_close(shares, torch.tensor(REFERENCE['shares']), rtol=1e-4, atol=1e-5)


def test_the_saliency_map_is_the_spectral_one_of_the_training():
    ours = spectral_saliency(_picture(1024, 683))
    assert ours.shape == (224, 224) and ours.dtype == np.float32
    assert ours.min() == 0 and ours.max() <= 1
    assert np.abs(ours[7::30, 7::30] - np.array(REFERENCE['saliency'])).max() < 0.05


def test_a_photo_and_its_thumbnail_get_the_same_saliency_map():
    full = _picture(3000, 2000)
    thumbnail = full.resize((640, 427), Image.Resampling.LANCZOS)
    assert np.abs(spectral_saliency(full) - spectral_saliency(thumbnail)).mean() < 0.05


@pytest.mark.parametrize('size', [(1, 1), (30, 2000), (90, 60)])
def test_a_small_flat_or_narrow_picture_has_a_finite_map(size):
    assert np.isfinite(spectral_saliency(Image.new('RGB', size, (90, 90, 90)))).all()


def test_a_batch_scores_like_single_pictures(weights):
    scorer = SAMPNetScorer(model_path=weights, device='cpu')
    pictures = [_picture(300, 200), _picture(200, 300)]
    bgr = np.asarray(pictures[1])[:, :, ::-1].copy()

    batch = scorer.score_batch(pictures)

    assert batch == [scorer.score(pictures[0]), scorer.score(bgr)]
    assert all(0 <= one['comp_score'] <= 10 and one['pattern'] in COMPOSITION_PATTERNS for one in batch)


@pytest.mark.parametrize('shares, score', [([1, 0, 0, 0, 0], 0.0), ([.1, .2, .3, .4, 0], 5.0),
                                           ([0, 0, 0, 0, 1], 10.0)])
def test_the_mean_rating_and_the_strongest_pattern_are_stored(weights, shares, score):
    """The five shares are those of the ratings 1 to 5; the score runs from 0 to 10."""
    scorer = SAMPNetScorer(model_path=weights, device='cpu')
    pattern_weights = torch.tensor([[-1., 0, 2, 1, 0, 0, 0, 1.9]])
    scorer.model = lambda tensors, maps: (pattern_weights, torch.tensor([shares], dtype=torch.float32))
    assert scorer.score(_picture(90, 60)) == {'comp_score': score, 'pattern': COMPOSITION_PATTERNS[2]}


def test_weights_of_another_network_are_refused(tmp_path):
    """A partly fitting checkpoint would score with untrained layers."""
    state = SAMPNet().state_dict()
    del state['alpha_predict_layer.0.weight']
    torch.save(state, tmp_path / 'samp_net.pth')
    with pytest.raises(RuntimeError, match='could not be loaded'):
        SAMPNetScorer(model_path=str(tmp_path / 'samp_net.pth'), device='cpu')


@pytest.mark.skipif(not torch.backends.mps.is_available(), reason="requires an Apple Metal device")
def test_metal_gives_the_cpu_numbers(network):
    features, saliency = _inputs(512, 224)
    with torch.no_grad():
        expected = network.rate(features, saliency)
        got = SAMPNet().eval()
        got.load_state_dict(network.state_dict())
        got = got.to('mps').rate(features.to('mps'), saliency)
    for ours, cpu in zip(got, expected):
        torch.testing.assert_close(ours.cpu(), cpu, rtol=1e-4, atol=1e-5)
