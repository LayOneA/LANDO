# Author: YANG Jiahao
# Github: LayOneA
# Email: layonea134@gmail.com

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any


class ContractError(ValueError):
    pass


SCHEMAS: dict[str, dict[str, Any]] = {
    "brief": {
        "topic": str,
        "research_questions": [str],
        "constraints": [str],
        "contribution_types": [str],
        "excluded_directions": [str],
        "success_criteria": [str],
    },
    "search_plan": {
        "queries": [str],
        "synonyms": [str],
        "adjacent_communities": [str],
    },
    "landscape": {
        "problem_definitions": [dict],
        "approach_families": [dict],
        "datasets": [dict],
        "metrics": [dict],
        "conflicts": [dict],
        "failure_modes": [dict],
        "gaps": [dict],
        "evidence": [dict],
        "coverage_limitations": [str],
    },
    "ideas": {"ideas": [dict], "selection_rationale": str, "selected_idea_id": str},
    "proposal": {
        "title": str,
        "problem": str,
        "importance": str,
        "closest_work": [dict],
        "gap": str,
        "hypothesis": str,
        "method": dict,
        "experiment": dict,
        "expected_contributions": [str],
        "pilot": dict,
        "go_no_go": dict,
        "resources": dict,
        "risks": [dict],
        "evidence": [dict],
        "coverage_limitations": [str],
    },
    "review": {
        "verdict": str,
        "confidence": str,
        "collisions": [dict],
        "likely_failure": dict,
        "pilot": dict,
        "methodology_concerns": [dict],
        "required_revisions": [str],
        "evidence": [dict],
        "search_queries": [str],
        "coverage_limitations": [str],
    },
}


def parse_json_object(text: str) -> dict[str, Any]:
    candidate = text.strip()
    fenced = re.search(r"```(?:json)?\s*(.*?)\s*```", candidate, re.DOTALL | re.IGNORECASE)
    if fenced:
        candidate = fenced.group(1)
    try:
        value = json.loads(candidate)
    except json.JSONDecodeError as exc:
        raise ContractError(f"Model did not return valid JSON: {text[:500]}") from exc
    if not isinstance(value, dict):
        raise ContractError("Model response must be a JSON object")
    return value


def validate_contract(kind: str, value: dict[str, Any]) -> dict[str, Any]:
    schema = SCHEMAS[kind]
    errors: list[str] = []
    for key, expected in schema.items():
        if key not in value:
            errors.append(f"missing field: {key}")
            continue
        item = value[key]
        if isinstance(expected, list):
            if not isinstance(item, list):
                errors.append(f"{key} must be an array")
            elif expected and any(not isinstance(entry, expected[0]) for entry in item):
                errors.append(f"{key} contains invalid items")
        elif not isinstance(item, expected):
            errors.append(f"{key} must be {expected.__name__}")
    nested_requirements = {
        "ideas": ("ideas", ["idea_id", "title", "problem", "hypothesis", "method", "experiment", "novelty_case", "feasibility", "risks"]),
        "proposal": ("closest_work", ["paper_id", "overlap", "difference"]),
        "review": ("collisions", ["classification", "paper_id", "overlap", "difference"]),
    }
    if kind in nested_requirements and not errors:
        field, required = nested_requirements[kind]
        for index, entry in enumerate(value[field]):
            missing = [key for key in required if key not in entry]
            if missing:
                errors.append(f"{field}[{index}] missing: {', '.join(missing)}")
    if kind == "proposal" and not errors:
        for field, required in {
            "method": ["overview", "components", "mechanism"],
            "experiment": ["data", "baselines", "metrics", "ablations", "procedure"],
            "pilot": ["hypothesis", "minimum_data", "baseline", "procedure", "metric", "resources"],
            "go_no_go": ["go", "no_go"],
            "resources": ["compute", "data", "people", "time"],
        }.items():
            missing = [key for key in required if key not in value[field]]
            if missing:
                errors.append(f"{field} missing: {', '.join(missing)}")
    if kind == "review" and not errors:
        for field, required in {
            "likely_failure": ["stage", "reason", "impact", "test", "fallback"],
            "pilot": ["hypothesis", "minimum_data", "baseline", "procedure", "metric", "resources", "go", "no_go"],
        }.items():
            missing = [key for key in required if key not in value[field]]
            if missing:
                errors.append(f"{field} missing: {', '.join(missing)}")
    if kind == "ideas" and not errors:
        idea_ids = {str(item["idea_id"]) for item in value["ideas"]}
        if value["selected_idea_id"] not in idea_ids:
            errors.append("selected_idea_id does not match any candidate idea")
    if errors:
        raise ContractError(f"Invalid {kind} contract: " + "; ".join(errors))
    return value


def load_contract(path: Path, kind: str) -> dict[str, Any]:
    return validate_contract(kind, json.loads(path.read_text(encoding="utf-8")))


def save_contract(path: Path, value: dict[str, Any]) -> None:
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def render_markdown(title: str, value: Any, level: int = 1) -> str:
    lines = [f"{'#' * level} {title}", ""]
    if isinstance(value, dict):
        for key, item in value.items():
            heading = key.replace("_", " ").title()
            lines.append(render_markdown(heading, item, min(level + 1, 6)))
    elif isinstance(value, list):
        if not value:
            lines.extend(["None.", ""])
        for item in value:
            if isinstance(item, dict):
                lines.append(render_markdown("Item", item, min(level + 1, 6)))
            else:
                lines.extend([f"- {item}", ""])
    else:
        lines.extend([str(value), ""])
    return "\n".join(lines)


def contract_prompt(kind: str) -> str:
    schema = SCHEMAS[kind]
    example = {}
    for key, expected in schema.items():
        if isinstance(expected, list):
            example[key] = []
        elif expected is str:
            example[key] = ""
        elif expected is dict:
            example[key] = {}
    return (
        "Return only one valid JSON object. It must contain at least these fields and types:\n"
        + json.dumps(example, indent=2)
    )
