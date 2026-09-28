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
