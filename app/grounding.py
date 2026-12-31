"""Finds figures in an answer that don't appear in what the assistant was given."""
import re

NUMBER = re.compile(r"\d+(?:\.\d+)?")


def _numbers(text: str) -> list[tuple[float, bool]]:
    text = re.sub(r"(?<=\d),(?=\d{3})", "", text)
    return [(float(n), "." in n) for n in NUMBER.findall(text)]


def check(answer: str, evidence: str) -> dict:
    known = [n for n, _ in _numbers(evidence)]
    answer = re.sub(r"\b\d{1,2}:\d{2}\b", "", answer)
    figures = {n: dec for n, dec in _numbers(answer) if n > 10 or dec}
    missing = [n for n, dec in figures.items() if not any(abs(n - k) <= (0.051 if dec else 0.5) for k in known)]
    return {"figures": len(figures), "missing": [f"{n:g}" for n in missing]}
