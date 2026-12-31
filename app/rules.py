"""The no-key engine. It picks tools by keyword and fills short templates from their results."""
import json
import re

from .schemas import Draft, SegmentRule
from .seed import CITIES
from .tools import Run, Toolbox

WORDS = {"once": 1, "one": 1, "twice": 2, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6}
N, UNIT, NOT = r"(\d+|one|two|three|four|five|six)", r"(day|week|month)", r"(?:haven't|have not|hasn't|not|no|didn't|without)"


def _span(n: str, unit: str) -> int:
    return WORDS.get(n) or int(n) if unit == "day" else (WORDS.get(n) or int(n)) * {"week": 7, "month": 30}[unit]


def parse_rule(text: str) -> SegmentRule:
    """Plain words to a rule. Mirrors parse() in web/core.js."""
    s, r = text.lower().replace("’", "'"), {}
    if cities := [c for c in CITIES if c.lower() in s]:
        r["cities"] = cities
    if m := re.search(NOT + r"[^,.]{0,12}open[^,.]{0,24}?" + N + " " + UNIT, s):
        r["not_opened_for"] = _span(*m.groups())
    elif m := re.search(r"open[^,.]{0,24}?" + N + " " + UNIT, s):
        r["opened_within"] = _span(*m.groups())
    if m := re.search(NOT + r"[^,.]{0,12}(?:bought|ordered|buy|order|purchase)[^,.]{0,24}?" + N + " " + UNIT, s):
        r["not_ordered_for"] = _span(*m.groups())
    if re.search(r"never (bought|ordered|purchased)|no orders", s):
        r["max_orders"] = 0
    elif m := re.search(r"(?:bought|ordered|purchased)[^,.]{0,14}?\b(once|twice|\d+|two|three|four|five|six)\b(?! (?:day|week|month))", s):
        r["min_orders"] = WORDS.get(m[1]) or int(m[1])
    elif re.search(r"repeat (customers|buyers)|loyal", s):
        r["min_orders"] = 2
    elif re.search(r"customers|buyers|bought|ordered", s) and "not_ordered_for" not in r:
        r["min_orders"] = 1
    return SegmentRule(**r)


