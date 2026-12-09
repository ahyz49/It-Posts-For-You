import subprocess
import sys

import pytest

import itposts
from itposts.cli import main


def test_version_is_set():
    assert itposts.__version__.count(".") == 2


def test_cli_version(capsys):
    with pytest.raises(SystemExit) as exc:
        main(["--version"])
    assert exc.value.code == 0
    assert itposts.__version__ in capsys.readouterr().out


def test_cli_no_args_prints_help(capsys):
    assert main([]) == 0
    assert "usage: itposts" in capsys.readouterr().out


def test_runs_as_module():
    out = subprocess.run(
        [sys.executable, "-m", "itposts", "--version"], capture_output=True, text=True, check=True
    )
    assert itposts.APP_NAME in out.stdout
