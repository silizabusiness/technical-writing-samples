# Testing a REST API with Python and pytest

API checks done by hand do not scale, and they are easy to skip when a change looks small. A pytest suite can start a local API, send real HTTP requests, and assert both successful responses and error cases. This guide builds that suite against a small Tasks API that runs on your machine, so the tests do not depend on an external service.

The suite covers health checks, create, read, list, update, delete, and validation errors. All 9 tests passed on the run recorded at the end.

## What you will build

- A local JSON API, `tasks_api.py`, with `/health` and `/tasks`
- pytest fixtures that start the server once and reset its in-memory state before each test
- HTTP tests written with `requests`
- Assertions on status codes and response bodies, including 400, 404, and 422 errors

The API is part of the sample so the tutorial is reproducible. The same test structure works against a staging URL: replace the fixture that starts the local server with the base URL of the service under test.

## Prerequisites

- Python 3.11 or newer
- pytest
- requests

```bash
python -m pip install pytest requests
```

## The API under test

`tasks_api.py` is a standard-library HTTP server. It stores tasks in memory.

| Method | Path | Success | Typical error |
| --- | --- | --- | --- |
| GET | `/health` | 200 `{"status": "ok"}` | |
| GET | `/tasks` | 200 list of tasks | |
| GET | `/tasks/{id}` | 200 one task | 404 if missing |
| POST | `/tasks` | 201 created task | 400 invalid JSON, 422 blank title |
| PATCH | `/tasks/{id}` | 200 updated task | 404 if missing, 422 invalid fields |
| DELETE | `/tasks/{id}` | 204 empty body | 404 if missing |

A created task looks like this:

```json
{"id": 1, "title": "Write API tests", "done": false}
```

Start it manually if you want to call it with curl:

```bash
python tasks_api.py 8765
curl -s http://127.0.0.1:8765/health
```

The tests do not need that manual step. They start the server themselves.

## Step 1: Start the server from a fixture

Use port `0` so the operating system assigns a free port. That avoids collisions when another process already uses 8765.

```python
import threading
from collections.abc import Iterator

import pytest
import requests

from tasks_api import make_server, reset_state


@pytest.fixture(scope="session")
def base_url() -> Iterator[str]:
    server = make_server(port=0)
    host, port = server.server_address
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://{host}:{port}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
```

The fixture yields the base URL, then shuts the server down after the session. A session-scoped server is faster than starting a new process for every test.

## Step 2: Isolate tests from each other

Shared in-memory state makes tests depend on execution order. Reset the store before and after every test.

```python
@pytest.fixture(autouse=True)
def clean_state() -> Iterator[None]:
    reset_state()
    yield
    reset_state()


@pytest.fixture
def api(base_url: str) -> requests.Session:
    session = requests.Session()
    session.headers.update({"Accept": "application/json"})
    return session
```

`autouse=True` means each test gets a clean API without requesting the fixture explicitly.

## Step 3: Assert the happy path

A useful API test checks the status code and the body. Checking only the status code misses a response that succeeds with the wrong payload.

```python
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
```

Always pass a timeout. A hung request should fail the test instead of hanging the suite.

## Step 4: Test validation and missing resources

Negative tests are where API suites earn their keep. Clients need stable error responses, not just successful creates.

```python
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


def test_unknown_task_returns_404(api: requests.Session, base_url: str) -> None:
    response = api.get(f"{base_url}/tasks/999", timeout=5)
    assert response.status_code == 404
    assert response.json() == {"error": "task_not_found"}
```

Send invalid JSON with `data=`, not `json=`. The `json=` argument serializes a Python object, so it cannot produce a malformed body.

## Step 5: Cover update and delete

```python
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
```

The delete test checks the follow-up read. A 204 only says the server accepted the delete. The next GET confirms the task is gone.

Also list created items, so ordering and persistence during the test are visible:

```python
def test_list_tasks_returns_created_items(api: requests.Session, base_url: str) -> None:
    api.post(f"{base_url}/tasks", json={"title": "First"}, timeout=5)
    api.post(f"{base_url}/tasks", json={"title": "Second"}, timeout=5)
    listed = api.get(f"{base_url}/tasks", timeout=5)
    assert listed.status_code == 200
    titles = [item["title"] for item in listed.json()]
    assert titles == ["First", "Second"]
```

## Step 6: Run the suite

From the sample directory:

```bash
python -m pytest -v
```

Verified result:

```text
collected 9 items

test_tasks_api.py .........                                              [100%]

============================== 9 passed in 0.53s ===============================
```

The nine tests are:

1. `test_health`
2. `test_create_and_fetch_task`
3. `test_list_tasks_returns_created_items`
4. `test_reject_blank_title`
5. `test_reject_invalid_json`
6. `test_mark_task_done`
7. `test_reject_non_boolean_done`
8. `test_delete_task`
9. `test_unknown_task_returns_404`

## How to point the same tests at a remote API

Keep the assertions and change only how `base_url` is obtained. For example, read it from an environment variable and skip the local server:

```python
import os
import pytest

@pytest.fixture(scope="session")
def base_url() -> str:
    url = os.environ.get("API_BASE_URL")
    if not url:
        pytest.skip("API_BASE_URL is not set")
    return url.rstrip("/")
```

Do not reset a shared remote database from an autouse fixture unless that environment is dedicated to tests. Isolation that is safe for an in-memory demo can delete real data elsewhere.

## Practical rules for API tests

1. Assert status code and body.
2. Give every request a timeout.
3. Reset local state between tests.
4. Include validation errors and missing resources, not only successful calls.
5. After a delete, read the resource again.
6. Keep test data small and explicit.
7. Do not depend on test order.

## Conclusion

A small pytest suite is enough to lock the contract of an HTTP API: what a successful response contains, and what the service returns when the request is wrong. Because this sample starts its own server, you can run it offline and compare the result with the 9 passing tests above. Once the structure is in place, the same checks can run against a deployed service by changing the base URL.
