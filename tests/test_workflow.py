# Author: YANG Jiahao
# Github: LayOneA
# Email: layonea134@gmail.com

import json
from pathlib import Path

import lando.workflow as workflow_module
from lando.contracts import ContractError, validate_contract
from lando.corpus import Corpus
from lando.evidence import CitationVerifier, build_evidence_bundle
from lando.models import AppConfig, ProviderConfig, WorkflowConfig
from lando.workflow import ResearchWorkflow


class SmartFakeProvider:
    def __init__(self, paper_id: str, reviewer: bool = False) -> None:
        self.paper_id = paper_id
        self.reviewer = reviewer
        self.calls: list[tuple[str, str]] = []

    @property
    def evidence(self) -> list[dict]:
        return [
            {
                "claim": "Temporal retrieval can fail after corpus updates.",
                "paper_id": self.paper_id,
                "page": None,
                "quote": "Temporal retrieval systems fail under corpus updates.",
            }
        ]

    def generate(self, system: str, prompt: str) -> str:
        self.calls.append((system, prompt))
        if "Normalize a user's" in system:
            return json.dumps(
                {
                    "topic": "Temporal retrieval reliability",
                    "research_questions": ["How can stale evidence be detected?"],
                    "constraints": ["Two GPUs"],
                    "contribution_types": ["empirical"],
                    "excluded_directions": [],
                    "success_criteria": ["Beat a recency baseline"],
                }
            )
        if "Plan a broad" in system or "receive only the submitted proposal" in system:
            return json.dumps(
                {
                    "queries": ["temporal retrieval corpus updates"],
                    "synonyms": ["stale evidence"],
                    "adjacent_communities": ["continual learning"],
                }
            )
        if "Build a structured landscape" in system:
            return json.dumps(
                {
                    "problem_definitions": [{"name": "stale retrieval"}],
                    "approach_families": [{"name": "temporal indexing"}],
                    "datasets": [{"name": "controlled temporal split"}],
                    "metrics": [{"name": "stale evidence rate"}],
                    "conflicts": [],
                    "failure_modes": [{"name": "corpus update"}],
                    "gaps": [{"name": "cheap stale-evidence detection"}],
                    "evidence": self.evidence,
                    "coverage_limitations": ["One local paper"],
                }
            )
        if "Generate diverse candidate" in system:
            ideas = []
            for index in range(3):
                ideas.append(
                    {
                        "idea_id": f"idea-{index + 1}",
                        "title": f"Temporal reliability idea {index + 1}",
                        "problem": "Stale evidence",
                        "hypothesis": "Update age predicts failure",
                        "method": "Age-aware score",
                        "experiment": "Controlled temporal split",
                        "novelty_case": "Tests an underexplored mechanism",
                        "feasibility": "One week pilot",
                        "risks": ["Age may not predict errors"],
                    }
                )
            return json.dumps(
                {
                    "ideas": ideas,
                    "selection_rationale": "Idea 1 is most falsifiable",
                    "selected_idea_id": "idea-1",
                }
            )
        if "Independently review" in system:
            return json.dumps(
                {
                    "verdict": "potentially novel",
                    "confidence": "low due to limited corpus",
                    "collisions": [
                        {
                            "classification": "partial",
                            "paper_id": self.paper_id,
                            "overlap": "Temporal retrieval",
                            "difference": "Age-aware scoring",
                        }
                    ],
                    "likely_failure": {
                        "stage": "core hypothesis",
                        "reason": "Age may be weakly correlated",
                        "impact": "Method has no signal",
                        "test": "Measure correlation",
                        "fallback": "Use provenance features",
                    },
                    "pilot": {
                        "hypothesis": "Age predicts stale evidence",
                        "minimum_data": "100 queries",
                        "baseline": "Recency only",
                        "procedure": "Run one temporal split",
                        "metric": "AUROC",
                        "resources": "One GPU-hour",
                        "go": "AUROC >= 0.65",
                        "no_go": "AUROC < 0.55",
                    },
                    "methodology_concerns": [{"concern": "Temporal leakage"}],
                    "required_revisions": ["Add a leakage control"],
                    "evidence": self.evidence,
                    "search_queries": ["temporal retrieval corpus updates"],
                    "coverage_limitations": ["One local paper"],
                }
            )
        if "Write one complete" in system or "Revise the submitted" in system:
            return json.dumps(self._proposal())
        raise AssertionError(f"Unexpected system prompt: {system[:80]}")

    def _proposal(self) -> dict:
        return {
            "title": "Age-aware stale evidence detection",
            "problem": "Retrieval results become stale after corpus updates.",
            "importance": "Stale evidence reduces answer reliability.",
            "closest_work": [
                {
                    "paper_id": self.paper_id,
                    "overlap": "Temporal retrieval failures",
                    "difference": "Age-aware scoring",
                }
            ],
            "gap": "No cheap detection mechanism is established.",
            "hypothesis": "Document age predicts stale evidence.",
            "method": {
                "overview": "Age-aware retrieval score",
                "components": ["age feature", "calibrator"],
                "mechanism": "Down-weight likely stale evidence",
            },
            "experiment": {
                "data": ["Controlled temporal split"],
                "baselines": ["BM25", "recency only"],
                "metrics": ["AUROC", "answer accuracy"],
                "ablations": ["without age"],
                "procedure": "Update corpus and measure stale retrieval",
            },
            "expected_contributions": ["A falsifiable reliability analysis"],
            "pilot": {
                "hypothesis": "Age predicts errors",
                "minimum_data": "100 queries",
                "baseline": "Recency only",
                "procedure": "One temporal split",
                "metric": "AUROC",
                "resources": "One GPU-hour",
            },
            "go_no_go": {"go": "AUROC >= 0.65", "no_go": "AUROC < 0.55"},
            "resources": {
                "compute": "Two GPUs",
                "data": "One public corpus",
                "people": "One researcher",
                "time": "Six months",
            },
            "risks": [{"risk": "Weak temporal signal", "mitigation": "Add provenance"}],
            "evidence": self.evidence,
            "coverage_limitations": ["One local paper"],
        }


