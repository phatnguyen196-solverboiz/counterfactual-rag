from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, replace
from itertools import combinations
import json
import math
from pathlib import Path
import re


DATA = Path(__file__).resolve().parents[1] / "data"
MAX_CONTEXT = 12
DEFAULT_K = 8
CRITERIA = {
    "host": "Host approval",
    "hours": "Public borrowing hours",
    "steward": "Named steward",
}
DEFAULT_QUERY = "host approval public borrowing hours named steward"
SUMMARY = {
    "eligible": "Every required criterion is supported by the retrieved evidence.",
    "ineligible": "At least one required criterion has unopposed evidence of failure.",
    "unresolved": "The retrieved evidence leaves a criterion missing or disputed.",
}


@dataclass(frozen=True)
class Source:
    id: str
    case: str
    title: str
    text: str
    criterion: str | None = None
    supports: bool | None = None
    alternate: str | None = None

    def flipped(self) -> Source:
        if self.supports is None or self.alternate is None:
            raise ValueError(f"{self.id} has no counterfactual replacement")
        return replace(self, text=self.alternate, supports=not self.supports, alternate=self.text)


@dataclass(frozen=True)
class Case:
    id: str
    name: str
    note: str


@dataclass(frozen=True)
class Hit:
    source: Source
    score: float


@dataclass(frozen=True)
class Criterion:
    key: str
    status: str
    for_ids: tuple[str, ...]
    against_ids: tuple[str, ...]


@dataclass(frozen=True)
class Decision:
    verdict: str
    criteria: tuple[Criterion, ...]

    @property
    def answer(self) -> str:
        states = []
        for criterion in self.criteria:
            citations = " ".join(f"[{identifier}]" for identifier in criterion.for_ids + criterion.against_ids)
            states.append(f"{CRITERIA[criterion.key]} is {criterion.status} {citations}".rstrip())
        return f"{SUMMARY[self.verdict]} " + ". ".join(states) + "."


@dataclass(frozen=True)
class Impact:
    source: str
    without: str
    flipped: str | None


@dataclass(frozen=True)
class Restoration:
    source: str
    intervention: str
    verdict: str


@dataclass(frozen=True)
class Audit:
    baseline: Decision
    current: Decision
    hits: tuple[Hit, ...]
    removed: tuple[str, ...]
    flipped: tuple[str, ...]
    impacts: tuple[Impact, ...]
    proofs: tuple[tuple[str, ...], ...]
    breaks: tuple[tuple[str, ...], ...]
    restorations: tuple[Restoration, ...] = ()


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def tokenize(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.casefold())


