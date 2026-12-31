from unittest.mock import patch

from typer.testing import CliRunner

from vidskim.cli import app


def test_read_error():
    with patch("vidskim.cli.skim_one", side_effect=FileNotFoundError("missing file")):
        result = CliRunner().invoke(app, ["read", "missing.mp4", "--json"])
    assert result.exit_code == 1
    assert result.stdout == ""
    assert result.stderr == "Error: missing file\n"
