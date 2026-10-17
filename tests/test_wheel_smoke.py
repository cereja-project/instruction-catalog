"""Install exactly the built candidate wheel in a clean, external environment.

Run explicitly after uv build. Ordinary tests must ignore this module.
"""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import venv

from instruction_catalog import __version__


def candidate_wheel(dist: Path, version: str) -> Path:
    wheels = list(dist.glob(f"instruction_catalog-{version}-*.whl"))
    if len(wheels) != 1:
        raise ValueError("Expected exactly one wheel for the candidate version in dist/.")
    return wheels[0].resolve()


SMOKE = r'''import json
from importlib.metadata import version
from importlib.resources import files
from pathlib import Path
import sys
import instruction_catalog as api

assert Path(api.__file__).resolve().is_relative_to(Path(sys.prefix).resolve())
assert not Path(api.__file__).resolve().is_relative_to(Path(sys.argv[2]).resolve())
catalog = api.Catalog()
assert catalog.version == api.__version__ == version("instruction-catalog") == sys.argv[1]
expected = ["explain_text", "outline_text", "plan_task", "prepare_task", "rewrite_friendly", "shorten_text", "summarize_text", "translate_text"]
assert [item["id"] for item in catalog.list_instructions()] == expected
pairs = 0
for item in catalog.list_instructions():
    manifest = catalog.describe(item["id"])
    assert manifest["status"] == "draft"
    assert catalog.cases(item["id"])["cases"]
    for profile in item["profiles"]:
        parameters = {"target_language": "English"} if item["id"] == "translate_text" else {}
        task = catalog.prepare(item["id"], "Authorized input", parameters, profile)
        assert task.instruction and task.provenance["templates"]
        pairs += 1
assert pairs == 10
lock = api.create_lock("wheel-smoke", catalog.references())
assert api.verify_lock(lock, catalog.references(), consumer="wheel-smoke")["valid"]
assert api.verify_evolution(lock, catalog.references())["consumer_accepted"] is False
from instruction_catalog.git_evolution import verify_git_evolution
assert callable(verify_git_evolution)
assert catalog.prepare("summarize_text", "data").provenance["identity"] == catalog.reference("summarize_text")
for schema in ("schema.json", "cases.schema.json", "instruction-source.schema.json", "consumer-lock.schema.json"):
    assert json.loads(files("instruction_catalog").joinpath(schema).read_text(encoding="utf-8"))
examples = json.loads(Path(sys.argv[3]).read_text(encoding="utf-8"))
for identifier, value in examples.items():
    task = catalog.prepare(identifier, "Authorized input")
    assert api.validate_output(task, text=json.dumps(value)) == value
print(json.dumps({"instructions": len(expected), "combinations": pairs, "version": catalog.version}))
'''


def test_installed_candidate_wheel_outside_checkout():
    root = Path(__file__).resolve().parents[1]
    wheel = candidate_wheel(root / "dist", __version__)
    env = dict(os.environ)
    env.pop("PYTHONPATH", None)
    env["PIP_DISABLE_PIP_VERSION_CHECK"] = "1"
    with tempfile.TemporaryDirectory(prefix="instruction-catalog-wheel-") as temporary:
        outside = Path(temporary).resolve()
        assert not outside.is_relative_to(root)
        environment = outside / "environment"
        venv.EnvBuilder(with_pip=True).create(environment)
        python = environment / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        install = subprocess.run([str(python), "-m", "pip", "install", str(wheel)],
                                 cwd=outside, env=env, capture_output=True, text=True, timeout=180)
        assert install.returncode == 0, "Candidate wheel installation failed."
        examples = {identifier: json.loads((root / "tests/fixtures" / (identifier + ".json")).read_text(encoding="utf-8"))
                    for identifier in ("plan_task", "prepare_task")}
        example_file = outside / "examples.json"
        example_file.write_text(json.dumps(examples), encoding="utf-8")
        smoke = subprocess.run([str(python), "-c", SMOKE, __version__, str(root), str(example_file)],
                               cwd=outside, env=env, capture_output=True, text=True, timeout=60)
        assert smoke.returncode == 0, smoke.stderr
        assert json.loads(smoke.stdout)["combinations"] == 10
        cli = subprocess.run([str(python), "-m", "instruction_catalog", "validate"],
                             cwd=outside, env=env, capture_output=True, text=True, timeout=60)
        assert cli.returncode == 0, cli.stderr
        assert json.loads(cli.stdout)["instructions"] == 8