def test_contract_rejects_incomplete_proposal() -> None:
    try:
        validate_contract("proposal", {"title": "Incomplete"})
    except ContractError as exc:
        assert "missing field" in str(exc)
    else:
        raise AssertionError("Incomplete proposal should fail")


def test_citation_verifier_rejects_invented_quote(tmp_path: Path) -> None:
    source = tmp_path / "paper.md"
    source.write_text("Introduction\n\nReal local sentence with enough words.", encoding="utf-8")
    corpus = Corpus(tmp_path / "corpus")
    paper = corpus.add_local([source])[0]
    artifact = {"evidence": [{"claim": "x", "paper_id": paper.paper_id, "page": None, "quote": "Invented quote that is not present."}]}
    result = CitationVerifier(corpus).verify(artifact, [paper.paper_id])
    assert not result["valid"]
    assert "not found" in result["errors"][0]


def test_complete_workflow_revises_and_rechecks_blindly(tmp_path: Path, monkeypatch) -> None:
    source = tmp_path / "paper.md"
    source.write_text(
        "Introduction\n\nTemporal retrieval systems fail under corpus updates.\n\n"
        "Experiments\n\nA controlled temporal split reveals stale evidence.",
        encoding="utf-8",
    )
    corpus = Corpus(tmp_path / "corpus")
    paper = corpus.add_local([source])[0]
    writer = SmartFakeProvider(paper.paper_id)
    reviewer_b = SmartFakeProvider(paper.paper_id, reviewer=True)
    reviewer_c = SmartFakeProvider(paper.paper_id, reviewer=True)
    providers = {"writer": writer, "review-b": reviewer_b, "review-c": reviewer_c}
    monkeypatch.setattr(
        workflow_module, "create_provider", lambda provider, model, retries=3: providers[provider]
    )
    config = AppConfig(
        writer=ProviderConfig("writer", "w"),
        reviewers=[
            ProviderConfig("review-b", "b", name="B"),
            ProviderConfig("review-c", "c", name="C"),
        ],
        workflow=WorkflowConfig(
            chunks_per_query=2,
            max_context_chars=20_000,
            candidate_ideas=3,
            revision_rounds=1,
            sources=[],
        ),
    )
    paths = ResearchWorkflow(tmp_path, config).run(
        "Study reliable temporal retrieval.", acquire=False, run_name="test-run"
    )

    assert paths.final_proposal.exists()
    assert paths.report.exists()
    assert (paths.root / "proposal-verification.json").exists()
    assert (paths.root / "review-aggregate-1.json").exists()
    assert json.loads((paths.root / "state.json").read_text())["status"] == "complete"
    ideas = json.loads((paths.root / "ideas.json").read_text())
    assert len(ideas["ideas"]) == 3
    for reviewer in (reviewer_b, reviewer_c):
        combined = "\n".join(prompt for _, prompt in reviewer.calls)
        assert "Age-aware stale evidence detection" in combined
        assert "VALIDATED LANDSCAPE" not in combined
    call_count = len(writer.calls) + len(reviewer_b.calls) + len(reviewer_c.calls)
    ResearchWorkflow(tmp_path, config).run(
        "Study reliable temporal retrieval.",
        acquire=False,
        run_name="test-run",
        resume=True,
    )
    assert len(writer.calls) + len(reviewer_b.calls) + len(reviewer_c.calls) == call_count


def test_bundle_never_includes_partial_paper(tmp_path: Path) -> None:
    source = tmp_path / "paper.md"
    source.write_text("Introduction\n\n" + "reliability evidence " * 200, encoding="utf-8")
    corpus = Corpus(tmp_path / "corpus")
    paper = corpus.add_local([source])[0]
    bundle = build_evidence_bundle(corpus, ["reliability"], 2, 100)
    assert paper.paper_id not in bundle.included_papers
    assert bundle.skipped_papers
