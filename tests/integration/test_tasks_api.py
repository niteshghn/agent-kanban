from unittest.mock import patch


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
