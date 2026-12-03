# Author: YANG Jiahao
# Github: LayOneA
# Email: layonea134@gmail.com

from pathlib import Path

from lando.corpus import Corpus, render_evidence
from lando.models import Paper


def test_ingest_search_and_reindex(tmp_path: Path) -> None:
    source = tmp_path / "paper.md"
    source.write_text(
        """# Reliable Retrieval

Introduction

Retrieval augmented generation can fail when the knowledge base changes over time.

Experiments

We evaluate temporal reliability with a small controlled benchmark and exact match.
""",
        encoding="utf-8",
    )
    corpus = Corpus(tmp_path / "corpus")
    added = corpus.add_local([source])
    first_count = len(corpus.load_chunks())
    second_count = corpus.rebuild_index()

    assert len(added) == 1
    assert first_count > 0
    assert second_count == first_count
    results = corpus.search("temporal reliability benchmark")
    assert results
    rendered = render_evidence(results, 10_000)
    assert results[0].paper_id in rendered
    assert "Local file:" in rendered


def test_candidate_selection_is_balanced_across_sources() -> None:
    papers = [
        Paper(f"oa-{i}", f"OA {i}", [], None, None, None, None, "openalex")
        for i in range(3)
    ] + [
        Paper(f"ax-{i}", f"AX {i}", [], None, None, None, None, "arxiv")
        for i in range(3)
    ]
    selected = Corpus._round_robin_sources(papers, ["openalex", "arxiv"], 2)
    assert [paper.source for paper in selected] == ["openalex", "arxiv"]


def test_candidate_dedup_key_prefers_doi() -> None:
    first = Paper("one", "Different title", [], None, "https://doi.org/10.1/test", None, None, "crossref")
    second = Paper("two", "Another title", [], None, "10.1/TEST", None, None, "openalex")
    assert Corpus._dedup_key(first) == Corpus._dedup_key(second)

