import os
import sys

# Tests import `services.*` exactly like main.py does.
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest  # noqa: E402

from services import usage  # noqa: E402


@pytest.fixture(autouse=True)
def _own_count(tmp_path_factory, monkeypatch):
    """Tests never count towards the real number of videos."""
    monkeypatch.setattr(usage, "FILE", str(tmp_path_factory.mktemp("usage") / "_usage.list"))
