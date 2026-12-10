import logging

import pytest

from itposts import invite, log
from itposts.invite import InviteError

APP_ID = "1234567890123"
SECRET = "0123456789abcdef0123456789abcdef"


def test_round_trip():
    code = invite.make(APP_ID, SECRET, "  Ahmad   Hussain ")
    assert code.startswith("ITPOSTS-INVITE-1:")
    got = invite.read(code)
    assert (got.app_id, got.secret, got.from_name) == (APP_ID, SECRET, "Ahmad Hussain")
    assert SECRET not in repr(got)


def test_secret_not_readable_in_the_code():
    assert SECRET not in invite.make(APP_ID, SECRET)


def test_spaces_and_line_breaks_from_chat_apps():
    code = invite.make(APP_ID, SECRET, "A")
    messy = "  " + code[:20] + "\n" + code[20:40] + " \r\n " + code[40:] + "\n"
    assert invite.read(messy).secret == SECRET


def test_text_around_the_code_is_ignored():
    code = invite.make(APP_ID, SECRET)
    assert invite.read("Here you go: " + code).app_id == APP_ID


@pytest.mark.parametrize("bad", ["", "   ", "hello", "EAAabc", "ITPOSTS-INVITE-2:abc.def"])
def test_not_a_code(bad):
    with pytest.raises(InviteError):
        invite.read(bad)


def test_cut_off_code():
    code = invite.make(APP_ID, SECRET)
    for cut in (code[:-3], code[: len(code) // 2], code.split(".")[0]):
        with pytest.raises(InviteError, match="incomplete"):
            invite.read(cut)


def test_typo_is_caught():
    code = invite.make(APP_ID, SECRET)
    i = len("ITPOSTS-INVITE-1:") + 5
    typo = code[:i] + ("B" if code[i] != "B" else "C") + code[i + 1:]
    with pytest.raises(InviteError, match="typo"):
        invite.read(typo)


def test_checksum_right_but_content_wrong():
    import base64

    body = base64.urlsafe_b64encode(b'{"a":"abc","s":"nope"}').decode().rstrip("=")
    code = f"{invite.PREFIX}{body}.{invite._check(body)}"
    with pytest.raises(InviteError, match="can't be read"):
        invite.read(code)


def test_make_refuses_bad_input():
    with pytest.raises(ValueError):
        invite.make("abc", SECRET)
    with pytest.raises(ValueError):
        invite.make(APP_ID, "short")


def test_code_and_secret_are_redacted(tmp_path):
    code = invite.make(APP_ID, SECRET, "A")
    logger = log.setup_logging(tmp_path)
    logger.info("made %s with %s", code, SECRET)
    logger.error("pasted %s", code.lower())
    for h in logger.handlers:
        h.flush()
    text = (tmp_path / "itposts.log").read_text(encoding="utf-8")
    assert SECRET not in text
    assert code.split(":", 1)[1] not in text
    assert code.lower().split(":", 1)[1] not in text
    assert "made ITPOSTS-INVITE-1:[hidden] with [hidden]" in text
    logging.getLogger(log.LOGGER_NAME).handlers.clear()


def test_redaction_without_registration():
    # a code from another PC that was never read here still gets blanked
    assert "abcdefghijk" not in log.redact("ITPOSTS-INVITE-1:abcdefghijk.12345678 and more")
    assert log.redact("ITPOSTS-INVITE-1:abcdefghijk.12345678 and more").endswith(" and more")
