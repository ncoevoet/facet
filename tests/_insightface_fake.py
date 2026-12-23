"""A fake ``insightface`` package for tests that run without it."""
import sys
import types


def install_fake_insightface(monkeypatch, face_analysis, get_model=None):
    """Install ``face_analysis`` as ``insightface.app.FaceAnalysis``; returns the module it is defined in.

    ``utils.fast_load.open_face_pack`` looks up InsightFace's file opener in that module, as
    ``model_zoo.get_model``.
    """
    module = types.ModuleType('insightface.app.face_analysis')
    module.model_zoo = types.ModuleType('insightface.model_zoo.model_zoo')
    module.model_zoo.get_model = get_model
    app = types.ModuleType('insightface.app')
    module.FaceAnalysis = app.FaceAnalysis = face_analysis
    monkeypatch.setattr(face_analysis, '__module__', module.__name__)
    for fake in (types.ModuleType('insightface'), app, module):
        monkeypatch.setitem(sys.modules, fake.__name__, fake)
    return module
