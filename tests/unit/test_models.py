from datetime import datetime

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from agent_kanban.models import Base, Event, Repo, StageRun, Task


def test_create_all_and_insert_round_trip():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        repo = Repo(
            name="mightybot",
            path="/tmp/mightybot",
            default_base_branch="main",
            github_remote="acme/mightybot",
        )
        session.add(repo)
        session.flush()

        task = Task(
            id="01HZ",
            title="hello",
            description="",
            repo_id=repo.id,
            base_branch="main",
            branch_name="agent/01HZ",
            worktree_path="/tmp/wt/01HZ",
            code_agent="claude",
            review_agent="codex",
            test_agent="claude",
            state="IN_PROGRESS",
        )
        session.add(task)

        run = StageRun(
            task_id="01HZ",
            stage="code",
            agent="claude",
            status="running",
            prompt="...",
            log_path="/tmp/log.log",
        )
        session.add(run)

        evt = Event(task_id="01HZ", kind="task.created", payload_json="{}")
        session.add(evt)
        session.commit()

    with Session(engine) as session:
        assert session.query(Task).count() == 1
        loaded = session.query(Task).one()
        assert loaded.repo.name == "mightybot"
        assert loaded.needs_attention is False
        assert isinstance(loaded.created_at, datetime)


def test_session_fixture_works(session):
    assert session.query.__name__ == "query"  # cheap smoke
