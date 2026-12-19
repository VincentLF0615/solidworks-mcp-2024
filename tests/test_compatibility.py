"""Offline regressions for SOLIDWORKS 2024 feature-tree and mate diagnostics."""

from types import SimpleNamespace

from solidworks_mcp import session as session_module
from solidworks_mcp.session import SolidWorksSession


class _Entity:
    def __init__(self, reference):
        self.Reference = reference


class _MateDetails:
    def __init__(self, entities):
        self.entities = entities

    def GetMateEntityCount(self):
        return len(self.entities)

    def MateEntity(self, index):
        return self.entities[index]


class _Mate:
    def __init__(self, code, entities, suppressed=False):
        self.code = code
        self.details = _MateDetails(entities)
        self.suppressed = suppressed

    def GetErrorCode2(self):
        return self.code, False

    def GetSpecificFeature2(self):
        return self.details

    def IsSuppressed(self):
        return self.suppressed


def _session(monkeypatch):
    monkeypatch.setattr(session_module.binding, "wrap", lambda obj, _cls: obj)
    session = SolidWorksSession()
    session._mod = SimpleNamespace(IMate2=object, IMateEntity2=object)
    return session


def test_native_mate_error_with_missing_reference_reports_the_gone_face(monkeypatch):
    session = _session(monkeypatch)
    trouble = session._mate_trouble(_Mate(51, [_Entity(None)]))
    assert trouble["code"] == 48 and "gone" in trouble["cause"]
    assert trouble["solidworks_code"] == 51


def test_native_mate_error_with_valid_references_keeps_the_native_code(monkeypatch):
    session = _session(monkeypatch)
    trouble = session._mate_trouble(_Mate(51, [_Entity(object())]))
    assert trouble["code"] == 51 and "solidworks_code" not in trouble


def test_suppressed_mate_with_missing_reference_is_not_accidentally_broken(monkeypatch):
    session = _session(monkeypatch)
    assert session._mate_trouble(_Mate(0, [_Entity(None)], suppressed=True)) is None


def test_non_reference_mate_error_with_valid_references_is_preserved(monkeypatch):
    session = _session(monkeypatch)
    trouble = session._mate_trouble(_Mate(46, [_Entity(object())]))
    assert trouble["code"] == 46 and "over-defined" in trouble["cause"]


class _Feature:
    def __init__(self, name, type_name):
        self.Name = name
        self.type_name = type_name

    def GetTypeName2(self):
        return self.type_name


def test_history_ignores_folders_but_keeps_imported_and_modelled_features(monkeypatch):
    session = SolidWorksSession()
    features = [
        _Feature("Tables", "ConfigTableFolder"),
        _Feature("Origin", "OriginProfileFeature"),
        _Feature("Tables", "ConfigTableFolder"),
        _Feature("block.step<1>", "MBimport"),
        _Feature("Sketch1", "ProfileFeature"),
        _Feature("Extrusion1", "Extrusion"),
        _Feature("Details", "DetailCabinet"),
    ]
    monkeypatch.setattr(session, "_require_part", lambda: None)
    monkeypatch.setattr(session, "_iter_features", lambda: iter(features))
    assert [feature.Name for feature in session._history()] == ["block.step<1>", "Sketch1", "Extrusion1"]
