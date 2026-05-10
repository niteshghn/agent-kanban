import asyncio


def test_sse_404_for_unknown_run(client):
    r = client.get("/sse/stage-runs/9999/log")
    assert r.status_code == 404


def test_sse_streams_lines(app, client, session):
    from agent_kanban.models import Repo, StageRun, Task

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
        worktree_path="/tmp",
        code_agent="claude",
        review_agent="codex",
        test_agent="claude",
        state="IN_PROGRESS",
    )
    session.add(task)
    session.flush()
    run = StageRun(
        task_id=task.id,
        stage="code",
        agent="claude",
        status="running",
        prompt="",
        log_path="/tmp/x",
    )
    session.add(run)
    session.commit()

    broker = app.state.log_broker

    async def producer():
        await asyncio.sleep(0.05)
        broker.publish(run.id, "first line")
        broker.publish(run.id, "second line")
        broker.finalize(run.id)

    import threading

    threading.Thread(target=lambda: asyncio.run(producer()), daemon=True).start()

    with client.stream("GET", f"/sse/stage-runs/{run.id}/log") as r:
        body = ""
        for chunk in r.iter_text():
            body += chunk
            if "end" in body:
                break
    assert "first line" in body
    assert "second line" in body
