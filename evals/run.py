"""Scores the assistant on fixed questions. Run: python -m evals.run [--engine claude] [--save]"""
import argparse
import asyncio
import json
from pathlib import Path

from app.agent import Assistant, ClaudeEngine
from app.bounces import FailureSorter
from app.embedder import MiniLM
from app.knowledge import Library
from app.schemas import SegmentRule
from app.store import Store
from app.tools import Toolbox

HERE = Path(__file__).parent


async def main(engine: str) -> dict:
    cases = json.loads((HERE / "cases.json").read_text(encoding="utf-8"))
    embedder = MiniLM()
    library, failures = Library(embedder), FailureSorter(embedder)
    misses: list[dict] = []

    def score(name: str, results: list[tuple[str, bool, str]]) -> dict:
        misses.extend({"check": name, "case": c, "got": g} for c, ok, g in results if not ok)
        return {"name": name, "right": sum(ok for _, ok, _ in results), "total": len(results)}

    found = [(q, want, [p.id for p in library.search(q)]) for q, want in cases["search"]]
    out = [score("Right guide in the top three", [(q, want in ids, str(ids)) for q, want, ids in found]),
           score("Right guide ranked first", [(q, ids[:1] == [want], str(ids)) for q, want, ids in found]),
           score("Reworded question finds its guide", [(q, want in [p.id for p in library.search(q)], str([p.id for p in library.search(q)])) for q, want in cases["reworded"]]),
           score("Says so when the guides don’t cover it", [(q, not library.search(q), "matched") for q in cases["off_topic"]])]

    shared = Toolbox(Store(), library, failures)
    assistant = Assistant(shared, ClaudeEngine(shared) if engine == "claude" else None)
    actions, grounded, unchanged = [], [], []
    before = shared.store.rows("SELECT * FROM scheduled")
    for c in cases["ask"]:
        a = await assistant.ask(c["q"])
        kinds = [p["kind"] for p in a["proposals"]]
        used = c.get("source") is None or c["source"] in [s["id"] for s in a["sources"]]
        rule_ok = "rule" not in c or any(SegmentRule(**p["rule"]) == SegmentRule(**c["rule"]) for p in a["proposals"] if p["kind"] == "segment")
        actions.append((c["q"], a["engine"] == engine and kinds == c.get("proposes", []) and used and rule_ok, f"{a['engine']} {kinds} {a['text'][:80]}"))
        grounded.append((c["q"], not a["check"]["missing"], str(a["check"]["missing"])))
        unchanged.append((c["q"], shared.store.rows("SELECT * FROM scheduled") == before and not shared.store.rows("SELECT 1 FROM segments"), "data changed"))
    out += [score("Right action for the question", actions), score("Every figure found in the data", grounded),
            score("Nothing changed without approval", unchanged)]
    cv = failures.cross_validate()
    out.append({"name": "Failure cause named correctly", "right": cv["right"], "total": cv["total"]})
    misses += [{"check": "Failure cause named correctly", "case": w["reply"], "got": w["got"]} for w in cv["wrong"]]
    return {"engine": engine, "scores": out, "misses": misses}


if __name__ == "__main__":
    args = argparse.ArgumentParser()
    args.add_argument("--engine", choices=["rules", "claude"], default="rules")
    args.add_argument("--save", action="store_true")
    opts = args.parse_args()
    report = asyncio.run(main(opts.engine))
    for r in report["scores"]:
        print(f"{r['right']:>3}/{r['total']:<3} {r['name']}")
    for m in report["misses"]:
        print("  miss:", m)
    if opts.save:
        (HERE / "latest.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
