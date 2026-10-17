import json
from importlib.metadata import version
from importlib.resources import files
from pathlib import Path
import tomllib

from instruction_catalog import __version__


def test_version_is_one_catalog_release():
    root = Path(__file__).resolve().parents[1]
    project = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    catalog = json.loads(files("instruction_catalog").joinpath("data/catalog.json").read_text(encoding="utf-8"))
    assert project["project"]["version"] == __version__ == catalog["version"] == version("instruction-catalog")
    assert project["project"]["requires-python"] == ">=3.11"



def test_candidate_wheel_selection_rejects_missing_or_ambiguous_artifacts(tmp_path):
    import pytest
    from test_wheel_smoke import candidate_wheel
    with pytest.raises(ValueError, match="exactly one"):
        candidate_wheel(tmp_path, "0.1.0.dev5")
    unrelated = tmp_path / "instruction_catalog-0.1.0.dev3-py3-none-any.whl"
    unrelated.touch()
    with pytest.raises(ValueError):
        candidate_wheel(tmp_path, "0.1.0.dev5")
    wheel = tmp_path / "instruction_catalog-0.1.0.dev5-py3-none-any.whl"
    wheel.touch()
    assert candidate_wheel(tmp_path, "0.1.0.dev5") == wheel.resolve()
    (tmp_path / "instruction_catalog-0.1.0.dev5-1-py3-none-any.whl").touch()
    with pytest.raises(ValueError, match="exactly one"):
        candidate_wheel(tmp_path, "0.1.0.dev5")
