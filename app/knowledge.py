"""Document search: Markdown guides, embedded with MiniLM and stored in Qdrant.

Qdrant finds candidates by meaning. Shared words then break near ties, which helps with short
questions and exact terms such as header names.
"""
import os
import re
from dataclasses import asdict, dataclass
from pathlib import Path

from qdrant_client import QdrantClient
from qdrant_client.models import Distance, PointStruct, VectorParams

from .embedder import MiniLM

FOLDER = Path(__file__).parent.parent / "knowledge"
COLLECTION = "guides"
MIN_SCORE = 0.2  # below this, the guides are treated as not covering the question
WORD_WEIGHT = 0.3


@dataclass(frozen=True)
class Passage:
    id: str
    guide: str
    heading: str
    text: str
    url: str = ""
    score: float = 0.0


STOP = {"a", "an", "and", "are", "at", "be", "can", "do", "does", "for", "from", "get", "how", "i", "if", "in", "is", "it", "me", "my", "of", "on", "or", "our", "should", "someone", "that", "the", "this", "to", "us", "we", "what", "when", "who", "why", "will", "with", "you", "your"}


def words(text: str) -> set[str]:
    found = re.findall(r"[a-z0-9]+(?:\.\d+)*", text.lower())
    return {re.sub(r"(ings?|ers?|ed|es|s|e)$", "", w) if len(w) > 3 else w for w in found if w not in STOP}


def load(folder: Path = FOLDER) -> list[Passage]:
    """One passage per heading, so each search result makes sense by itself."""
    out = []
    for path in sorted(folder.glob("*.md")):
        head, *parts = re.split(r"^## ", path.read_text(encoding="utf-8"), flags=re.MULTILINE)
        guide = head.splitlines()[0].removeprefix("# ").strip()
        url = re.search(r"^Source: (\S+)", head, re.MULTILINE)
        for i, part in enumerate(parts):
            heading, _, text = part.partition("\n")
            out.append(Passage(f"{path.stem}-{i + 1}", guide, heading.strip(), text.strip(), url[1] if url else ""))
    return out


class Library:
    def __init__(self, embedder: MiniLM, passages: list[Passage] | None = None, url: str | None = None):
        self.passages = passages or load()
        corpus = [f"{p.guide}. {p.heading}. {p.text}" for p in self.passages]
        self.embedder = embedder
        vectors = self.embedder.embed(corpus)
        url = url or os.getenv("QDRANT_URL")
        self.client = QdrantClient(url=url) if url else QdrantClient(":memory:")
        if self.client.collection_exists(COLLECTION):
            self.client.delete_collection(COLLECTION)
        self.client.create_collection(COLLECTION, VectorParams(size=len(vectors[0]), distance=Distance.COSINE))
        self.client.upsert(COLLECTION, [PointStruct(id=i, vector=v, payload=asdict(p))
                                        for i, (v, p) in enumerate(zip(vectors, self.passages))])

    def search(self, query: str, limit: int = 3) -> list[Passage]:
        """Passages above the score floor, best first. Empty when the guides don't cover the question."""
        asked = words(query)
        hits = self.client.query_points(COLLECTION, query=self.embedder.embed([query])[0], limit=8,
                                        score_threshold=MIN_SCORE).points
        found = [Passage(**(h.payload | {"score": round(h.score + WORD_WEIGHT * self._shared(asked, h.payload), 3)})) for h in hits]
        return sorted(found, key=lambda p: -p.score)[:limit]

    @staticmethod
    def _shared(asked: set[str], passage: dict) -> float:
        return len(asked & words(f"{passage['guide']} {passage['heading']} {passage['text']}")) / max(1, len(asked))