class Lab:
    def __init__(self, corpus_path: Path = DATA / "corpus.json"):
        corpus = load_json(corpus_path)
        cases = [Case(**row) for row in corpus["cases"]]
        self.cases = {case.id: case for case in cases}
        self.sources = tuple(Source(**row) for row in corpus["sources"])
        if not cases or len(self.cases) != len(cases):
            raise ValueError("Corpus must contain unique case IDs")
        if len({source.id for source in self.sources}) != len(self.sources):
            raise ValueError("Corpus must contain unique source IDs")
        for source in self.sources:
            if source.case not in self.cases and source.case != "*":
                raise ValueError(f"Unknown case scope for {source.id}")
            if source.criterion is None:
                if source.supports is not None or source.alternate is not None:
                    raise ValueError(f"Noise source {source.id} has a verdict annotation")
            elif (source.criterion not in CRITERIA or type(source.supports) is not bool
                  or not source.alternate or source.case == "*"):
                raise ValueError(f"Source {source.id} has invalid evidence annotations")

        self._counts = {
            source.id: Counter(tokenize(f"{source.title} {source.text}")) for source in self.sources
        }

    def retrieve(self, case: str, query: str = DEFAULT_QUERY, top_k: int = DEFAULT_K) -> tuple[Hit, ...]:
        if case not in self.cases:
            raise ValueError(f"Unknown case: {case}")
        if not 1 <= top_k <= MAX_CONTEXT:
            raise ValueError(f"Top k must be between 1 and {MAX_CONTEXT}")
        terms = set(tokenize(query))
        scoped = [source for source in self.sources if source.case in {case, "*"}]
        if not terms or not scoped:
            return ()
        terms = sorted(terms)
        token_counts = [self._counts[source.id] for source in scoped]
        average_length = sum(counts.total() for counts in token_counts) / len(scoped)
        if not average_length:
            return ()
        idfs = {}
        for term in terms:
            frequency = sum(term in counts for counts in token_counts)
            idfs[term] = math.log1p((len(scoped) - frequency + 0.5) / (frequency + 0.5))
        k1, b = 1.2, 0.75
        hits = []
        for source, counts in zip(scoped, token_counts):
            norm = k1 * (1 - b + b * counts.total() / average_length)
            score = sum(idfs[term] * counts[term] * (k1 + 1) / (counts[term] + norm) for term in terms)
            if score:
                hits.append(Hit(source, score))
        return tuple(sorted(hits, key=lambda hit: (-hit.score, hit.source.id))[:top_k])

    def audit(self, case: str, query: str = DEFAULT_QUERY, top_k: int = DEFAULT_K,
              removed: tuple[str, ...] = (), flipped: tuple[str, ...] = ()) -> Audit:
        hits = self.retrieve(case, query, top_k)
        original = tuple(hit.source for hit in hits)
        by_id = {source.id: source for source in original}
        removed_ids, flipped_ids = set(removed), set(flipped)
        if removed_ids & flipped_ids:
            raise ValueError("A source cannot be removed and flipped in the same replay")
        edited = removed_ids | flipped_ids
        unknown = edited - by_id.keys()
        if unknown:
            raise ValueError("Sources outside the retrieved context: " + ", ".join(sorted(unknown)))
        modified = tuple(
            source.flipped() if source.id in flipped_ids else source
            for source in original if source.id not in removed_ids
        )
        baseline = decide(original)
        current = decide(modified)
        impacts = []
        for source in original:
            remainder = tuple(item for item in original if item.id != source.id)
            replacement = None
            if source.supports is not None:
                replacement = decide((*remainder, source.flipped())).verdict
            impacts.append(Impact(source.id, decide(remainder).verdict, replacement))
        proofs, breaks = intervention_sets(modified, current.verdict)
        restorations = []
        for identifier in sorted(edited):
            remaining = tuple(source for source in modified if source.id != identifier)
            intervention = "removed" if identifier in removed_ids else "replaced"
            restored = decide((*remaining, by_id[identifier]))
            restorations.append(Restoration(identifier, intervention, restored.verdict))
        return Audit(baseline, current, hits, tuple(sorted(removed_ids)), tuple(sorted(flipped_ids)),
                     tuple(impacts), proofs, breaks, tuple(restorations))


def decide(sources: tuple[Source, ...], *, rank_first: bool = False) -> Decision:
    criteria = []
    for key in CRITERIA:
        evidence = [source for source in sources if source.criterion == key]
        if rank_first:
            evidence = evidence[:1]
        support = tuple(sorted(source.id for source in evidence if source.supports is True))
        opposition = tuple(sorted(source.id for source in evidence if source.supports is False))
        if support and opposition:
            status = "disputed"
        elif support:
            status = "supported"
        elif opposition:
            status = "failed"
        else:
            status = "missing"
        criteria.append(Criterion(key, status, support, opposition))
    states = {criterion.status for criterion in criteria}
    if "failed" in states:
        verdict = "ineligible"
    elif states == {"supported"}:
        verdict = "eligible"
    else:
        verdict = "unresolved"
    return Decision(verdict, tuple(criteria))


def intervention_sets(sources: tuple[Source, ...], verdict: str):
    """Enumerate inclusion-minimal proofs and minimum-cardinality verdict breaks."""
    facts = tuple(sorted((s for s in sources if s.criterion), key=lambda s: s.id))
    disputed = {criterion.key for criterion in decide(facts).criteria if criterion.status == "disputed"}
    proofs: list[frozenset[str]] = []
    breaks: list[tuple[str, ...]] = []
    verdicts = {}

    def classify(kept: tuple[Source, ...]) -> str:
        key = frozenset(source.id for source in kept)
        if key not in verdicts:
            verdicts[key] = decide(kept).verdict
        return verdicts[key]

    for size in range(1, len(facts) + 1):
        find_breaks = not breaks
        for subset in combinations(facts, size):
            identifiers = frozenset(source.id for source in subset)
            admissible = all(source.criterion not in disputed for source in subset)
            if verdict != "unresolved" and admissible and not any(proof <= identifiers for proof in proofs):
                if classify(subset) == verdict:
                    proofs.append(identifiers)
            if find_breaks:
                kept = tuple(source for source in facts if source.id not in identifiers)
                if classify(kept) != verdict:
                    breaks.append(tuple(sorted(identifiers)))
        if verdict == "unresolved" and breaks:
            break
    return tuple(tuple(sorted(proof)) for proof in proofs), tuple(breaks)
