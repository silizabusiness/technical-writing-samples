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
