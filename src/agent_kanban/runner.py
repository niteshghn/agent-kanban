"""Background agent runner.

Single asyncio task drives a queue. Concurrency is bounded by a semaphore.
Stage execution is split into _execute_stage() (this task) and the post-stage
hook (Task 22).
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session, sessionmaker

from agent_kanban.agents.protocol import AgentAdapter
from agent_kanban.agents.registry import get_adapter
from agent_kanban.config import AgentKanbanConfig
from agent_kanban.events import emit_event
from agent_kanban.git_ops.github import GhError, gh_pr_create
from agent_kanban.git_ops.worktree import WorktreeManager
from agent_kanban.log_broker import LogBroker
from agent_kanban.models import StageRun, Task
from agent_kanban.prompts import build_prompt
from agent_kanban.state_machine import advance, next_stage_for
from agent_kanban.verdict import StageVerdict

log = logging.getLogger(__name__)


@dataclass
class _QueuedStage:
    task_id: str
    stage: str
    retry_notes: str | None


class RunnerService:
    def __init__(
        self,
        *,
        session_factory: sessionmaker[Session],
        config: AgentKanbanConfig,
        worktree_manager: WorktreeManager,
        log_broker: LogBroker,
        adapter_factory=get_adapter,
    ) -> None:
        self._sf = session_factory
        self._config = config
        self._wt = worktree_manager
        self._broker = log_broker
        self._adapter_factory = adapter_factory
        self._queue: asyncio.Queue[_QueuedStage] = asyncio.Queue()
        self._sem = asyncio.Semaphore(config.concurrency.max_parallel_stage_runs)
        self._in_flight = 0
        self._loop_task: asyncio.Task | None = None
        self._post_stage_hook = self._post_stage  # always wired

    @property
    def queue_depth(self) -> int:
        return self._queue.qsize()

    @property
    def in_flight(self) -> int:
        return self._in_flight

    async def enqueue(self, task_id: str, stage: str, retry_notes: str | None = None) -> None:
        await self._queue.put(_QueuedStage(task_id, stage, retry_notes))

    async def run_forever(self) -> None:
        while True:
            item = await self._queue.get()
            asyncio.create_task(self._run_one(item))

    async def _run_one(self, item: _QueuedStage) -> None:
        async with self._sem:
            self._in_flight += 1
            try:
                await self._execute_stage(item)
            except Exception:
                log.exception("stage execution crashed for %s", item)
            finally:
                self._in_flight -= 1

    async def _execute_stage(self, item: _QueuedStage) -> None:
        # 1. Load task and ensure worktree
        try:
            with self._sf() as s:
                task = s.get(Task, item.task_id)
                if not task:
                    log.warning("task %s missing", item.task_id)
                    return
                agent_name = self._agent_for(task, item.stage)
                adapter = self._adapter_factory(agent_name, self._config.agents)
                await self._ensure_worktree(s, task)

                prior = self._gather_prior(s, task, item.stage)
                prompt = build_prompt(
                    stage=item.stage,
                    task={
                        "title": task.title,
                        "description": task.description,
                        "worktree_path": task.worktree_path,
                        "base_branch": task.base_branch,
                    },
                    prior_runs=prior,
                    retry_notes=item.retry_notes,
                )

                log_path = self._log_path()
                run = StageRun(
                    task_id=task.id,
                    stage=item.stage,
                    agent=agent_name,
                    status="running",
                    prompt=prompt,
                    log_path=str(log_path),
                    started_at=datetime.utcnow(),
                )
                s.add(run)
                s.flush()
                run_id = run.id
                emit_event(
                    s,
                    kind="stage.started",
                    task_id=task.id,
                    payload={
                        "stage": item.stage,
                        "agent": agent_name,
                        "run_id": run_id,
                    },
                )
                s.commit()
                wt_path = Path(task.worktree_path)
        except Exception as e:
            self._mark_setup_failed(item, e)
            return

        # 2. Spawn subprocess and stream output
        verdict, exit_code, stdout = await self._spawn(adapter, prompt, wt_path, run_id, log_path)

        # 3. Persist verdict + commit_sha + finalize broker
        with self._sf() as s:
            run = s.get(StageRun, run_id)
            run.status = verdict.status
            run.verdict_summary = verdict.summary
            run.exit_code = exit_code
            run.tokens_in = verdict.tokens_in
            run.tokens_out = verdict.tokens_out
            run.cost_usd = verdict.cost_usd
            run.finished_at = datetime.utcnow()
            try:
                run.commit_sha = self._wt.head_sha(wt_path)
            except Exception:
                run.commit_sha = None
            emit_event(
                s,
                kind=f"stage.{verdict.status}",
                task_id=run.task_id,
                payload={
                    "stage": run.stage,
                    "summary": verdict.summary,
                    "run_id": run.id,
                },
            )
            s.commit()
        self._broker.finalize(run_id)

        # 4. Post-stage actions (state transition, PR open) — wired in Task 22
        if self._post_stage_hook is not None:
            await self._post_stage_hook(run_id)

    async def _post_stage(self, run_id: int) -> None:
        next_enqueue: tuple[str, str] | None = None
        with self._sf() as s:
            run = s.get(StageRun, run_id)
            task = run.task
            if run.status == "passed":
                if run.stage in ("code", "review"):
                    task.state = advance(task.state, "passed")
                    emit_event(s, kind="task.advanced", task_id=task.id, payload={"to": task.state})
                    next_enqueue = (task.id, next_stage_for(run.stage))
                elif run.stage == "test":
                    # Push branch + open PR
                    try:
                        await asyncio.to_thread(
                            self._wt.push_branch,
                            worktree_path=Path(task.worktree_path),
                        )
                        pr_url = await asyncio.to_thread(
                            gh_pr_create,
                            cwd=Path(task.worktree_path),
                            base=task.base_branch,
                            head=task.branch_name,
                            title=task.title,
                            body=self._build_pr_body(task),
                        )
                        task.pr_url = pr_url
                        task.pr_number = self._extract_pr_number(pr_url)
                        task.state = advance(task.state, "passed")  # → READY_TO_SHIP
                        emit_event(s, kind="pr.opened", task_id=task.id, payload={"url": pr_url})
                    except (GhError, Exception) as e:
                        task.needs_attention = True
                        task.attention_reason = f"PR open failed: {e}"
                        emit_event(
                            s,
                            kind="task.needs_attention",
                            task_id=task.id,
                            payload={"reason": task.attention_reason},
                        )
            else:  # failed | inconclusive
                task.needs_attention = True
                task.attention_reason = f"{run.stage} {run.status}: {run.verdict_summary}"
                emit_event(
                    s,
                    kind="task.needs_attention",
                    task_id=task.id,
                    payload={"reason": task.attention_reason},
                )
            s.commit()
        if next_enqueue is not None:
            await self.enqueue(*next_enqueue)

    def _mark_setup_failed(self, item: _QueuedStage, err: BaseException) -> None:
        # Pre-row-creation failures must not silently abandon the task.
        log.exception("stage setup failed for task %s stage %s", item.task_id, item.stage)
        with self._sf() as s:
            task = s.get(Task, item.task_id)
            if task is None:
                return
            task.needs_attention = True
            task.attention_reason = f"{item.stage} setup failed: {err}"
            emit_event(
                s,
                kind="task.needs_attention",
                task_id=task.id,
                payload={"reason": task.attention_reason},
            )
            s.commit()

    def _build_pr_body(self, task: Task) -> str:
        lines = [task.description or "", "", "Stage runs:"]
        for r in task.stage_runs:
            lines.append(f"- {r.stage} [{r.status}] {r.verdict_summary or ''}")
        return "\n".join(lines)

    @staticmethod
    def _extract_pr_number(pr_url: str) -> int | None:
        try:
            return int(pr_url.rstrip("/").rsplit("/", 1)[-1])
        except ValueError:
            return None

    # ---- helpers ----

    def _agent_for(self, task: Task, stage: str) -> str:
        return {
            "code": task.code_agent,
            "review": task.review_agent,
            "test": task.test_agent,
        }[stage]

    async def _ensure_worktree(self, session: Session, task: Task) -> None:
        wt = Path(task.worktree_path)
        if wt.exists():
            return
        repo = task.repo
        await asyncio.to_thread(
            self._wt.create,
            repo_path=Path(repo.path),
            repo_name=repo.name,
            task_id=task.id,
            base_branch=task.base_branch,
        )

    def _gather_prior(self, session: Session, task: Task, stage: str) -> dict[str, dict[str, Any]]:
        if stage == "code":
            return {}
        runs = sorted(task.stage_runs, key=lambda r: r.id)
        latest_passed = {}
        for r in runs:
            if r.status == "passed":
                latest_passed[r.stage] = r
        out: dict[str, dict[str, Any]] = {}
        if "code" in latest_passed:
            c = latest_passed["code"]
            out["code"] = {
                "verdict_summary": c.verdict_summary or "",
                "commit_sha": c.commit_sha or "",
                "files_changed": self._wt.files_changed(
                    worktree_path=Path(task.worktree_path),
                    base_branch=task.base_branch,
                )
                if c.commit_sha
                else [],
            }
        if stage == "test" and "review" in latest_passed:
            r = latest_passed["review"]
            out["review"] = {"verdict_summary": r.verdict_summary or ""}
        return out

    def _log_path(self) -> Path:
        ts = datetime.utcnow().strftime("%Y%m%dT%H%M%S%f")
        d = Path(self._config.runtime.log_dir)
        d.mkdir(parents=True, exist_ok=True)
        return d / f"run-{ts}.log"

    async def _spawn(
        self,
        adapter: AgentAdapter,
        prompt: str,
        cwd: Path,
        run_id: int,
        log_path: Path,
    ) -> tuple[StageVerdict, int, str]:
        argv = adapter.build_command(prompt, cwd)
        proc = await asyncio.create_subprocess_exec(
            *argv,
            cwd=str(cwd),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        chunks: list[str] = []
        with log_path.open("w") as logfile:
            assert proc.stdout is not None
            async for raw in proc.stdout:
                line = raw.decode("utf-8", errors="replace").rstrip("\n")
                logfile.write(line + "\n")
                logfile.flush()
                chunks.append(line)
                self._broker.publish(run_id, line)
        exit_code = await proc.wait()
        stdout = "\n".join(chunks)
        verdict = adapter.parse_verdict(stdout, exit_code)
        return verdict, exit_code, stdout

    async def shutdown(self) -> None:
        if self._loop_task is not None:
            self._loop_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._loop_task
