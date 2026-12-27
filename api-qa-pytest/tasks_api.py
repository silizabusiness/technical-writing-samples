"""Small in-memory Tasks API used as a local test target.

Run:
    python tasks_api.py 8765
"""

from __future__ import annotations

import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

TASKS: dict[int, dict] = {}
NEXT_ID = 1


def reset_state() -> None:
    global NEXT_ID
    TASKS.clear()
    NEXT_ID = 1


class TasksHandler(BaseHTTPRequestHandler):
    server_version = "TasksAPI/1.0"

    def log_message(self, format: str, *args) -> None:
        return

    def _send(self, status: int, payload: dict | list | None = None) -> None:
        body = b"" if payload is None else json.dumps(payload).encode("utf-8")
        self.send_response(status)
        if payload is not None:
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if body:
            self.wfile.write(body)

    def _read_json(self) -> dict | None:
        length = int(self.headers.get("Content-Length", "0") or 0)
        if length == 0:
            return {}
        raw = self.rfile.read(length)
        try:
            data = json.loads(raw.decode("utf-8"))
        except json.JSONDecodeError:
            return None
        if not isinstance(data, dict):
            return None
        return data

    def do_GET(self) -> None:
        path = urlparse(self.path).path
        if path == "/health":
            self._send(200, {"status": "ok"})
            return
        if path == "/tasks":
            self._send(200, list(TASKS.values()))
            return
        if path.startswith("/tasks/"):
            task_id = path.removeprefix("/tasks/")
            if not task_id.isdigit() or int(task_id) not in TASKS:
                self._send(404, {"error": "task_not_found"})
                return
            self._send(200, TASKS[int(task_id)])
            return
        self._send(404, {"error": "not_found"})

    def do_POST(self) -> None:
        global NEXT_ID
        path = urlparse(self.path).path
        if path != "/tasks":
            self._send(404, {"error": "not_found"})
            return
        data = self._read_json()
        if data is None:
            self._send(400, {"error": "invalid_json"})
            return
        title = data.get("title")
        if not isinstance(title, str) or not title.strip():
            self._send(422, {"error": "title_required"})
            return
        task = {
            "id": NEXT_ID,
            "title": title.strip(),
            "done": bool(data.get("done", False)),
        }
        TASKS[NEXT_ID] = task
        NEXT_ID += 1
        self._send(201, task)

    def do_PATCH(self) -> None:
        path = urlparse(self.path).path
        if not path.startswith("/tasks/"):
            self._send(404, {"error": "not_found"})
            return
        task_id = path.removeprefix("/tasks/")
        if not task_id.isdigit() or int(task_id) not in TASKS:
            self._send(404, {"error": "task_not_found"})
            return
        data = self._read_json()
        if data is None:
            self._send(400, {"error": "invalid_json"})
            return
        task = TASKS[int(task_id)]
        if "title" in data:
            title = data["title"]
            if not isinstance(title, str) or not title.strip():
                self._send(422, {"error": "title_required"})
                return
            task["title"] = title.strip()
        if "done" in data:
            if not isinstance(data["done"], bool):
                self._send(422, {"error": "done_must_be_boolean"})
                return
            task["done"] = data["done"]
        self._send(200, task)

    def do_DELETE(self) -> None:
        path = urlparse(self.path).path
        if not path.startswith("/tasks/"):
            self._send(404, {"error": "not_found"})
            return
        task_id = path.removeprefix("/tasks/")
        if not task_id.isdigit() or int(task_id) not in TASKS:
            self._send(404, {"error": "task_not_found"})
            return
        del TASKS[int(task_id)]
        self._send(204, None)


def make_server(host: str = "127.0.0.1", port: int = 8765) -> ThreadingHTTPServer:
    return ThreadingHTTPServer((host, port), TasksHandler)


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8765
    server = make_server(port=port)
    print(f"Tasks API listening on http://127.0.0.1:{port}")
    server.serve_forever()
