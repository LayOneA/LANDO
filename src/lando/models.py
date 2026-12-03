# Author: YANG Jiahao
# Github: LayOneA
# Email: layonea134@gmail.com

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class ProviderConfig:
    provider: str
    model: str
    name: str = ""
    focus: str = ""


@dataclass(frozen=True)
class WorkflowConfig:
    papers: int = 20
    chunks_per_query: int = 8
    max_context_chars: int = 60_000
    review_workers: int = 4
    candidate_ideas: int = 3
    revision_rounds: int = 1
    request_retries: int = 3
    citation_papers: int = 10
    sources: list[str] = field(
        default_factory=lambda: ["openalex", "arxiv", "crossref", "dblp"]
    )


@dataclass(frozen=True)
class AppConfig:
    writer: ProviderConfig
    reviewers: list[ProviderConfig]
    workflow: WorkflowConfig = field(default_factory=WorkflowConfig)
    openalex_email: str = ""
    semantic_scholar_api_key_env: str = "SEMANTIC_SCHOLAR_API_KEY"


@dataclass
class Paper:
    paper_id: str
    title: str
    authors: list[str]
    year: int | None
    doi: str | None
    landing_url: str | None
    pdf_url: str | None
    source: str
    local_file: str | None = None
    status: str = "discovered"
    error: str | None = None
    abstract: str | None = None
    external_ids: dict[str, str] = field(default_factory=dict)
    cited_by: list[str] = field(default_factory=list)
    references: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Chunk:
    chunk_id: str
    paper_id: str
    title: str
    page: int | None
    section: str | None
    text: str
    source_file: str

    def citation(self) -> str:
        location = f"page {self.page}" if self.page else "text document"
        return f"[{self.paper_id}, {location}]"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class RunPaths:
    root: Path
    brief: Path
    landscape: Path
    ideas: Path
    proposal: Path
    final_proposal: Path
    reviews: Path
    report: Path

    @classmethod
    def create(cls, root: Path) -> "RunPaths":
        root.mkdir(parents=True, exist_ok=True)
        reviews = root / "reviews"
        reviews.mkdir(exist_ok=True)
        return cls(
            root=root,
            brief=root / "brief.md",
            landscape=root / "landscape.md",
            ideas=root / "ideas.md",
            proposal=root / "proposal.md",
            final_proposal=root / "final-proposal.md",
            reviews=reviews,
            report=root / "review-report.md",
        )
