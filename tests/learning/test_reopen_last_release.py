"""Release 0.1.13's response to the current learning store."""

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

from polyglotic_desktop.adapters.sqlite_learning import VERSION, SqliteLearningStore

LAST_RELEASE = "29173f36f"


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_last_release_refuses_newer_learning_store_and_leaves_it_unharmed(
    tmp_path: Path,
) -> None:
    """0.1.13 refuses the current store version without writing to the store."""
    checkout = subprocess.run(
        ["git", "cat-file", "-e", f"{LAST_RELEASE}^{{commit}}"],
        capture_output=True,
        check=False,
    )
    if checkout.returncode:
        pytest.skip("0.1.13 git history is unavailable")

    source = tmp_path / "release-0.1.13"
    source.mkdir()
    archive = subprocess.Popen(["git", "archive", LAST_RELEASE], stdout=subprocess.PIPE)
    extracted = subprocess.run(
        ["tar", "-xf", "-", "-C", source], stdin=archive.stdout, check=False
    )
    assert archive.stdout is not None
    archive.stdout.close()
    assert archive.wait() == 0 and extracted.returncode == 0

    path = tmp_path / "learning.sqlite"
    SqliteLearningStore(path).close()
    before = _digest(path)
    script = """
import json
from pathlib import Path
import sys
sys.path.insert(0, sys.argv[1])
from polyglotic_desktop.adapters.sqlite_learning import SqliteLearningStore
try:
    SqliteLearningStore(Path(sys.argv[2])).close()
except Exception as error:
    print(json.dumps({'type': type(error).__name__, 'message': str(error)}))
else:
    print(json.dumps({'type': None, 'message': ''}))
"""
    opened = subprocess.run(
        [sys.executable, "-I", "-c", script, str(source / "src"), str(path)],
        text=True,
        capture_output=True,
        check=True,
    )
    outcome = json.loads(opened.stdout)
    assert outcome == {
        "type": "LearningStoreFormatError",
        "message": f"learning data version {VERSION}; this app reads up to 11",
    }
    assert _digest(path) == before
