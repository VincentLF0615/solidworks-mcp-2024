import asyncio

import pytest

from solidworks_mcp.planning import PlanError, execute_plan, validate_plan


async def one(value: int = 1):
    return {"ok": True, "value": value}


async def fails():
    return {"ok": False, "error": "no"}


def test_validate_rejects_unknown_tools_and_bad_arguments():
    registry = {"one": one}
    with pytest.raises(PlanError, match="unknown tool"):
        validate_plan([{"tool": "exec", "args": {}}], registry)
    with pytest.raises(PlanError, match="unexpected keyword"):
        validate_plan([{"tool": "one", "args": {"nope": 1}}], registry)
    with pytest.raises(PlanError, match="non-empty"):
        validate_plan([], registry)


def test_dry_run_does_not_execute():
    registry = {"one": one}
    result = asyncio.run(execute_plan([{"tool": "one", "args": {"value": 2}}], registry, dry_run=True))
    assert result["dry_run"] and result["steps"][0]["args"] == {"value": 2}


def test_execution_stops_on_first_failure():
    registry = {"one": one, "fails": fails}
    result = asyncio.run(execute_plan([
        {"tool": "one", "args": {"value": 2}},
        {"tool": "fails", "args": {}},
        {"tool": "one", "args": {"value": 3}},
    ], registry))
    assert result["ok"] is False and result["count"] == 2
    assert result["results"][0]["result"]["value"] == 2


@pytest.mark.solidworks
def test_execute_plan_builds_and_verifies_a_part(part):
    from solidworks_mcp import server

    part.close_part()  # do not keep the fixture's empty part loaded during the plan
    result = asyncio.run(server.execute_plan([
        {"tool": "new_part", "args": {}},
        {"tool": "add_box", "args": {"width_mm": 40, "height_mm": 20, "depth_mm": 10}},
        {"tool": "get_mass_properties", "args": {}},
    ]))
    assert result["ok"] and result["count"] == 3, result
    assert result["results"][-1]["result"]["mass_properties"]["volume_mm3"] == pytest.approx(8000)
