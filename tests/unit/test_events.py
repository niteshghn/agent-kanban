import json

from agent_kanban.events import emit_event
from agent_kanban.models import Event, Repo, Task


def _seed_task(session) -> Task:
    repo = Repo(name="r", path="/", default_base_branch="main", github_remote="o/r")
    session.add(repo)
    session.flush()
    task = Task(
        id="01H",
        title="t",
        description="",
        repo_id=repo.id,
        base_branch="main",
        branch_name="agent/01H",
        worktree_path="/tmp/01H",
        code_agent="claude",
        review_agent="codex",
        test_agent="claude",
        state="TODO",
    )
    session.add(task)
    session.flush()
    return task


def test_emit_writes_event_with_json_payload(session):
    task = _seed_task(session)
    emit_event(session, kind="task.created", task_id=task.id, payload={"who": "user"})
    session.flush()
    rows = session.query(Event).all()
    assert len(rows) == 1
    assert rows[0].kind == "task.created"
    assert json.loads(rows[0].payload_json) == {"who": "user"}


def test_emit_without_task(session):
    emit_event(session, kind="system.startup", payload={"version": "0.1.0"})
    session.flush()
    rows = session.query(Event).all()
    assert rows[0].task_id is None
