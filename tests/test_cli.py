from unittest.mock import patch

from typer.testing import CliRunner

from vidskim.cli import app


def test_read_error():
    with patch("vidskim.cli.skim_one", side_effect=FileNotFoundError("missing file")):
        result = CliRunner().invoke(app, ["read", "missing.mp4", "--json"])
    assert result.exit_code == 1
    assert result.stdout == ""
    assert result.stderr == "Error: missing file\n"


def test_clip_cli_json_and_error():
    payload = {
        "output_path": "/tmp/out.mp4",
        "start_sec": 10.0,
        "end_sec": 20.0,
        "duration_sec": 10.0,
        "exact": True,
        "source_type": "file",
    }
    with patch("vidskim.cli.clip_media", return_value=payload) as mocked:
        ok = CliRunner().invoke(
            app, ["clip", "in.mp4", "00:10", "00:20", "-o", "/tmp/out.mp4", "--exact", "--json"]
        )
    assert ok.exit_code == 0
    assert '"duration_sec": 10.0' in ok.stdout
    mocked.assert_called_once()

    with patch("vidskim.cli.clip_media", side_effect=ValueError("bad range")):
        err = CliRunner().invoke(app, ["clip", "in.mp4", "20", "10"])
    assert err.exit_code == 1
    assert err.stderr == "Error: bad range\n"
