"""A fake Graph API transport that replays recorded JSON responses and records requests."""

import json
import urllib.parse
from pathlib import Path

FIXTURES = Path(__file__).parent / "fixtures" / "graph"


def fixture(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


def parse_multipart(body: bytes, boundary: str) -> tuple[dict, dict]:
    """Split a multipart body into ({field: text}, {field: (filename, bytes)})."""
    form, files = {}, {}
    for part in body.split(b"--" + boundary.encode())[1:]:
        if part.startswith(b"--"):
            break
        head, _, data = part.partition(b"\r\n\r\n")
        data = data[:-2] if data.endswith(b"\r\n") else data
        header = head.decode()
        name = header.split('name="', 1)[1].split('"', 1)[0]
        if 'filename="' in header:
            files[name] = (header.split('filename="', 1)[1].split('"', 1)[0], data)
        else:
            form[name] = data.decode()
    return form, files


class FakeGraph:
    def __init__(self):
        self.routes: dict[tuple[str, str], list] = {}
        self.calls: list[dict] = []

    def on(self, method: str, path: str, *responses):
        """Queue responses for METHOD /path. Each is a fixture name, (status, fixture), or a dict."""
        self.routes.setdefault((method, path), []).extend(responses)
        return self

    def __call__(self, method, url, body, headers):
        parts = urllib.parse.urlsplit(url)
        if parts.netloc in ("graph.facebook.com", "graph-video.facebook.com"):
            path = parts.path.split("/", 2)[2] if parts.path.count("/") >= 2 else parts.path
        else:  # other hosts (rupload.facebook.com) are routed by their full address
            path = parts.netloc + parts.path
        params = dict(urllib.parse.parse_qsl(parts.query))
        form = {}
        files = {}
        ctype = headers.get("Content-Type", "")
        if body and ctype.startswith("application/x-www-form-urlencoded"):
            form = dict(urllib.parse.parse_qsl(body.decode()))
        elif body and ctype.startswith("multipart/form-data"):
            form, files = parse_multipart(body, ctype.split("boundary=", 1)[1])
        self.calls.append({"method": method, "host": parts.netloc, "path": path, "params": params,
                           "form": form, "files": files, "headers": headers, "body": body})
        queue = self.routes.get((method, path))
        if not queue:
            raise AssertionError(f"unexpected request {method} {path} {params}")
        resp = queue.pop(0) if len(queue) > 1 else queue[0]  # the last response repeats
        if len(self.calls) > 500:
            raise AssertionError("more than 500 requests: probably a paging loop")
        status, payload = resp if isinstance(resp, tuple) else (200, resp)
        if isinstance(payload, dict):
            return status, json.dumps(payload).encode()
        return status, fixture(payload)
