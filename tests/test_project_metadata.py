"""Repository security policies that no linter or hook enforces."""

import re
from pathlib import Path

import yaml

WORKFLOWS = Path(__file__).resolve().parents[1] / ".github" / "workflows"


def test_workflows_pin_actions_and_grant_read_only_permissions() -> None:
    workflows = sorted(WORKFLOWS.glob("*.yml"))
    assert workflows
    for path in workflows:
        config = yaml.load(path.read_text(encoding="utf-8"), Loader=yaml.BaseLoader)
        assert config["permissions"] == {"contents": "read"}, path.name
        for job in config["jobs"].values():
            for step in job["steps"]:
                if "uses" in step:
                    assert re.fullmatch(r"[^@]+@[0-9a-f]{40}", step["uses"]), step["uses"]
