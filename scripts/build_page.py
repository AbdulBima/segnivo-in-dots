"""Puts the shared code, guides, test scores and sorted failures into each page, so they also work without the server."""
import json
from dataclasses import asdict
from pathlib import Path

from app.bounces import FailureSorter
from app.embedder import MiniLM
from app.knowledge import load

ROOT = Path(__file__).parent.parent


def build() -> list[Path]:
    data = {"guides": [asdict(p) for p in load()], "failures": FailureSorter(MiniLM()).recent(),
            "evals": json.loads((ROOT / "evals/latest.json").read_text(encoding="utf-8"))}
    slots = {"/*CORE*/": (ROOT / "web/core.js").read_text(encoding="utf-8"),
             "/*DATA*/{}": json.dumps(data, ensure_ascii=False).replace("<", "\\u003c")}
    built = []
    for name in ("index.html", "dots.html"):
        page = (ROOT / "web" / name).read_text(encoding="utf-8")
        for slot, value in slots.items():
            assert page.count(slot) == 1, f"{name} needs one {slot} slot"
            page = page.replace(slot, value)
        out = ROOT / "dist" / name
        out.parent.mkdir(exist_ok=True)
        out.write_text(page, encoding="utf-8")
        built.append(out)
    return built


if __name__ == "__main__":
    print("Built", *build())
