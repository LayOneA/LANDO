# Author: YANG Jiahao
# Github: LayOneA
# Email: layonea134@gmail.com

from __future__ import annotations

import json
import hashlib
import re
import shutil
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from dataclasses import asdict
from typing import Any

from .config import load_config
from .contracts import (
    ContractError,
    load_contract,
    parse_json_object,
    render_markdown,
    save_contract,
    validate_contract,
)
from .corpus import Corpus
from .evidence import CitationVerifier, EvidenceBundle, build_evidence_bundle, save_verification
from .models import AppConfig, ProviderConfig, RunPaths
from .prompts import (
    BRIEF_SYSTEM,
    IDEAS_SYSTEM,
    LANDSCAPE_SYSTEM,
    PROPOSAL_SYSTEM,
    REVIEW_QUERY_SYSTEM,
    REVIEW_SYSTEM,
    REVISION_SYSTEM,
    SEARCH_PLANNER_SYSTEM,
)
from .providers import LLMProvider, create_provider


def collect_evidence(
    corpus: Corpus, queries: list[str], chunks_per_query: int, max_chars: int
) -> str:
    """Compatibility wrapper returning complete-paper evidence text."""
    return build_evidence_bundle(corpus, queries, chunks_per_query, max_chars).text


class RunState:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.data = {"status": "running", "stages": {}, "errors": []}
        if path.exists():
            self.data = json.loads(path.read_text(encoding="utf-8"))

    def stage(self, name: str, status: str, **metadata: Any) -> None:
        self.data["stages"][name] = {
            "status": status,
            "updated_at": datetime.now(timezone.utc).isoformat(),
            **metadata,
        }
        self.save()

    def bind_inputs(self, input_hash: str) -> None:
        existing = self.data.get("input_hash")
        if existing and existing != input_hash:
            raise ValueError("Cannot resume: research brief or configuration has changed")
        self.data["input_hash"] = input_hash
        self.save()

    def is_complete(self, name: str) -> bool:
        return self.data.get("stages", {}).get(name, {}).get("status") == "complete"

    def error(self, stage: str, error: Exception) -> None:
        self.data["status"] = "failed"
        self.data["errors"].append({"stage": stage, "error": str(error)})
        self.save()

    def complete(self) -> None:
        self.data["status"] = "complete"
        self.data["completed_at"] = datetime.now(timezone.utc).isoformat()
        self.save()

    def save(self) -> None:
        self.path.write_text(json.dumps(self.data, indent=2), encoding="utf-8")


