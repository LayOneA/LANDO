# Author: YANG Jiahao
# Github: LayOneA
# Email: layonea134@gmail.com

from __future__ import annotations

import argparse
import os
import shutil
import sys
from pathlib import Path

from .config import load_config
from .corpus import Corpus
from .workflow import ResearchWorkflow
from . import __version__


def _project(value: str) -> Path:
    return Path(value).expanduser().resolve()


def _config(project: Path, value: str | None) -> Path:
    return Path(value).expanduser().resolve() if value else project / "config.toml"


def _collect_files(values: list[str]) -> list[Path]:
    files: list[Path] = []
    for value in values:
        path = Path(value).expanduser().resolve()
        if path.is_dir():
            files.extend(
                item for item in path.rglob("*") if item.suffix.lower() in {".pdf", ".txt", ".md"}
            )
        else:
            files.append(path)
    return files


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="lando",
        description="Full-text-grounded research ideation and independent model review.",
    )
    parser.add_argument("--project", default=".", help="LANDO project directory")
    parser.add_argument("--version", action="version", version=f"LANDO {__version__}")
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("init", help="Initialize project directories and config")

    ingest = subparsers.add_parser("ingest", help="Copy and index local PDF/TXT/MD papers")
    ingest.add_argument("paths", nargs="+", help="Files or directories to ingest")

    index = subparsers.add_parser("index", help="Rebuild the local full-text index")
    index.set_defaults(command="index")

    search = subparsers.add_parser("search", help="Search the local full-text corpus")
    search.add_argument("query")
    search.add_argument("--limit", type=int, default=8)

    subparsers.add_parser("coverage", help="Report local full-text corpus coverage")

    audit = subparsers.add_parser("audit", help="Audit a run's state and citation verification files")
    audit.add_argument("run", help="Run directory or run name under <project>/runs")

    acquire = subparsers.add_parser("acquire", help="Find and download open-access papers")
    acquire.add_argument("queries", nargs="+", help="Literature search queries")
    acquire.add_argument("--limit", type=int, default=20)
    acquire.add_argument("--config")

    run = subparsers.add_parser("run", help="Generate a proposal and independent reviews")
    brief_group = run.add_mutually_exclusive_group(required=True)
    brief_group.add_argument("--brief", help="Research brief as text")
    brief_group.add_argument("--brief-file", help="UTF-8 file containing the research brief")
    run.add_argument("--config")
    run.add_argument("--run-name")
    run.add_argument("--resume", action="store_true", help="Reuse validated artifacts in an existing run")
    run.add_argument(
        "--skip-acquire",
        action="store_true",
        help="Use only the existing local corpus",
    )

    review = subparsers.add_parser("review", help="Blind-review an existing proposal")
    review.add_argument("proposal", help="Structured proposal JSON produced by LANDO")
    review.add_argument("--config")
    review.add_argument("--run-name")
    review.add_argument("--resume", action="store_true", help="Reuse validated review artifacts")
    review.add_argument(
        "--skip-acquire",
        action="store_true",
        help="Use only the existing local corpus",
    )

    doctor = subparsers.add_parser("doctor", help="Check configuration and provider prerequisites")
    doctor.add_argument("--config")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    project = _project(args.project)
    project.mkdir(parents=True, exist_ok=True)
    corpus = Corpus(project / "corpus")

    try:
        if args.command == "init":
            example = Path(__file__).with_name("config.example.toml")
            target = project / "config.toml"
            if target.exists():
                print(f"Config already exists: {target}")
            elif example.exists():
                shutil.copy2(example, target)
                print(f"Created {target}")
            else:
                print("Package config example was not found; create config.toml from the README")
            print(f"Corpus directory: {corpus.root}")
            return 0

        if args.command == "ingest":
            added = corpus.add_local(_collect_files(args.paths))
            print(f"Ingested {len(added)} document(s); indexed {len(corpus.load_chunks())} chunks.")
            return 0

        if args.command == "index":
            print(f"Indexed {corpus.rebuild_index()} chunks.")
            return 0

        if args.command == "search":
            results = corpus.search(args.query, args.limit)
            for result in results:
                excerpt = " ".join(result.text.split())[:280]
                print(f"{result.citation()} {result.title}\n  {excerpt}\n")
            return 0

        if args.command == "coverage":
            import json

            print(json.dumps(corpus.coverage(), indent=2, ensure_ascii=False))
            return 0

        if args.command == "audit":
            import json

            candidate = Path(args.run).expanduser()
            run_dir = candidate.resolve() if candidate.exists() else project / "runs" / args.run
            state_path = run_dir / "state.json"
            if not run_dir.is_dir():
                raise ValueError(f"Run directory does not exist: {run_dir}")
            verification_files = sorted(run_dir.rglob("*-verification.json"))
            invalid = []
            for path in verification_files:
                result = json.loads(path.read_text(encoding="utf-8"))
                if not result.get("valid"):
                    invalid.append(str(path.relative_to(run_dir)))
            state = json.loads(state_path.read_text(encoding="utf-8")) if state_path.exists() else {}
            report = {
                "run": str(run_dir),
                "status": state.get("status", "unknown"),
                "verification_files": len(verification_files),
                "invalid_verifications": invalid,
                "auditable": bool(verification_files) and not invalid,
            }
            print(json.dumps(report, indent=2))
            return 0 if report["auditable"] else 1

        if args.command == "acquire":
            config = load_config(_config(project, args.config))
            papers = corpus.acquire(
                args.queries,
                args.limit,
                config.openalex_email,
                config.workflow.sources,
                config.semantic_scholar_api_key_env,
                config.workflow.citation_papers,
            )
            indexed = sum(paper.status == "indexed" for paper in papers)
            failed = sum(paper.status in {"download_failed", "parse_failed"} for paper in papers)
            print(f"Corpus contains {len(papers)} papers: {indexed} indexed, {failed} failed.")
            return 0

        if args.command == "run":
            config_path = _config(project, args.config)
            workflow = ResearchWorkflow.from_config(project, config_path)
            brief = args.brief
            if args.brief_file:
                brief = Path(args.brief_file).read_text(encoding="utf-8")
            paths = workflow.run(
                brief or "",
                acquire=not args.skip_acquire,
                run_name=args.run_name,
                resume=args.resume,
            )
            print(f"Initial proposal: {paths.proposal}")
            print(f"Final proposal: {paths.final_proposal}")
            print(f"Review report: {paths.report}")
            return 0

        if args.command == "review":
            workflow = ResearchWorkflow.from_config(project, _config(project, args.config))
            paths = workflow.review_existing(
                Path(args.proposal),
                args.run_name,
                acquire=not args.skip_acquire,
                resume=args.resume,
            )
            print(f"Review report: {paths.report}")
            return 0

        if args.command == "doctor":
            config = load_config(_config(project, args.config))
            providers = [config.writer, *config.reviewers]
            status = 0
            env_keys = {
                "gpt": "OPENAI_API_KEY",
                "openai": "OPENAI_API_KEY",
                "gemini": "GEMINI_API_KEY",
                "deepseek": "DEEPSEEK_API_KEY",
                "doubao": "DOUBAO_API_KEY",
            }
            for provider in providers:
                label = provider.name or "writer"
                if provider.provider == "claude-code":
                    available = bool(shutil.which(os.getenv("CLAUDE_CODE_BIN", "claude")))
                    detail = "executable found" if available else "executable missing"
                else:
                    key = env_keys.get(provider.provider)
                    available = bool(key and os.getenv(key))
                    detail = f"{key} set" if available else f"{key or 'unknown provider'} missing"
                print(f"{'OK' if available else 'FAIL'} {label}: {provider.provider}/{provider.model} ({detail})")
                status |= int(not available)
            print(f"Corpus: {len(corpus.load_manifest())} papers, {len(corpus.load_chunks())} chunks")
            return status
    except (OSError, RuntimeError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
