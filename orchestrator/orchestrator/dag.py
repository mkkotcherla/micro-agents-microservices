"""Topological wave computation for agent task DAGs."""

from __future__ import annotations

from collections import deque

__all__ = ["topological_waves", "CyclicDependencyError"]


class CyclicDependencyError(Exception):
    """Raised when the task plan contains a circular dependency."""


def topological_waves(plan: list[dict]) -> list[list[dict]]:
    """Group plan steps into parallel execution waves using Kahn's algorithm.

    Each wave contains steps whose dependencies are all satisfied by previous waves.
    Steps within the same wave can execute concurrently.

    Args:
        plan: List of step dicts, each with 'id' (str) and 'deps' (list[str]).

    Returns:
        Ordered list of waves; each wave is a list of step dicts.

    Raises:
        CyclicDependencyError: if the plan contains a cycle.
    """
    step_by_id = {s["id"]: s for s in plan}
    in_degree: dict[str, int] = {s["id"]: 0 for s in plan}

    for step in plan:
        for dep in step.get("deps", []):
            if dep not in step_by_id:
                raise ValueError(f"Step '{step['id']}' depends on unknown step '{dep}'")
            in_degree[step["id"]] += 1

    queue: deque[str] = deque(sid for sid, deg in in_degree.items() if deg == 0)
    waves: list[list[dict]] = []
    processed = 0

    while queue:
        wave_ids = list(queue)
        queue.clear()
        waves.append([step_by_id[sid] for sid in wave_ids])
        processed += len(wave_ids)

        for step in plan:
            if step["id"] in wave_ids:
                for other in plan:
                    if step["id"] in other.get("deps", []):
                        in_degree[other["id"]] -= 1
                        if in_degree[other["id"]] == 0:
                            queue.append(other["id"])

    if processed != len(plan):
        raise CyclicDependencyError(
            f"Cycle detected in plan — only processed {processed} of {len(plan)} steps"
        )

    return waves
