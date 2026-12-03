# Author: YANG Jiahao
# Github: LayOneA
# Email: layonea134@gmail.com

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .corpus import Corpus, render_evidence
from .models import Chunk


@dataclass
class EvidenceBundle:
    text: str
    included_papers: list[str] = field(default_factory=list)
    skipped_papers: list[dict[str, Any]] = field(default_factory=list)
    queries: list[str] = field(default_factory=list)
    characters: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "queries": self.queries,
            "included_papers": self.included_papers,
            "skipped_papers": self.skipped_papers,
            "characters": self.characters,
        }


def build_evidence_bundle(
    corpus: Corpus,
    queries: list[str],
    chunks_per_query: int,
    max_chars: int,
) -> EvidenceBundle:
    ranked_paper_ids: list[str] = []
    for query in queries:
        for hit in corpus.search(query, chunks_per_query):
            if hit.paper_id not in ranked_paper_ids:
                ranked_paper_ids.append(hit.paper_id)

    chunks_by_paper: dict[str, list[Chunk]] = {}
    for chunk in corpus.load_chunks():
        chunks_by_paper.setdefault(chunk.paper_id, []).append(chunk)

    included_chunks: list[Chunk] = []
    included_papers: list[str] = []
    skipped: list[dict[str, Any]] = []
    used = 0
    for paper_id in ranked_paper_ids:
        paper_chunks = chunks_by_paper.get(paper_id, [])
        paper_text = render_evidence(paper_chunks, 1_000_000_000)
        size = len(paper_text)
        if not paper_chunks:
            skipped.append({"paper_id": paper_id, "reason": "no parsed full text"})
            continue
        if used + size > max_chars:
            skipped.append(
                {
                    "paper_id": paper_id,
                    "reason": "complete paper exceeds remaining context budget",
                    "characters": size,
                }
            )
            continue
        included_chunks.extend(paper_chunks)
        included_papers.append(paper_id)
        used += size
    return EvidenceBundle(
        text=render_evidence(included_chunks, max_chars),
        included_papers=included_papers,
        skipped_papers=skipped,
        queries=queries,
        characters=used,
    )


class CitationVerifier:
    def __init__(self, corpus: Corpus) -> None:
        self.corpus = corpus
        self.papers = {paper.paper_id: paper for paper in corpus.load_manifest()}
        self.chunks = corpus.load_chunks()

    def verify(self, artifact: dict[str, Any], included_papers: list[str]) -> dict[str, Any]:
        evidence = artifact.get("evidence", [])
        errors: list[str] = []
        warnings: list[str] = []
        verified = []
        if not evidence:
            errors.append("artifact contains no evidence entries")
        for index, entry in enumerate(evidence):
            prefix = f"evidence[{index}]"
            if not isinstance(entry, dict):
                errors.append(f"{prefix} must be an object")
                continue
            missing = [key for key in ("claim", "paper_id", "quote") if not entry.get(key)]
            if missing:
                errors.append(f"{prefix} missing: {', '.join(missing)}")
                continue
            paper_id = str(entry["paper_id"])
            if paper_id not in self.papers:
                errors.append(f"{prefix} references unknown paper_id: {paper_id}")
                continue
            if paper_id not in included_papers:
                errors.append(f"{prefix} cites a paper not supplied in this model call: {paper_id}")
                continue
            page = entry.get("page")
            candidates = [chunk for chunk in self.chunks if chunk.paper_id == paper_id]
            if page is not None:
                candidates = [chunk for chunk in candidates if chunk.page == page]
                if not candidates:
                    errors.append(f"{prefix} references a missing page: {paper_id} page {page}")
                    continue
            quote = self._normalize(str(entry["quote"]))
            if not quote or not any(quote in self._normalize(chunk.text) for chunk in candidates):
                errors.append(f"{prefix} quote was not found in the referenced local text")
                continue
            if len(quote.split()) < 4:
                warnings.append(f"{prefix} quote is too short to be distinctive")
            verified.append(
                {
                    "claim": entry["claim"],
                    "paper_id": paper_id,
                    "page": page,
                    "quote": entry["quote"],
                }
            )
        evidenced_papers = {entry["paper_id"] for entry in verified}
        for field in ("closest_work", "collisions"):
            for index, entry in enumerate(artifact.get(field, [])):
                if not isinstance(entry, dict) or entry.get("classification") == "none":
                    continue
                paper_id = entry.get("paper_id")
                if paper_id and paper_id not in evidenced_papers:
                    errors.append(
                        f"{field}[{index}] references {paper_id} without a verified evidence entry"
                    )
        return {
            "valid": not errors,
            "errors": errors,
            "warnings": warnings,
            "verified_evidence": verified,
            "included_papers": included_papers,
            "semantic_support_note": (
                "Quote integrity is verified deterministically; whether each quote semantically "
                "supports its claim still requires independent review or human judgment."
            ),
        }

    @staticmethod
    def _normalize(value: str) -> str:
        return re.sub(r"\s+", " ", value).strip().lower()


def save_verification(path: Path, result: dict[str, Any]) -> None:
    path.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
