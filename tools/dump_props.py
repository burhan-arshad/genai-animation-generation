"""Writes engine/styles/film/example/tools/extra_props.json: every ready-made object of the film as a blueprint, for the prop gallery.
Then serve the folder engine/styles/film/example (python -m http.server) and open tools/prop_gallery.html?kind=extra&page=0 (or kind=builtin) to SEE the objects."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from shorts_agent import filmboard as F

out = Path(__file__).resolve().parent.parent / "engine" / "styles" / "film" / "example" / "tools" / "extra_props.json"
out.write_text(json.dumps(F.EXTRA_PROPS), encoding="utf-8")
print(f"{len(F.EXTRA_PROPS)} objects -> {out}")
