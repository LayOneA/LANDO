# Author: YANG Jiahao
# Github: LayOneA
# Email: layonea134@gmail.com

from __future__ import annotations

import tomllib
from pathlib import Path

from .models import AppConfig, ProviderConfig, WorkflowConfig


def load_config(path: Path) -> AppConfig:
    with path.open("rb") as handle:
        raw = tomllib.load(handle)

    if "writer" not in raw:
        raise ValueError("Config must contain a [writer] section")
    reviewers = raw.get("reviewers", [])
    if not reviewers:
        raise ValueError("Config must contain at least one [[reviewers]] section")

    writer = ProviderConfig(**raw["writer"])
    reviewer_configs = [ProviderConfig(**item) for item in reviewers]
    workflow = WorkflowConfig(**raw.get("workflow", {}))
    supported_providers = {"gpt", "openai", "gemini", "claude-code", "deepseek", "doubao"}
    configured_providers = [writer.provider, *(reviewer.provider for reviewer in reviewer_configs)]
    unknown = sorted(set(configured_providers) - supported_providers)
    if unknown:
        raise ValueError(f"Unsupported model providers: {', '.join(unknown)}")
    reviewer_names = [reviewer.name for reviewer in reviewer_configs if reviewer.name]
    if len(reviewer_names) != len(set(reviewer_names)):
        raise ValueError("Reviewer names must be unique")
    positive_fields = ("papers", "chunks_per_query", "max_context_chars", "review_workers", "candidate_ideas", "request_retries")
    for field_name in positive_fields:
        if getattr(workflow, field_name) < 1:
            raise ValueError(f"workflow.{field_name} must be at least 1")
    if workflow.revision_rounds < 0 or workflow.citation_papers < 0:
        raise ValueError("revision_rounds and citation_papers cannot be negative")
    supported_sources = {"openalex", "arxiv", "crossref", "dblp", "semantic-scholar"}
    unknown_sources = sorted(set(workflow.sources) - supported_sources)
    if unknown_sources:
        raise ValueError(f"Unsupported literature sources: {', '.join(unknown_sources)}")
    return AppConfig(
        writer=writer,
        reviewers=reviewer_configs,
        workflow=workflow,
        openalex_email=raw.get("openalex", {}).get("email", ""),
        semantic_scholar_api_key_env=raw.get("semantic_scholar", {}).get(
            "api_key_env", "SEMANTIC_SCHOLAR_API_KEY"
        ),
    )
