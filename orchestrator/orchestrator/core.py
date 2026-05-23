"""OrchestratorAgent: decomposes user requests, dispatches waves, synthesizes results."""

from __future__ import annotations

import asyncio
import logging
import uuid
from typing import Any

from shared.tracing import get_tracer

from .dag import topological_waves
from .planner import Planner
from .supervisor import Supervisor, StepResult, SupervisorEscalation
from .synthesizer import Synthesizer

__all__ = ["OrchestratorAgent"]

logger = logging.getLogger(__name__)
_tracer = get_tracer("orchestrator.core")


class OrchestratorAgent:
    """Decomposes a user request into a DAG, dispatches waves, and synthesizes results."""

    def __init__(
        self,
        planner: Planner,
        supervisor: Supervisor,
        synthesizer: Synthesizer,
    ) -> None:
        self.planner = planner
        self.supervisor = supervisor
        self.synthesizer = synthesizer

    async def execute(self, user_request: str, session_id: str = "") -> str:
        """Run the full orchestration pipeline and return the final answer.

        1. Decompose request into DAG via Planner.
        2. Compute topological waves.
        3. Execute each wave concurrently via Supervisor.
        4. Pass all results to Synthesizer.
        """
        if not session_id:
            session_id = str(uuid.uuid4())

        with _tracer.start_as_current_span(
            "orchestrator.execute",
            attributes={"session_id": session_id},
        ) as span:
            with _tracer.start_as_current_span("orchestrator.plan"):
                plan = await self.planner.decompose(user_request)
                logger.info("Plan has %d steps for session %s", len(plan), session_id)
                span.set_attribute("plan.steps", len(plan))

            waves = topological_waves(plan)
            logger.info("Plan split into %d wave(s)", len(waves))

            context: dict[str, Any] = {
                "session_id": session_id,
                "results": {},
            }
            all_results: list[dict[str, Any]] = []

            for wave_index, wave in enumerate(waves):
                with _tracer.start_as_current_span(
                    "orchestrator.wave",
                    attributes={"wave": wave_index, "steps": len(wave)},
                ):
                    wave_results = await self._execute_wave(wave, context)

                for result in wave_results:
                    context["results"][result.step_id] = result.output
                    all_results.append(
                        {
                            "step_id": result.step_id,
                            "agent": result.agent,
                            "output": result.output,
                            "success": result.success,
                            "error": result.error,
                            "tool_calls": result.tool_calls,
                        }
                    )

            with _tracer.start_as_current_span("orchestrator.synthesize"):
                final_answer = await self.synthesizer.merge(user_request, all_results)

        return final_answer

    async def _execute_wave(
        self, wave: list[dict[str, Any]], context: dict[str, Any]
    ) -> list[StepResult]:
        """Execute all steps in a wave concurrently; collect results including failures."""
        tasks = [self.supervisor.dispatch(step, context) for step in wave]
        raw = await asyncio.gather(*tasks, return_exceptions=True)

        results: list[StepResult] = []
        for step, outcome in zip(wave, raw):
            if isinstance(outcome, SupervisorEscalation):
                logger.error("Step '%s' escalated to DLQ: %s", step["id"], outcome)
                results.append(
                    StepResult(
                        step_id=step["id"],
                        agent=step["agent"],
                        output="",
                        success=False,
                        error=str(outcome),
                    )
                )
            elif isinstance(outcome, Exception):
                logger.exception("Step '%s' raised unexpected exception", step["id"])
                results.append(
                    StepResult(
                        step_id=step["id"],
                        agent=step["agent"],
                        output="",
                        success=False,
                        error=str(outcome),
                    )
                )
            else:
                results.append(outcome)

        return results
