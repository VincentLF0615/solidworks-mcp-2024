"""Validated, sequential execution of ordinary MCP tool calls.

A plan is data, not code: each step names a registered tool and supplies JSON
arguments. Unknown tools, unknown arguments and missing required arguments are
rejected before SolidWorks is touched. There is deliberately no eval, exec,
macro or arbitrary-Python step.
"""

from __future__ import annotations

import inspect
from typing import Callable


class PlanError(ValueError):
    pass


def validate_plan(plan: list[dict], registry: dict[str, Callable], max_steps: int = 100) -> list[dict]:
    if not isinstance(plan, list) or not plan:
        raise PlanError("plan must be a non-empty list of {tool, args} steps.")
    if len(plan) > max_steps:
        raise PlanError(f"plan has {len(plan)} steps; the maximum is {max_steps}.")
    normalized = []
    for index, step in enumerate(plan, 1):
        if not isinstance(step, dict):
            raise PlanError(f"step {index} must be an object.")
        name = step.get("tool")
        if not isinstance(name, str) or name not in registry:
            raise PlanError(f"step {index}: unknown tool {name!r}. Allowed: {', '.join(sorted(registry))}.")
        args = step.get("args", {})
        if not isinstance(args, dict):
            raise PlanError(f"step {index}: args must be an object.")
        try:
            inspect.signature(registry[name]).bind(**args)
        except TypeError as exc:
            raise PlanError(f"step {index} ({name}): {exc}") from exc
        normalized.append({"tool": name, "args": args})
    return normalized


async def execute_plan(plan: list[dict], registry: dict[str, Callable], *,
                       stop_on_error: bool = True, dry_run: bool = False,
                       max_steps: int = 100) -> dict:
    steps = validate_plan(plan, registry, max_steps=max_steps)
    if dry_run:
        return {"ok": True, "dry_run": True, "count": len(steps), "steps": steps}
    results = []
    for index, step in enumerate(steps, 1):
        try:
            result = await registry[step["tool"]](**step["args"])
        except Exception as exc:  # a tool failure is data for the plan report
            result = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
        results.append({"step": index, "tool": step["tool"], "result": result})
        if stop_on_error and isinstance(result, dict) and result.get("ok") is False:
            break
    return {
        "ok": all(isinstance(item["result"], dict) and item["result"].get("ok") is not False for item in results),
        "count": len(results),
        "results": results,
    }
