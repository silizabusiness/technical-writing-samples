import requests


def test_health(api: requests.Session, base_url: str) -> None:
    response = api.get(f"{base_url}/health", timeout=5)
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_create_and_fetch_task(api: requests.Session, base_url: str) -> None:
    created = api.post(f"{base_url}/tasks", json={"title": "Write API tests"}, timeout=5)
    assert created.status_code == 201
    body = created.json()
    assert body["id"] == 1
    assert body["title"] == "Write API tests"
    assert body["done"] is False

    fetched = api.get(f"{base_url}/tasks/{body['id']}", timeout=5)
    assert fetched.status_code == 200
    assert fetched.json() == body


def test_list_tasks_returns_created_items(api: requests.Session, base_url: str) -> None:
    api.post(f"{base_url}/tasks", json={"title": "First"}, timeout=5)
    api.post(f"{base_url}/tasks", json={"title": "Second"}, timeout=5)
    listed = api.get(f"{base_url}/tasks", timeout=5)
    assert listed.status_code == 200
    titles = [item["title"] for item in listed.json()]
    assert titles == ["First", "Second"]


def test_reject_blank_title(api: requests.Session, base_url: str) -> None:
    response = api.post(f"{base_url}/tasks", json={"title": "   "}, timeout=5)
    assert response.status_code == 422
    assert response.json() == {"error": "title_required"}


def test_reject_invalid_json(api: requests.Session, base_url: str) -> None:
    response = api.post(
        f"{base_url}/tasks",
        data="{not-json",
        headers={"Content-Type": "application/json"},
        timeout=5,
    )
    assert response.status_code == 400
    assert response.json() == {"error": "invalid_json"}


def test_mark_task_done(api: requests.Session, base_url: str) -> None:
    task_id = api.post(f"{base_url}/tasks", json={"title": "Ship it"}, timeout=5).json()["id"]
    updated = api.patch(f"{base_url}/tasks/{task_id}", json={"done": True}, timeout=5)
    assert updated.status_code == 200
    assert updated.json()["done"] is True


def test_reject_non_boolean_done(api: requests.Session, base_url: str) -> None:
    task_id = api.post(f"{base_url}/tasks", json={"title": "Check types"}, timeout=5).json()["id"]
    response = api.patch(f"{base_url}/tasks/{task_id}", json={"done": "yes"}, timeout=5)
    assert response.status_code == 422
    assert response.json() == {"error": "done_must_be_boolean"}


def test_delete_task(api: requests.Session, base_url: str) -> None:
    task_id = api.post(f"{base_url}/tasks", json={"title": "Temporary"}, timeout=5).json()["id"]
    deleted = api.delete(f"{base_url}/tasks/{task_id}", timeout=5)
    assert deleted.status_code == 204
    missing = api.get(f"{base_url}/tasks/{task_id}", timeout=5)
    assert missing.status_code == 404
    assert missing.json() == {"error": "task_not_found"}


def test_unknown_task_returns_404(api: requests.Session, base_url: str) -> None:
    response = api.get(f"{base_url}/tasks/999", timeout=5)
    assert response.status_code == 404
    assert response.json() == {"error": "task_not_found"}
