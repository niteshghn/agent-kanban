from unittest.mock import patch

from agent_kanban.models import Task


def _make_repo(client) -> int:
    with patch("agent_kanban.api.repos._validate_repo", return_value=("main", "o/r")):
        r = client.post("/repos", json={"name": "mb", "path": "/tmp/mb"})
    return r.json()["id"]


def test_create_task_starts_in_progress_and_enqueues(client, fake_runner):
    repo_id = _make_repo(client)
    r = client.post("/tasks", json={"title": "do thing", "repo_id": repo_id})
    assert r.status_code == 201
    body = r.json()
    assert body["state"] == "IN_PROGRESS"
    assert body["base_branch"] == "main"
    assert body["branch_name"].startswith("agent/")
    assert body["code_agent"] == "claude"
    assert fake_runner.enqueued == [(body["id"], "code")]


def test_create_task_unknown_repo_400(client):
    r = client.post("/tasks", json={"title": "x", "repo_id": 999})
    assert r.status_code == 400


def test_create_task_with_per_task_agent_overrides(client, fake_runner):
    repo_id = _make_repo(client)
    r = client.post(
        "/tasks",
        json={
            "title": "x",
            "repo_id": repo_id,
            "code_agent": "codex",
            "review_agent": "claude",
            "test_agent": "opencode",
        },
    )
    body = r.json()
    assert body["code_agent"] == "codex"
    assert body["review_agent"] == "claude"
    assert body["test_agent"] == "opencode"


def test_list_tasks_filters(client, session):
    repo_id = _make_repo(client)
    client.post("/tasks", json={"title": "a", "repo_id": repo_id})
    b = client.post("/tasks", json={"title": "b", "repo_id": repo_id}).json()
    t = session.get(Task, b["id"])
    t.needs_attention = True
    session.commit()
    flagged = client.get("/tasks?needs_attention=true").json()
    assert len(flagged) == 1
    assert flagged[0]["id"] == b["id"]


def test_retry_clears_attention_and_enqueues(client, session, fake_runner):
    repo_id = _make_repo(client)
    task = client.post("/tasks", json={"title": "x", "repo_id": repo_id}).json()
    t = session.get(Task, task["id"])
    t.needs_attention = True
    t.attention_reason = "oops"
    session.commit()
    fake_runner.enqueued.clear()

    r = client.post(f"/tasks/{task['id']}/retry", json={"notes": "fix the bug"})
    assert r.status_code == 200
    assert r.json()["needs_attention"] is False
    assert fake_runner.enqueued == [(task["id"], "code")]


def test_retry_without_attention_409(client, session):
    repo_id = _make_repo(client)
    task = client.post("/tasks", json={"title": "x", "repo_id": repo_id}).json()
    r = client.post(f"/tasks/{task['id']}/retry", json={"notes": ""})
    assert r.status_code == 409


def test_discard_archives_and_removes_worktree(client, session, monkeypatch):
    repo_id = _make_repo(client)
    task = client.post("/tasks", json={"title": "x", "repo_id": repo_id}).json()

    called = {}
    from agent_kanban.git_ops import worktree as wt_mod

    def fake_remove(self, *, repo_path, repo_name, task_id):
        called["task_id"] = task_id

    monkeypatch.setattr(wt_mod.WorktreeManager, "remove", fake_remove)
    r = client.post(f"/tasks/{task['id']}/discard")
    assert r.status_code == 200
    assert r.json()["state"] == "ARCHIVED"
    assert called["task_id"] == task["id"]


def test_events_includes_task_created(client):
    repo_id = _make_repo(client)
    task = client.post("/tasks", json={"title": "x", "repo_id": repo_id}).json()
    r = client.get(f"/tasks/{task['id']}/events")
    kinds = [e["kind"] for e in r.json()]
    assert "task.created" in kinds
