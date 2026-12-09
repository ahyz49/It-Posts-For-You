import pytest

from itposts import secret_input as si

SECRET = "0123456789abcdef0123456789ABCDEF"
TOKEN = "EAAJ" + "a1B2" * 30


def run(answers, clip="", looks=si.is_app_secret, attempts=3):
    said = []
    answers = iter(answers)
    value = si.ask_secret("App Secret", looks, "hint", attempts=attempts,
                          prompt=lambda _: next(answers), clipboard=lambda: clip, say=said.append)
    return value, said


def test_ctrl_v_in_classic_console_falls_back_to_clipboard():
    # the classic Windows console turns Ctrl+V into "\x16" inside a hidden prompt
    value, said = run(["\x16"], clip=SECRET + "\r\n")
    assert value == SECRET
    assert "received (32 characters)" in said[-1]


def test_enter_on_empty_prompt_reads_clipboard():
    assert run([""], clip=f"  {SECRET}  ")[0] == SECRET


def test_typed_or_right_click_pasted_value_is_used_and_trimmed():
    assert run([f" {SECRET}\n"], clip="something else")[0] == SECRET


def test_wrong_shape_asks_again_and_never_prints_the_secret():
    wrong = "EAAJnotASecret00000000000000000000000000000"
    value, said = run([wrong, SECRET])
    assert value == SECRET
    assert "doesn't look like" in said[0]
    assert all(wrong not in line and SECRET not in line for line in said)


def test_empty_clipboard_explains_what_to_do():
    with pytest.raises(ValueError, match="after 2 tries"):
        run(["", ""], clip="", attempts=2)


def test_shapes():
    assert si.is_app_secret(SECRET) and not si.is_app_secret(SECRET[:-1])
    assert si.is_user_token(TOKEN) and not si.is_user_token(SECRET) and not si.is_user_token("EAA123")
    assert si.clean("ab\x16 c\td\r\n") == "abcd"


def test_clipboard_off_windows_is_empty(monkeypatch):
    monkeypatch.setattr(si.sys, "platform", "linux")
    assert si.read_clipboard() == ""
