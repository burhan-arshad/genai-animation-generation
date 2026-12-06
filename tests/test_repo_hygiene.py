import re
import shutil
import subprocess

import pytest

from shorts_agent.config import REPO


def test_the_secrets_and_the_data_are_not_committed():
    ignored = (REPO / ".gitignore").read_text(encoding="utf-8").splitlines()
    for must in (".env", "client_secret.json", "token.json", "autopilot.json", "*.db", "projects/", "backups/", "node_modules/"):
        assert must in ignored, must


def test_ci_runs_the_tests_and_the_linter():
    ci = (REPO / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert "pytest -q" in ci and "ruff check" in ci and "node-version" in ci and "tools/visual" in ci
    assert "ruff" in (REPO / "pyproject.toml").read_text(encoding="utf-8") and "gitleaks" in (REPO / ".pre-commit-config.yaml").read_text(encoding="utf-8")


@pytest.mark.skipif(shutil.which("ruff") is None, reason="ruff is not installed")
def test_there_are_no_real_mistakes_in_the_code():
    r = subprocess.run(["ruff", "check", "shorts_agent", "tests"], cwd=REPO, capture_output=True, text=True)
    assert r.returncode == 0, r.stdout


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_every_script_of_the_engine_and_of_the_dashboard_parses(tmp_path):
    files = [p for p in (REPO / "engine" / "styles").glob("*/example/src/**/*.js")]
    assert len(files) > 10
    for i, p in enumerate(files):
        f = tmp_path / f"m{i}.mjs"
        f.write_text(p.read_text(encoding="utf-8"), encoding="utf-8")
        r = subprocess.run(["node", "--check", str(f)], capture_output=True, text=True)
        assert r.returncode == 0, f"{p}: {r.stderr[:300]}"
    html = (REPO / "shorts_agent" / "web" / "index.html").read_text(encoding="utf-8")
    js = tmp_path / "page.js"
    js.write_text("\n".join(re.findall(r"<script>(.*?)</script>", html, re.S)), encoding="utf-8")
    assert subprocess.run(["node", "--check", str(js)], capture_output=True, text=True).returncode == 0
