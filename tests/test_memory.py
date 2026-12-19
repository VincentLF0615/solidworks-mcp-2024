import pytest

from solidworks_mcp.errors import SolidWorksError
from solidworks_mcp.memory import MemoryGuard, MemorySnapshot


def test_commit_is_the_binding_constraint():
    snap = MemorySnapshot(total_mb=32000, available_mb=12000, commit_available_mb=3000)
    assert snap.free_mb == 3000
    assert snap.describe()["commit_available_mb"] == 3000


@pytest.mark.parametrize("operation", ["new_part", "insert_component", "check_motion", "make_drawing"])
def test_heavy_operation_is_refused_before_commit_runs_out(operation):
    guard = MemoryGuard(probe=lambda: MemorySnapshot(32000, 12000, commit_available_mb=3500),
                        min_free_mb=6144, critical_free_mb=4096)
    with pytest.raises(SolidWorksError, match="MEMORY_LOW"):
        guard.check(operation)
    guard.check("get_mass_properties")  # a read does not load more geometry


def test_status_reports_thresholds_and_low_state():
    guard = MemoryGuard(probe=lambda: MemorySnapshot(32000, 5000, commit_available_mb=5000),
                        min_free_mb=6144, critical_free_mb=4096)
    status = guard.status()
    assert status["low"] is True and status["critical"] is False
    assert status["thresholds"] == {"min_free_mb": 6144, "critical_free_mb": 4096}
