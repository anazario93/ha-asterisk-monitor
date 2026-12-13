"""Basic source validation tests for the initial integration scaffold."""
from pathlib import Path
import ast
import json

ROOT = Path(__file__).parents[1]
INTEGRATION = ROOT / "custom_components" / "asterisk_monitor"


def test_python_sources_parse():
    for source in INTEGRATION.glob("*.py"):
        ast.parse(source.read_text(encoding="utf-8"))


def test_json_files_parse():
    for source in [ROOT / "hacs.json", *INTEGRATION.glob("*.json")]:
        json.loads(source.read_text(encoding="utf-8"))


def test_manifest_domain_matches_directory():
    manifest = json.loads((INTEGRATION / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["domain"] == INTEGRATION.name
    assert manifest["config_flow"] is True
