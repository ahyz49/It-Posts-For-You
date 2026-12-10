"""Invite codes: how the owner's App ID and App Secret reach a friend in one paste.

During the friend beta, friends connect their Pages through the owner's Facebook app (as Testers on
it). Facebook only gives a long-lasting Page connection when the app's secret goes with the token,
so the friend's copy needs the secret. The owner's copy makes a one-line code::

    ITPOSTS-INVITE-1:<base64url of {"a": app id, "s": app secret, "f": from name}>.<check>

``check`` is the first 8 hex digits of the SHA-256 of the middle part, so a code that was cut off
or mistyped is caught with a plain message instead of failing later at Facebook. Chat apps add
spaces and line breaks; they are ignored. The code holds the secret, so it is a secret too: both
are registered with the log's redactor whenever a code is made or read, and the log also blanks
anything shaped like a code.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import re
from dataclasses import dataclass

from itposts import log
from itposts.secret_input import is_app_secret

PREFIX = "ITPOSTS-INVITE-1:"
_SPACE = re.compile(r"\s+")


class InviteError(ValueError):
    """A code that can't be used, with a message meant for the person who pasted it."""


@dataclass(frozen=True)
class Invite:
    app_id: str
    secret: str
    from_name: str

    def __repr__(self) -> str:  # never show the secret, even in a traceback
        return f"Invite(app_id={self.app_id!r}, from_name={self.from_name!r})"


def _check(body: str) -> str:
    return hashlib.sha256(body.encode("ascii")).hexdigest()[:8]


def make(app_id: str, secret: str, from_name: str = "") -> str:
    app_id, secret, from_name = app_id.strip(), secret.strip(), " ".join(from_name.split())[:60]
    if not app_id.isdigit():
        raise ValueError("the App ID should be digits only")
    if not is_app_secret(secret):
        raise ValueError("that doesn't look like an App Secret")
    payload = json.dumps({"a": app_id, "s": secret, "f": from_name}, separators=(",", ":"))
    body = base64.urlsafe_b64encode(payload.encode("utf-8")).decode("ascii").rstrip("=")
    code = f"{PREFIX}{body}.{_check(body)}"
    log.register_secret(secret)
    log.register_secret(body)
    return code


def read(code: str) -> Invite:
    text = _SPACE.sub("", code or "")
    if not text:
        raise InviteError("Paste the invite code you were sent.")
    start = text.upper().find(PREFIX)
    if start < 0:
        raise InviteError(
            "That isn't an invite code. It starts with ITPOSTS-INVITE-1: — copy the whole line."
        )
    rest = text[start + len(PREFIX):]
    body, dot, check = rest.rpartition(".")
    if not dot or not body:
        raise InviteError("This code is incomplete. Copy the whole line again, or ask for it again.")
    log.register_secret(body)
    if _check(body) != check.lower()[:8] or len(check) < 8:
        raise InviteError(
            "This code is incomplete or has a typo. Copy the whole line again, or ask for it again."
        )
    try:
        data = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)).decode("utf-8"))
        app_id, secret, from_name = str(data["a"]), str(data["s"]), str(data.get("f", ""))
    except (binascii.Error, ValueError, KeyError, TypeError, UnicodeDecodeError, AttributeError):
        raise InviteError("This code can't be read. Ask for a new one.") from None
    log.register_secret(secret)
    if not app_id.isdigit() or not is_app_secret(secret):
        raise InviteError("This code can't be read. Ask for a new one.")
    return Invite(app_id, secret, from_name)
