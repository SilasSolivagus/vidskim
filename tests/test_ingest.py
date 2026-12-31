import subprocess
import sys
from unittest.mock import call, patch

import pytest

from vidskim.config import FetcherRule
from vidskim.ingest import _fetch


@pytest.mark.parametrize("fails_twice", [False, True])
def test_fetch_redirects_and_retries_once(tmp_path, fails_twice):
    rule = FetcherRule([], "fetch {url}")
    media = tmp_path / "clip.mp4"
    media.touch()
    error = subprocess.CalledProcessError(1, "fetch")
    with (
        patch(
            "subprocess.run", side_effect=[error, error if fails_twice else None]
        ) as run,
        patch("time.sleep") as sleep,
    ):
        if fails_twice:
            with pytest.raises(subprocess.CalledProcessError):
                _fetch(rule, "", "url", tmp_path)
        else:
            assert _fetch(rule, "", "url", tmp_path) == (media, {})
        assert (
            run.call_args_list
            == [call(["fetch", "url"], stdout=sys.stderr, check=True)] * 2
        )
        sleep.assert_called_once_with(1)