class ResearchWorkflow:
    def __init__(self, project: Path, config: AppConfig) -> None:
        self.project = project
        self.config = config
        self.corpus = Corpus(project / "corpus")

    @classmethod
    def from_config(cls, project: Path, config_path: Path) -> "ResearchWorkflow":
        return cls(project, load_config(config_path))

    def run(
        self,
        brief: str,
        acquire: bool = True,
        run_name: str | None = None,
        resume: bool = False,
    ) -> RunPaths:
        writer = create_provider(
            self.config.writer.provider,
            self.config.writer.model,
            self.config.workflow.request_retries,
        )
        run_name = run_name or datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        paths = RunPaths.create(self.project / "runs" / run_name)
        state = RunState(paths.root / "state.json")
        fingerprint = hashlib.sha256(
            json.dumps(
                {"brief": brief.strip(), "config": asdict(self.config)},
                sort_keys=True,
            ).encode("utf-8")
        ).hexdigest()
        state.bind_inputs(fingerprint)
        if resume and paths.brief.exists() and paths.brief.read_text(encoding="utf-8").strip() != brief.strip():
            raise ValueError("Cannot resume with a different research brief")
        paths.brief.write_text(brief.strip() + "\n", encoding="utf-8")
        current_stage = "brief"
        try:
            normalized = self._contract_stage(
                paths.root / "brief.json",
                "brief",
                writer,
                BRIEF_SYSTEM,
                f"USER RESEARCH REQUEST:\n{brief}",
                resume,
            )
            self._write_markdown(paths.root / "brief-normalized.md", "Research Brief", normalized)
            state.stage(current_stage, "complete")

            current_stage = "search-plan"
            search_plan = self._contract_stage(
                paths.root / "search-plan.json",
                "search_plan",
                writer,
                SEARCH_PLANNER_SYSTEM,
                f"NORMALIZED RESEARCH BRIEF:\n{json.dumps(normalized, indent=2)}",
                resume,
            )
            queries = self._all_queries(search_plan)
            state.stage(current_stage, "complete", queries=len(queries))

            current_stage = "acquisition"
            if acquire and not (resume and state.is_complete(current_stage)):
                self._acquire(queries)
            if not self.corpus.load_chunks():
                raise RuntimeError("No indexed full text is available")
            self._save_coverage(paths.root / "corpus-coverage.json")
            state.stage(current_stage, "complete", papers=len(self.corpus.load_manifest()))

            current_stage = "landscape"
            bundle = self._bundle(queries)
            self._save_bundle(paths.root / "landscape-evidence.json", bundle)
            landscape = self._grounded_stage(
                paths.root / "landscape.json",
                "landscape",
                writer,
                LANDSCAPE_SYSTEM,
                f"RESEARCH BRIEF:\n{json.dumps(normalized, indent=2)}\n\n"
                f"LOCAL COMPLETE-PAPER EVIDENCE:\n{bundle.text}",
                bundle,
                resume,
            )
            self._write_markdown(paths.landscape, "Research Landscape", landscape)
            state.stage(current_stage, "complete", included_papers=bundle.included_papers)

            current_stage = "ideas"
            ideas = self._contract_stage(
                paths.root / "ideas.json",
                "ideas",
                writer,
                IDEAS_SYSTEM,
                f"RESEARCH BRIEF:\n{json.dumps(normalized, indent=2)}\n\n"
                f"VALIDATED LANDSCAPE:\n{json.dumps(landscape, indent=2)}\n\n"
                f"Generate {self.config.workflow.candidate_ideas} candidate ideas.",
                resume,
            )
            if len(ideas["ideas"]) < self.config.workflow.candidate_ideas:
                raise ContractError(
                    f"Expected at least {self.config.workflow.candidate_ideas} ideas, "
                    f"received {len(ideas['ideas'])}"
                )
            self._write_markdown(paths.ideas, "Candidate Research Ideas", ideas)
            state.stage(current_stage, "complete", ideas=len(ideas["ideas"]))

            current_stage = "proposal"
            proposal = self._grounded_stage(
                paths.root / "proposal.json",
                "proposal",
                writer,
                PROPOSAL_SYSTEM,
                f"RESEARCH BRIEF:\n{json.dumps(normalized, indent=2)}\n\n"
                f"SELECTED IDEA AND CANDIDATES:\n{json.dumps(ideas, indent=2)}\n\n"
                f"VALIDATED LANDSCAPE:\n{json.dumps(landscape, indent=2)}\n\n"
                f"LOCAL COMPLETE-PAPER EVIDENCE:\n{bundle.text}",
                bundle,
                resume,
            )
            self._write_markdown(paths.proposal, "Research Proposal", proposal)
            state.stage(current_stage, "complete")

            final_proposal = proposal
            all_review_queries: list[str] = []
            for round_number in range(self.config.workflow.revision_rounds + 1):
                current_stage = f"review-round-{round_number}"
                round_dir = paths.reviews / f"round-{round_number}"
                reviews, review_queries = self._review_all(
                    final_proposal, round_dir, acquire=acquire, resume=resume
                )
                all_review_queries.extend(review_queries)
                aggregate = self._aggregate_reviews(reviews, round_number)
                save_contract(paths.root / f"review-aggregate-{round_number}.json", aggregate)
                self._write_review_report(
                    paths.root / f"review-report-{round_number}.md", aggregate, reviews
                )
                state.stage(current_stage, "complete", reviewers=len(reviews))
                if round_number >= self.config.workflow.revision_rounds:
                    shutil.copy2(paths.root / f"review-report-{round_number}.md", paths.report)
                    break

                current_stage = f"revision-{round_number + 1}"
                revision_queries = list(dict.fromkeys(queries + all_review_queries))
                revision_bundle = self._bundle(revision_queries)
                self._save_bundle(
                    paths.root / f"revision-evidence-{round_number + 1}.json", revision_bundle
                )
                final_proposal = self._grounded_stage(
                    paths.root / f"proposal-revision-{round_number + 1}.json",
                    "proposal",
                    writer,
                    REVISION_SYSTEM,
                    f"SUBMITTED PROPOSAL:\n{json.dumps(final_proposal, indent=2)}\n\n"
                    f"INDEPENDENT REVIEWS:\n{json.dumps([item[1] for item in reviews], indent=2)}\n\n"
                    f"DETERMINISTIC AGGREGATE:\n{json.dumps(aggregate, indent=2)}\n\n"
                    f"LOCAL COMPLETE-PAPER EVIDENCE:\n{revision_bundle.text}",
                    revision_bundle,
                    resume,
                )
                self._write_markdown(
                    paths.root / f"proposal-revision-{round_number + 1}.md",
                    f"Research Proposal Revision {round_number + 1}",
                    final_proposal,
                )
                state.stage(current_stage, "complete")

            save_contract(paths.root / "final-proposal.json", final_proposal)
            self._write_markdown(paths.final_proposal, "Final Research Proposal", final_proposal)
            self._save_usage(paths.root / "writer-usage.json", writer)
            self._write_run_metadata(paths, queries)
            self._save_coverage(paths.root / "corpus-coverage-final.json")
            state.complete()
            return paths
        except Exception as exc:
            state.error(current_stage, exc)
            raise

    def review_existing(
        self,
        proposal_path: Path,
        run_name: str | None = None,
        acquire: bool = True,
        resume: bool = False,
    ) -> RunPaths:
        run_name = run_name or datetime.now(timezone.utc).strftime("review-%Y%m%dT%H%M%SZ")
        paths = RunPaths.create(self.project / "runs" / run_name)
        if proposal_path.suffix.lower() == ".json":
            proposal = validate_contract(
                "proposal", json.loads(proposal_path.read_text(encoding="utf-8"))
            )
        else:
            raise ValueError("Standalone review requires a structured proposal JSON file")
        save_contract(paths.root / "proposal.json", proposal)
        self._write_markdown(paths.proposal, "Submitted Research Proposal", proposal)
        reviews, _ = self._review_all(proposal, paths.reviews / "round-0", acquire, resume)
        aggregate = self._aggregate_reviews(reviews, 0)
        save_contract(paths.root / "review-aggregate-0.json", aggregate)
        self._write_review_report(paths.report, aggregate, reviews)
        self._write_run_metadata(paths, [])
        return paths

    def _contract_stage(
        self,
        path: Path,
        kind: str,
        provider: LLMProvider,
        system: str,
        prompt: str,
        resume: bool,
    ) -> dict[str, Any]:
        if resume and path.exists():
            return load_contract(path, kind)
        last_error = ""
        response = ""
        for attempt in range(2):
            retry = ""
            if attempt:
                retry = (
                    f"\n\nYOUR PREVIOUS OUTPUT WAS INVALID:\n{response}\n\n"
                    f"VALIDATION ERROR:\n{last_error}\nReturn a corrected JSON object only."
                )
            response = provider.generate(system, prompt + retry)
            try:
                value = validate_contract(kind, parse_json_object(response))
                save_contract(path, value)
                return value
            except ContractError as exc:
                last_error = str(exc)
        raise ContractError(last_error)

    def _grounded_stage(
        self,
        path: Path,
        kind: str,
        provider: LLMProvider,
        system: str,
        prompt: str,
        bundle: EvidenceBundle,
        resume: bool,
    ) -> dict[str, Any]:
        verification_path = path.with_name(path.stem + "-verification.json")
        if resume and path.exists() and verification_path.exists():
            value = load_contract(path, kind)
            verification = json.loads(verification_path.read_text(encoding="utf-8"))
            if verification.get("valid"):
                return value
        verifier = CitationVerifier(self.corpus)
        response = ""
        verification: dict[str, Any] = {}
        for attempt in range(2):
            correction = ""
            if attempt:
                correction = (
                    f"\n\nPREVIOUS ARTIFACT:\n{response}\n\n"
                    f"CITATION VERIFICATION ERRORS:\n{json.dumps(verification['errors'], indent=2)}\n"
                    "Correct the artifact using only exact quotes from the supplied evidence."
                )
            response = provider.generate(system, prompt + correction)
            try:
                value = validate_contract(kind, parse_json_object(response))
            except ContractError as exc:
                verification = {"valid": False, "errors": [str(exc)], "warnings": []}
                save_verification(verification_path, verification)
                continue
            verification = verifier.verify(value, bundle.included_papers)
            save_verification(verification_path, verification)
            if verification["valid"]:
                save_contract(path, value)
                return value
        raise ContractError(
            f"{kind} failed citation verification: " + "; ".join(verification["errors"])
        )

    def _review_all(
        self,
        proposal: dict[str, Any],
        round_dir: Path,
        acquire: bool,
        resume: bool,
    ) -> tuple[list[tuple[ProviderConfig, dict[str, Any]]], list[str]]:
        round_dir.mkdir(parents=True, exist_ok=True)
        workers = max(1, min(self.config.workflow.review_workers, len(self.config.reviewers)))
        plans: list[tuple[ProviderConfig, LLMProvider, dict[str, Any]]] = []
        with ThreadPoolExecutor(max_workers=workers) as executor:
            futures = {
                executor.submit(self._plan_review, reviewer, proposal, round_dir, resume): reviewer
                for reviewer in self.config.reviewers
            }
            for future in as_completed(futures):
                plans.append(future.result())
        all_queries = list(
            dict.fromkeys(
                query
                for _, _, plan in plans
                for query in self._all_queries(plan)
            )
        )
        if acquire:
            self._acquire(all_queries)
        results: list[tuple[ProviderConfig, dict[str, Any]]] = []
        with ThreadPoolExecutor(max_workers=workers) as executor:
            futures = {
                executor.submit(
                    self._complete_review,
                    reviewer,
                    provider,
                    plan,
                    proposal,
                    round_dir,
                    resume,
                ): reviewer
                for reviewer, provider, plan in plans
            }
            for future in as_completed(futures):
                reviewer = futures[future]
                results.append((reviewer, future.result()))
        order = {reviewer.name or str(i): i for i, reviewer in enumerate(self.config.reviewers)}
        results.sort(key=lambda item: order.get(item[0].name, 999))
        return results, all_queries

    def _plan_review(
        self,
        reviewer: ProviderConfig,
        proposal: dict[str, Any],
        round_dir: Path,
        resume: bool,
    ) -> tuple[ProviderConfig, LLMProvider, dict[str, Any]]:
        provider = create_provider(
            reviewer.provider, reviewer.model, self.config.workflow.request_retries
        )
        name = self._safe_reviewer_name(reviewer)
        plan = self._contract_stage(
            round_dir / f"{name}-search-plan.json",
            "search_plan",
            provider,
            REVIEW_QUERY_SYSTEM,
            f"SUBMITTED PROPOSAL:\n{json.dumps(proposal, indent=2)}",
            resume,
        )
        return reviewer, provider, plan

    def _complete_review(
        self,
        reviewer: ProviderConfig,
        provider: LLMProvider,
        plan: dict[str, Any],
        proposal: dict[str, Any],
        round_dir: Path,
        resume: bool,
    ) -> dict[str, Any]:
        name = self._safe_reviewer_name(reviewer)
        queries = self._all_queries(plan)
        bundle = self._bundle(queries)
        self._save_bundle(round_dir / f"{name}-evidence.json", bundle)
        review = self._grounded_stage(
            round_dir / f"{name}.json",
            "review",
            provider,
            REVIEW_SYSTEM,
            f"REVIEWER FOCUS: {reviewer.focus or 'General independent review'}\n\n"
            f"SUBMITTED PROPOSAL:\n{json.dumps(proposal, indent=2)}\n\n"
            f"INDEPENDENT SEARCH PLAN:\n{json.dumps(plan, indent=2)}\n\n"
            f"LOCAL COMPLETE-PAPER EVIDENCE:\n{bundle.text}",
            bundle,
            resume,
        )
        self._write_markdown(round_dir / f"{name}.md", f"Review: {name}", review)
        self._save_usage(round_dir / f"{name}-usage.json", provider)
        return review

    @staticmethod
    def _aggregate_reviews(
        reviews: list[tuple[ProviderConfig, dict[str, Any]]], round_number: int
    ) -> dict[str, Any]:
        verdicts = Counter(review["verdict"] for _, review in reviews)
        failures = Counter(review["likely_failure"]["stage"] for _, review in reviews)
        collisions: dict[str, list[dict[str, Any]]] = defaultdict(list)
        revisions = Counter()
        for reviewer, review in reviews:
            label = reviewer.name or f"{reviewer.provider}/{reviewer.model}"
            for collision in review["collisions"]:
                if collision.get("classification") != "none":
                    collisions[collision.get("paper_id", "unknown")].append(
                        {"reviewer": label, **collision}
                    )
            revisions.update(review["required_revisions"])
        collision_summary = [
            {
                "paper_id": paper_id,
                "reviewer_count": len(items),
                "classifications": sorted(
                    {str(item.get("classification", "unknown")) for item in items}
                ),
                "findings": items,
            }
            for paper_id, items in sorted(
                collisions.items(), key=lambda item: len(item[1]), reverse=True
            )
        ]
        return {
            "round": round_number,
            "reviewer_count": len(reviews),
            "verdict_distribution": dict(verdicts),
            "collision_summary": collision_summary,
            "failure_stage_consensus": [
                {"stage": stage, "reviewer_count": count}
                for stage, count in failures.most_common()
            ],
            "required_revisions": [
                {"revision": revision, "reviewer_count": count}
                for revision, count in revisions.most_common()
            ],
            "decision_rule": (
                "Any evidence-backed direct collision requires researcher adjudication; "
                "majority vote cannot erase it."
            ),
        }

    @staticmethod
    def _write_review_report(
        path: Path,
        aggregate: dict[str, Any],
        reviews: list[tuple[ProviderConfig, dict[str, Any]]],
    ) -> None:
        parts = [render_markdown("Independent Review Aggregate", aggregate)]
        for reviewer, review in reviews:
            label = reviewer.name or f"{reviewer.provider}/{reviewer.model}"
            parts.append(render_markdown(f"Independent Reviewer: {label}", review))
        path.write_text("\n\n".join(parts), encoding="utf-8")

    def _acquire(self, queries: list[str]) -> None:
        self.corpus.acquire(
            queries,
            self.config.workflow.papers,
            self.config.openalex_email,
            self.config.workflow.sources,
            self.config.semantic_scholar_api_key_env,
            self.config.workflow.citation_papers,
        )

    def _bundle(self, queries: list[str]) -> EvidenceBundle:
        bundle = build_evidence_bundle(
            self.corpus,
            queries,
            self.config.workflow.chunks_per_query,
            self.config.workflow.max_context_chars,
        )
        if not bundle.included_papers:
            raise RuntimeError("No complete paper fits the evidence context budget")
        return bundle

    @staticmethod
    def _all_queries(plan: dict[str, Any]) -> list[str]:
        return list(
            dict.fromkeys(
                plan.get("queries", [])
                + plan.get("synonyms", [])
                + plan.get("adjacent_communities", [])
            )
        )

    @staticmethod
    def _safe_reviewer_name(reviewer: ProviderConfig) -> str:
        raw = reviewer.name or f"{reviewer.provider}-{reviewer.model}"
        return re.sub(r"[^a-zA-Z0-9_-]+", "-", raw).strip("-").lower()

    @staticmethod
    def _write_markdown(path: Path, title: str, value: dict[str, Any]) -> None:
        path.write_text(render_markdown(title, value), encoding="utf-8")

    @staticmethod
    def _save_bundle(path: Path, bundle: EvidenceBundle) -> None:
        path.write_text(json.dumps(bundle.to_dict(), indent=2), encoding="utf-8")

    def _save_coverage(self, path: Path) -> None:
        path.write_text(
            json.dumps(self.corpus.coverage(), indent=2, ensure_ascii=False), encoding="utf-8"
        )

    @staticmethod
    def _save_usage(path: Path, provider: Any) -> None:
        events = getattr(provider, "usage_events", [])
        path.write_text(json.dumps({"calls": len(events), "events": events}, indent=2), encoding="utf-8")

    def _write_run_metadata(self, paths: RunPaths, discovery_queries: list[str]) -> None:
        metadata = {
            "created_at": datetime.now(timezone.utc).isoformat(),
            "writer": {
                "provider": self.config.writer.provider,
                "model": self.config.writer.model,
            },
            "reviewers": [
                {
                    "name": reviewer.name,
                    "provider": reviewer.provider,
                    "model": reviewer.model,
                    "focus": reviewer.focus,
                }
                for reviewer in self.config.reviewers
            ],
            "discovery_queries": discovery_queries,
            "sources": self.config.workflow.sources,
            "corpus_manifest": str(self.corpus.manifest_path),
            "revision_rounds": self.config.workflow.revision_rounds,
        }
        (paths.root / "run.json").write_text(
            json.dumps(metadata, indent=2), encoding="utf-8"
        )
