import json

import pytest

from solidworks_mcp import backups
from solidworks_mcp.errors import SolidWorksError
from solidworks_mcp.session import SolidWorksSession


@pytest.mark.solidworks
def test_session_backup_and_restore(part, tmp_path):
    block = part.add_box(40, 20, 10)
    path = part.save_part(str(tmp_path / "backup_box.sldprt"))["path"]
    made = part.backup_current_document(label="acceptance")
    assert made["source"].lower() == path.lower() and made["label"] == "acceptance"
    part.set_dimension(block["dimensions"]["depth"], 25)
    assert part.get_mass_properties()["mass_properties"]["volume_mm3"] == pytest.approx(20000)
    part.close_part()
    restored = part.restore_backup(made["backup"], confirm=True)
    assert restored["restored"].lower() == path.lower()
    assert part.get_mass_properties()["mass_properties"]["volume_mm3"] == pytest.approx(8000)


def test_backup_round_trip_and_metadata(tmp_path):
    source = tmp_path / "part.sldprt"
    source.write_bytes(b"original")
    made = backups.create_backup(str(source), label="before edit")
    assert made["ok"] and made["source"] == str(source)
    assert open(made["backup"], "rb").read() == b"original"
    source.write_bytes(b"changed")
    listed = backups.list_backups(str(source))
    assert listed["count"] == 1 and listed["backups"][0]["label"] == "before edit"
    with pytest.raises(SolidWorksError, match="confirm=true"):
        backups.restore_backup(made["backup"])
    restored = backups.restore_backup(made["backup"], confirm=True)
    assert restored["restored"] == str(source)
    assert source.read_bytes() == b"original"


def test_session_restore_requires_confirmation_before_closing(tmp_path, monkeypatch):
    source = tmp_path / "part.sldprt"
    source.write_bytes(b"original")
    made = backups.create_backup(str(source))

    class Model:
        def GetPathName(self):
            return str(source)

        def GetSaveFlag(self):
            return False

    session = SolidWorksSession()
    session._model = Model()
    closed = []
    monkeypatch.setattr(session, "close_part", lambda: closed.append(True))
    with pytest.raises(SolidWorksError, match="confirm=true"):
        session.restore_backup(made["backup"])
    assert closed == []


def test_restore_refuses_a_non_backup(tmp_path):
    with pytest.raises(SolidWorksError, match="Not a SolidWorks MCP backup"):
        backups.restore_backup(str(tmp_path / "part.sldprt"), confirm=True)
