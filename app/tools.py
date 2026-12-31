"""What the assistant can do. Read tools run at once. Change tools only create a proposal."""
import json
from collections.abc import Callable
from dataclasses import asdict, dataclass, field

from pydantic import BaseModel, ValidationError

from . import schemas as s
from . import seed
from .bounces import FailureSorter
from .knowledge import Library
from .store import Store


@dataclass
class Run:
    """Everything one question used and produced."""
    steps: list[str] = field(default_factory=list)
    sources: dict[str, dict] = field(default_factory=dict)
    proposals: list[dict] = field(default_factory=list)
    evidence: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    args: type[BaseModel]
    run: Callable[[BaseModel, Run], object]


class Toolbox:
    def __init__(self, store: Store, library: Library, failures: FailureSorter):
        self.store, self.library, self.failures = store, library, failures
        self.tools = {t.name: t for t in [
            Tool("search_guides", "Search the sending guides (authentication, spam, bounces, warm-up, list care, API and SMTP). Use for any how or why question about sending email.", s.SearchGuides, self._search),
            Tool("get_results", "Campaign results for the last 30 or 90 days, with totals.", s.GetResults, self._results),
            Tool("get_schedule", "Scheduled campaigns with expected opens and the best time for each.", s.GetSchedule, self._schedule),
            Tool("get_failures", "Recent failed messages, each with a cause and advice.", s.GetFailures, self._failures),
            Tool("get_ads_and_automations", "Display ad and automation results for the last 30 days.", s.GetAdsAndAutomations, self._ads),
            Tool("find_segment", "Count contacts matching a rule and propose saving them.", s.FindSegment, self._segment),
            Tool("propose_move", "Propose a new time for a scheduled campaign. A person approves it.", s.ProposeMove, self._move),
            Tool("propose_draft", "Propose an email draft from a one-sentence brief.", s.ProposeDraft, self._draft),
        ]}

    def call(self, name: str, args: dict, run: Run) -> tuple[str, bool]:
        """Returns (result, is_error). Bad input is explained so the model can correct itself."""
        tool = self.tools.get(name)
        if not tool:
            return f"There is no tool called {name}", True
        try:
            result = json.dumps(tool.run(tool.args.model_validate(args), run), ensure_ascii=False)
        except (ValidationError, ValueError, LookupError) as e:
            return str(e), True
        run.evidence.append(result)
        return result, False

    def _search(self, a: s.SearchGuides, run: Run):
        hits = self.library.search(a.query)
        run.steps.append(f"Searched the guides, {len(hits)} passage{'s' * (len(hits) != 1)} found")
        run.sources |= {p.id: asdict(p) for p in hits}
        return [{"id": p.id, "heading": p.heading, "text": p.text} for p in hits] or "Nothing in the guides covers this."

    def _results(self, a: s.GetResults, run: Run):
        run.steps.append(f"Read {a.days} days of results")
        return self.store.results(a.days)

    def _schedule(self, a: s.GetSchedule, run: Run):
        run.steps.append("Compared send times")
        return self.store.scheduled()

    def _failures(self, a: s.GetFailures, run: Run):
        run.steps.append("Sorted recent failures by cause")
        return self.failures.recent()

    def _ads(self, a: s.GetAdsAndAutomations, run: Run):
        run.steps.append("Read ad and automation results")
        return {"ads": [{"name": n, "impressions": i, "clicks": c, "click_rate": f"{c / i:.2%}", "cost_per_click": f"₦{k * 1000 / c:.0f}"} for n, i, c, k in seed.ADS],
                "automations": [{"name": n, "entered": e, "opened": o, "clicked": c, "bought": b, "bought_rate": f"{b / e:.1%}"} for n, e, o, c, b in seed.AUTOMATIONS]}

    def _segment(self, a: s.FindSegment, run: Run):
        if not a.rule.words():
            raise ValueError("Give at least one condition")
        size = self.store.count(a.rule)
        run.steps.append("Counted matching contacts")
        run.proposals.append(self.store.propose("segment", {"name": a.name, "rule": a.rule.model_dump(exclude_none=True), "size": size, "words": a.rule.words()}))
        return {"contacts": size, "rule": a.rule.words()}

    def _move(self, a: s.ProposeMove, run: Run):
        c = next((c for c in self.store.scheduled() if c["id"] == a.campaign_id), None)
        if not c:
            raise LookupError(f"No campaign {a.campaign_id}")
        time, opens = self.store.label(a.day, a.hour), round(self.store.expected(c, a.day, a.hour))
        run.steps.append("Prepared a new send time")
        run.proposals.append(self.store.propose("move", {"campaign_id": c["id"], "name": c["name"], "day": a.day, "hour": a.hour, "time": time}))
        return {"campaign": c["name"], "time": time, "expected_opens": opens, "status": "waiting for approval"}

    def _draft(self, a: s.ProposeDraft, run: Run):
        run.steps.append("Prepared a draft brief")
        run.proposals.append(self.store.propose("draft", {"brief": a.brief}))
        return "The draft is ready to open."
