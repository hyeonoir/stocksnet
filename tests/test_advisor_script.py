import importlib.util
from pathlib import Path

import pytest


SPEC = importlib.util.spec_from_file_location(
    "advisor_script",
    Path(__file__).resolve().parents[1] / "scripts" / "advisor.py",
)
advisor_script = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(advisor_script)


def test_load_json_rejects_non_object_root(tmp_path):
    path = tmp_path / "portfolio.json"
    path.write_text('["not", "an", "object"]', encoding="utf-8")

    with pytest.raises(SystemExit, match="must contain an object at the root"):
        advisor_script._load_json(str(path))
