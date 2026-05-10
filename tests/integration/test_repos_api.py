from unittest.mock import patch


def _patch_validate(base_branch="main", slug="o/r"):
    return patch(
        "agent_kanban.api.repos._validate_repo",
        return_value=(base_branch, slug),
    )


def test_create_repo_happy_path(client):
    with _patch_validate():
        r = client.post("/repos", json={"name": "mb", "path": "/tmp/mb"})
    assert r.status_code == 201
    body = r.json()
    assert body["name"] == "mb"
    assert body["default_base_branch"] == "main"
    assert body["github_remote"] == "o/r"


def test_create_repo_duplicate_name_409(client):
    with _patch_validate():
        client.post("/repos", json={"name": "mb", "path": "/tmp/mb"})
        r = client.post("/repos", json={"name": "mb", "path": "/tmp/mb2"})
    assert r.status_code == 409


def test_list_and_get_repo(client):
    with _patch_validate():
        created = client.post("/repos", json={"name": "mb", "path": "/tmp/mb"}).json()
    listing = client.get("/repos").json()
    assert len(listing) == 1
    fetched = client.get(f"/repos/{created['id']}").json()
    assert fetched["name"] == "mb"


def test_get_missing_404(client):
    assert client.get("/repos/999").status_code == 404
