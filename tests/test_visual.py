import os
import shutil
import subprocess

import pytest

from shorts_agent.config import REPO

TOOL = REPO / "tools" / "visual"


def test_the_visual_check_and_its_golden_frames_are_in_the_repo():
    assert (TOOL / "render.mjs").exists() and (TOOL / "package.json").exists() and (TOOL / "README.md").exists()
    frames = sorted((TOOL / "golden").glob("t*.png"))
    assert len(frames) >= 6 and all(f.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n" for f in frames)


@pytest.mark.skipif(os.getenv("VISUAL_TESTS") != "1" or not (TOOL / "node_modules").exists() or not shutil.which("node"),
                    reason="set VISUAL_TESTS=1 after 'npm install' in tools/visual")
def test_the_frames_of_the_engine_still_look_as_they_did():
    r = subprocess.run(["node", "render.mjs"], cwd=TOOL, capture_output=True, text=True, timeout=300)
    assert r.returncode == 0, r.stdout + r.stderr
