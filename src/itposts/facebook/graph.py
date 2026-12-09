"""Minimal Facebook Graph API client (standard library only).

All network traffic goes through a *transport*: a callable
``(method, url, body, headers) -> (status, body_bytes)``. The default uses urllib; tests pass
a fake that replays recorded responses.

Tokens are sent in the POST body where the API allows it, so they stay out of URLs.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from itposts import __version__

GRAPH_VERSION = "v27.0"  # latest per https://developers.facebook.com/docs/graph-api/changelog (2026-11-04)
GRAPH_HOST = "https://graph.facebook.com"
VIDEO_HOST = "https://graph-video.facebook.com"  # for chunked feed-video uploads
USER_AGENT = f"ITPostsForYou/{__version__}"

Transport = Callable[[str, str, bytes | None, dict[str, str]], tuple[int, bytes]]


@dataclass
class GraphError(Exception):
    message: str
    code: int | None = None
    subcode: int | None = None
    type: str = ""
    http_status: int | None = None
    trace_id: str = ""

    def __str__(self) -> str:
        bits = [self.message]
        if self.code is not None:
            bits.append(f"(code {self.code}" + (f"/{self.subcode}" if self.subcode else "") + ")")
        return " ".join(bits)

    @property
    def is_auth_error(self) -> bool:
        """The token is expired, revoked or otherwise unusable: the user must reconnect."""
        return self.code in (102, 190) or (self.type == "OAuthException" and self.code in (None, 463, 467))

    @property
    def is_permission_error(self) -> bool:
        return self.code == 10 or (self.code is not None and 200 <= self.code <= 299)

    @property
    def is_rate_limited(self) -> bool:
        return self.code in (4, 17, 32, 613) or self.http_status == 429

    @property
    def is_transient(self) -> bool:
        """Worth retrying later: network trouble, Facebook-side errors, rate limits."""
        return (
            self.code in (1, 2)
            or self.is_rate_limited
            or (self.http_status is not None and self.http_status >= 500)
            or self.type == "network"
        )

    def friendly(self) -> str:
        """A plain-language explanation for the activity log and notifications."""
        if self.type == "network":
            return "Couldn't reach Facebook. Check the internet connection; it will try again."
        if self.is_auth_error:
            return "Facebook no longer accepts this connection. Reconnect the Page on the Pages screen."
        if self.is_permission_error:
            return "The connection is missing a permission. Reconnect the Page and tick every permission."
        if self.is_rate_limited:
            return "Facebook says we're posting too often right now. It will try again later."
        if self.is_transient:
            return "Facebook had a temporary problem. It will try again."
        return f"Facebook refused the request: {self.message}"


def _urllib_transport(
    method: str, url: str, body: bytes | None, headers: dict[str, str]
) -> tuple[int, bytes]:
    req = urllib.request.Request(url, data=body, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()
    except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
        reason = getattr(e, "reason", e)
        raise GraphError(f"network error: {reason}", type="network") from None


FilePart = Path | tuple[str, bytes]  # a file on disk, or (filename, raw bytes)


def multipart(fields: Mapping[str, str], files: Mapping[str, FilePart]) -> tuple[bytes, str]:
    """Encode form fields and files as multipart/form-data. Returns (body, content_type)."""
    boundary = f"----itposts{uuid.uuid4().hex}"
    parts: list[bytes] = []
    for name, value in fields.items():
        parts.append(
            f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode()
        )
    for name, part in files.items():
        filename, data = (part.name, part.read_bytes()) if isinstance(part, Path) else part
        parts.append(
            f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"; filename="{filename}"\r\n'
            "Content-Type: application/octet-stream\r\n\r\n".encode()
            + data
            + b"\r\n"
        )
    parts.append(f"--{boundary}--\r\n".encode())
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


class GraphClient:
    def __init__(self, transport: Transport | None = None, version: str = GRAPH_VERSION):
        self.transport = transport or _urllib_transport
        self.version = version

    def url(self, path: str, host: str = GRAPH_HOST) -> str:
        if path.startswith("https://"):
            return path  # paging "next" links and upload URLs are absolute
        return f"{host}/{self.version}/{path.lstrip('/')}"

    def get(self, path: str, **params: Any) -> dict:
        url = self.url(path)
        if params:
            url += ("&" if "?" in url else "?") + urllib.parse.urlencode(params)
        return self._send("GET", url, None, {})

    def post(
        self, path: str, files: Mapping[str, FilePart] | None = None, host: str = GRAPH_HOST, **fields: Any
    ) -> dict:
        str_fields = {k: _form_value(v) for k, v in fields.items() if v is not None}
        if files:
            body, ctype = multipart(str_fields, files)
        else:
            body, ctype = urllib.parse.urlencode(str_fields).encode(), "application/x-www-form-urlencoded"
        return self._send("POST", self.url(path, host), body, {"Content-Type": ctype})

    def post_binary(self, url: str, data: bytes, headers: Mapping[str, str]) -> dict:
        """Raw upload (rupload.facebook.com). The token goes in the Authorization header."""
        return self._send("POST", url, data, {"Content-Type": "application/octet-stream", **headers})

    def get_all(self, path: str, **params: Any) -> list[dict]:
        """Follow ``paging.next`` links and return every item of ``data``."""
        out: list[dict] = []
        page = self.get(path, **params)
        for _ in range(100):  # hard stop against a paging loop
            out.extend(page.get("data", []))
            nxt = page.get("paging", {}).get("next")
            if not nxt:
                break
            page = self.get(nxt)
        return out

    def _send(self, method: str, url: str, body: bytes | None, headers: dict[str, str]) -> dict:
        headers = {"User-Agent": USER_AGENT, **headers}
        status, raw = self.transport(method, url, body, headers)
        try:
            data = json.loads(raw.decode("utf-8")) if raw else {}
        except ValueError:
            raise GraphError(
                f"unexpected reply from Facebook (HTTP {status})", http_status=status
            ) from None
        if isinstance(data, dict) and "error" in data:
            err = data["error"] if isinstance(data["error"], dict) else {"message": str(data["error"])}
            raise GraphError(
                message=err.get("error_user_msg") or err.get("message", "unknown error"),
                code=err.get("code"),
                subcode=err.get("error_subcode"),
                type=err.get("type", ""),
                http_status=status,
                trace_id=err.get("fbtrace_id", ""),
            )
        if status >= 400:
            raise GraphError(f"HTTP {status} from Facebook", http_status=status)
        return data if isinstance(data, dict) else {"data": data}


def _form_value(v: Any) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (dict, list)):
        return json.dumps(v)
    return str(v)
