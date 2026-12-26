"""BM25 search over the help articles, using only the standard library."""

import json
import math
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"

STOPWORDS = frozenset(
    "a about am an and any are as at be been but by can could did do does for "
    "from get have has hello hey hi how i if in is it its like me my need of on "
    "or our please so some than thanks that the their them then there these they "
    "this to us want was we what when where which who will with would you your".split()
)

SYNONYMS = {
    "price": "cost",
    "much": "cost",
    "rental": "rent",
    "hire": "rent",
    "puncture": "flat",
    "tire": "tyre",
    "fix": "repair",
    "opening": "open",
}


@dataclass(frozen=True)
class Article:
    id: str
    topic: str
    question: str
    answer: str


def load_articles(path: Path = DATA / "help_articles.json") -> list[Article]:
    with open(path, encoding="utf-8") as handle:
        return [Article(**item) for item in json.load(handle)]


def tokenize(text: str) -> list[str]:
    words = re.findall(r"[a-z0-9]+", text.lower())
    words = (w for w in words if w not in STOPWORDS)
    words = (w[:-1] if len(w) > 3 and w.endswith("s") else w for w in words)
    return [SYNONYMS.get(w, w) for w in words]


def search(query: str, articles: list[Article], min_coverage: float = 0.2) -> list[Article]:
    """Best matches first, at most three.

    Coverage is the share of the query's words, weighted by rarity, that an
    article contains. Below min_coverage the article is not offered.
    """
    docs = [Counter(tokenize(f"{a.question} {a.answer}")) for a in articles]
    average = sum(sum(d.values()) for d in docs) / len(docs)
    terms = sorted(set(tokenize(query)))  # sorted, so results never depend on set order

    def idf(term):
        found = sum(term in d for d in docs)
        return math.log(1 + (len(docs) - found + 0.5) / (found + 0.5))

    total = sum(idf(t) for t in terms)
    ranked = []
    for article, doc in zip(articles, docs):
        shared = [t for t in terms if t in doc]
        if not shared or sum(idf(t) for t in shared) / total < min_coverage:
            continue
        norm = 1.5 * (0.25 + 0.75 * sum(doc.values()) / average)
        score = sum(idf(t) * doc[t] * 2.5 / (doc[t] + norm) for t in shared)
        ranked.append((score, article))
    ranked.sort(key=lambda pair: (-pair[0], pair[1].id))
    return [article for _, article in ranked[:3]]
