from agent_kanban.models import StageRun


def _make_task(client, session, **extras):
    from unittest.mock import patch

    with patch("agent_kanban.api.repos._validate_repo", return_value=("main", "o/r")):
        repo_id = client.post("/repos", json={"name": "mb", "path": "/tmp/mb"}).json()["id"]
    return client.post("/tasks", json={"title": "x", "repo_id": repo_id, **extras}).json()


def test_list_runs_for_task(client, session, tmp_path):
    task = _make_task(client, session)
    log = tmp_path / "r1.log"
    log.write_text("hello logs")
    run = StageRun(
        task_id=task["id"],
        stage="code",
        agent="claude",
        status="passed",
        prompt="p",
        log_path=str(log),
        verdict_summary="ok",
    )
    session.add(run)
    session.commit()

    r = client.get(f"/tasks/{task['id']}/stage-runs")
    assert r.status_code == 200
    assert r.json()[0]["status"] == "passed"

    r = client.get(f"/stage-runs/{run.id}/log")
    assert r.text == "hello logs"