class RuleEngine:
    name = "rules"

    def __init__(self, toolbox: Toolbox):
        self.toolbox = toolbox

    def _use(self, run: Run, tool: str, **args):
        text, failed = self.toolbox.call(tool, args, run)
        if failed:
            raise ValueError(text)
        return json.loads(text)

    async def answer(self, question: str, history: list[dict], run: Run) -> str:
        s = question.lower().replace("’", "'")
        rule = parse_rule(question)
        if re.search(r"review|do first|do next", s):
            return self._review(run)
        if re.search(r"\b(draft|compose|write)\b", s):
            brief = re.sub(r"^.*?\b(draft|compose|write)\b( me)?( an?)?( email| campaign| newsletter)?( about| for| to announce)?\s*", "", question, flags=re.IGNORECASE)
            self._use(run, "propose_draft", brief=brief if len(brief) > 2 else question)
            return "I’ve set up a draft from your note. Open it to read the copy and choose who receives it."
        if re.search(r"\b(segment|find|who|list of|how many)\b", s) and rule.words():
            found = self._use(run, "find_segment", name=rule.words()[:60], rule=rule.model_dump(exclude_none=True))
            return f"{found['contacts']:,} contacts match: {found['rule']}."
        if re.search(r"\b(failed|failures?|bounced|not arriv\w*|didn't arrive)\b", s) and not re.search(r"\bwhat (is|does)|mean\b", s):
            items = self._use(run, "get_failures")
            worst = next((i for i in items if i["cause"] in ("Failed sign-in check", "Blocked")), items[0])
            return f"{worst['message']} needs attention first. Cause: {worst['cause'].lower()}. {worst['advice']}"
        if re.search(r"\bads?\b|banner|automation|welcome series|basket|win.?back", s):
            r = self._use(run, "get_ads_and_automations")
            if re.search(r"\bads?\b|banner", s):
                a = max(r["ads"], key=lambda a: float(a["click_rate"][:-1]))
                return f"{a['name']} works hardest. {a['click_rate']} of people who see it click, at {a['cost_per_click']} a click."
            best, weak = max(r["automations"], key=lambda a: float(a["bought_rate"][:-1])), min(r["automations"], key=lambda a: float(a["bought_rate"][:-1]))
            return f"{best['name']} sells best: {best['bought_rate']} of people who enter it go on to buy. {weak['name']} is weakest, at {weak['bought_rate']}."
        if re.search(r"\b(best time|what time|when should|reschedule|move|send time|schedule)\b", s):
            c = max(self._use(run, "get_schedule"), key=lambda c: c["gain"])
            if c["gain"] < 5:
                return "Every scheduled campaign already has the best free hour near its date."
            self._use(run, "propose_move", campaign_id=c["id"], day=c["best_day"], hour=c["best_hour"])
            return (f"{c['name']} has the most to gain. It is booked for {c['time']}, with {c['expected_opens']:,} opens expected. "
                    f"{c['best_time']} would bring about {c['expected_at_best']:,}.")
        if re.search(r"\b(results?|month|sales|perform\w*|worst|badly|harmattan|campaigns? do|doing)\b", s):
            r = self._use(run, "get_results", days=90 if re.search(r"90|three months|quarter", s) else 30)
            if re.search(r"why|worst|badly|harmattan|low", s):
                low = min(r["campaigns"], key=lambda c: float(c["open_rate"][:-1]))
                top = max(r["campaigns"], key=lambda c: float(c["open_rate"][:-1]))
                return (f"{low['name']} is the one that slipped. {low['open_rate']} opened it, against {top['open_rate']} for {top['name']}. "
                        f"They went out at different hours, {low['sent'][-5:]} and {top['sent'][-5:]}. Timing is the likeliest cause, though one campaign can’t prove it.")
            t = r["total"]
            return f"In the last {r['days']} days, {t['campaigns']} campaigns brought in {t['sales']}. {t['open_rate']} of emails were opened and {t['click_rate']} were clicked."
        self._use(run, "search_guides", query=question)
        if run.sources:
            return next(iter(run.sources.values()))["text"]
        return "The guides and your account data don’t cover that. Ask about results, send times, contacts, failed messages or how to reach the inbox."

    def _review(self, run: Run) -> str:
        low = min(self._use(run, "get_results")["campaigns"], key=lambda c: float(c["open_rate"][:-1]))
        failure = next(f for f in self._use(run, "get_failures") if f["cause"] == "Failed sign-in check")
        move = max(self._use(run, "get_schedule"), key=lambda c: c["gain"])
        if move["gain"] >= 5:
            self._use(run, "propose_move", campaign_id=move["id"], day=move["best_day"], hour=move["best_hour"])
        quiet = self._use(run, "find_segment", name="Quiet repeat customers", rule={"min_orders": 2, "not_opened_for": 60})
        return (f"First, fix delivery. {failure['message']} emails are failing a sign-in check. {failure['advice']}\n"
                f"Next, look at send times. {low['name']} had your lowest open rate, {low['open_rate']}, and went out at {low['sent'][-5:]}.\n"
                f"Then write to the {quiet['contacts']:,} repeat customers who haven’t opened in 60 days.")

    def draft(self, brief: str, tone: str) -> Draft:
        head, _, rest = re.sub(r"[.!]+$", "", brief.strip()).partition(", ")
        head, rest = head[:1].upper() + head[1:], rest.strip()
        opening = {"Warm": "We’ve been looking forward to showing you this.", "Direct": "Here is what’s new at Indigo Row.", "Playful": "Clear a hanger. You’ll need it."}[tone]
        teaser = {"Warm": "We saved you a first look.", "Direct": "Everything you need is inside.", "Playful": "Your wardrobe has been asking."}[tone]
        return Draft(subject=f"{head}: {rest}" if rest and len(brief) < 56 else head, preheader=teaser, heading=head,
                     body=[opening, rest[:1].upper() + rest[1:] + "." if rest else "Take a look while everything is still in stock."], cta="See the collection")
