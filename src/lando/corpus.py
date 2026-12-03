# Author: YANG Jiahao
# Github: LayOneA
# Email: layonea134@gmail.com

from __future__ import annotations

import hashlib
import json
import math
import re
import shutil
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from pathlib import Path
from typing import Iterable

from .models import Chunk, Paper
from .discovery import build_sources

TOKEN_RE = re.compile(r"[A-Za-z][A-Za-z0-9_-]{1,}")
SECTION_RE = re.compile(
    r"^(?:\d+(?:\.\d+)*\s+)?(?:abstract|introduction|background|related work|method(?:ology)?|"
    r"experiments?|evaluation|results?|discussion|limitations?|conclusion|appendix)\b.*$",
    re.IGNORECASE,
)


def _slug(value: str, limit: int = 80) -> str:
    normalized = re.sub(r"[^a-zA-Z0-9]+", "-", value).strip("-").lower()
    return normalized[:limit] or "paper"


def _paper_id(item: dict) -> str:
    doi = item.get("doi") or ""
    if doi:
        return _slug(doi.removeprefix("https://doi.org/"), 64)
    openalex_id = item.get("id", "").rsplit("/", 1)[-1]
    return openalex_id.lower() or hashlib.sha1(item["title"].encode()).hexdigest()[:12]


class OpenAlexClient:
    def __init__(self, email: str = "") -> None:
        self.email = email

    def search(self, query: str, limit: int = 20) -> list[Paper]:
        params = {
            "search": query,
            "filter": "has_fulltext:true,is_retracted:false",
            "per-page": str(min(limit, 100)),
            "select": "id,title,authorships,publication_year,doi,primary_location,best_oa_location,ids,referenced_works",
        }
        if self.email:
            params["mailto"] = self.email
        url = "https://api.openalex.org/works?" + urllib.parse.urlencode(params)
        request = urllib.request.Request(url, headers={"User-Agent": self._user_agent()})
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                results = json.loads(response.read().decode("utf-8"))["results"]
        except (urllib.error.URLError, json.JSONDecodeError, KeyError) as exc:
            raise RuntimeError(f"OpenAlex search failed: {exc}") from exc

        return self._from_results(results)

    def related(self, papers: list[Paper], limit: int) -> list[Paper]:
        openalex_ids = []
        referenced_ids = []
        for paper in papers:
            openalex = paper.external_ids.get("openalex", "").rsplit("/", 1)[-1]
            if openalex:
                openalex_ids.append(openalex)
            referenced_ids.extend(paper.references)
        params_list = []
        if referenced_ids:
            params_list.append(
                {
                    "filter": "openalex_id:" + "|".join(dict.fromkeys(referenced_ids[:limit])),
                    "per-page": str(min(limit, 100)),
                }
            )
        for openalex_id in openalex_ids[:3]:
            params_list.append(
                {"filter": f"cites:{openalex_id}", "per-page": str(min(limit, 100))}
            )
        related = []
        select = "id,title,authorships,publication_year,doi,primary_location,best_oa_location,ids,referenced_works"
        for params in params_list:
            params["select"] = select
            if self.email:
                params["mailto"] = self.email
            url = "https://api.openalex.org/works?" + urllib.parse.urlencode(params)
            request = urllib.request.Request(url, headers={"User-Agent": self._user_agent()})
            try:
                with urllib.request.urlopen(request, timeout=60) as response:
                    results = json.loads(response.read().decode("utf-8"))["results"]
            except (urllib.error.URLError, json.JSONDecodeError, KeyError) as exc:
                raise RuntimeError(f"OpenAlex citation expansion failed: {exc}") from exc
            related.extend(self._from_results(results))
        return related[:limit]

    @staticmethod
    def _from_results(results: list[dict]) -> list[Paper]:
        papers: list[Paper] = []
        for item in results:
            location = item.get("best_oa_location") or item.get("primary_location") or {}
            authors = [
                entry.get("author", {}).get("display_name", "")
                for entry in item.get("authorships", [])
            ]
            papers.append(
                Paper(
                    paper_id=_paper_id(item),
                    title=item.get("title") or "Untitled",
                    authors=[author for author in authors if author],
                    year=item.get("publication_year"),
                    doi=item.get("doi"),
                    landing_url=location.get("landing_page_url"),
                    pdf_url=location.get("pdf_url"),
                    source="openalex",
                    external_ids={
                        str(key).lower(): str(value)
                        for key, value in (item.get("ids") or {}).items()
                    },
                    references=[value.rsplit("/", 1)[-1].lower() for value in item.get("referenced_works", [])],
                )
            )
        return papers

    def download(self, paper: Paper, destination: Path) -> Paper:
        if not paper.pdf_url:
            paper.status = "full_text_unavailable"
            return paper
        destination.mkdir(parents=True, exist_ok=True)
        target = destination / f"{paper.paper_id}-{_slug(paper.title)}.pdf"
        request = urllib.request.Request(paper.pdf_url, headers={"User-Agent": self._user_agent()})
        try:
            with urllib.request.urlopen(request, timeout=120) as response, target.open("wb") as output:
                content_type = response.headers.get("Content-Type", "").lower()
                if "html" in content_type:
                    raise RuntimeError("the URL returned HTML instead of a PDF")
                shutil.copyfileobj(response, output)
            if target.stat().st_size < 1_000:
                raise RuntimeError("downloaded file is unexpectedly small")
            paper.local_file = str(target)
            paper.status = "downloaded"
        except (urllib.error.URLError, OSError, RuntimeError) as exc:
            target.unlink(missing_ok=True)
            paper.status = "download_failed"
            paper.error = str(exc)
        return paper

    def _user_agent(self) -> str:
        suffix = f" mailto:{self.email}" if self.email else ""
        return f"LANDO/1.0 ({suffix.strip()})"


class Corpus:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.papers_dir = root / "papers"
        self.manifest_path = root / "manifest.json"
        self.chunks_path = root / "chunks.jsonl"
        self.acquisition_path = root / "acquisition.json"
        self.graph_path = root / "citation-graph.json"
        self.root.mkdir(parents=True, exist_ok=True)
        self.papers_dir.mkdir(exist_ok=True)

    def add_local(self, paths: Iterable[Path]) -> list[Paper]:
        papers = self.load_manifest()
        known = {paper.paper_id: paper for paper in papers}
        added: list[Paper] = []
        for source in paths:
            if not source.is_file() or source.suffix.lower() not in {".pdf", ".txt", ".md"}:
                continue
            digest = hashlib.sha256(source.read_bytes()).hexdigest()[:12]
            target = self.papers_dir / f"local-{digest}-{_slug(source.stem)}{source.suffix.lower()}"
            if source.resolve() != target.resolve():
                shutil.copy2(source, target)
            paper = Paper(
                paper_id=f"local-{digest}",
                title=source.stem,
                authors=[],
                year=None,
                doi=None,
                landing_url=None,
                pdf_url=None,
                source="local",
                local_file=str(target),
                status="downloaded",
            )
            known[paper.paper_id] = paper
            added.append(paper)
        self.save_manifest(list(known.values()))
        self.rebuild_index()
        return added

    def acquire(
        self,
        queries: list[str],
        limit: int,
        email: str = "",
        sources: list[str] | None = None,
        semantic_scholar_api_key_env: str = "SEMANTIC_SCHOLAR_API_KEY",
        citation_papers: int = 0,
    ) -> list[Paper]:
        client = OpenAlexClient(email)
        existing = {paper.paper_id: paper for paper in self.load_manifest()}
        candidates: dict[str, Paper] = {}
        errors: list[dict[str, str]] = []
        source_names = sources if sources is not None else ["openalex"]
        extra_sources = build_sources(source_names, email, semantic_scholar_api_key_env)
        per_query = max(3, math.ceil(limit / max(len(queries), 1)))
        for query in queries:
            if "openalex" in source_names:
                try:
                    self._merge_candidates(candidates, client.search(query, per_query))
                except RuntimeError as exc:
                    errors.append({"source": "openalex", "query": query, "error": str(exc)})
            for source in extra_sources:
                try:
                    self._merge_candidates(candidates, source.search(query, per_query))
                except RuntimeError as exc:
                    errors.append({"source": source.name, "query": query, "error": str(exc)})
        if citation_papers and "openalex" in source_names:
            try:
                related = client.related(list(candidates.values()), citation_papers)
                self._merge_candidates(candidates, related)
            except RuntimeError as exc:
                errors.append({"source": "openalex-citations", "query": "", "error": str(exc)})
        existing_by_key = {
            self._dedup_key(paper): paper for paper in existing.values()
        }
        new_candidates = []
        upgrade_candidates = []
        for paper in candidates.values():
            key = self._dedup_key(paper)
            current = existing_by_key.get(key)
            if current is None:
                new_candidates.append(paper)
                continue
            current.external_ids.update(paper.external_ids)
            current.references = sorted(set(current.references + paper.references))
            current.cited_by = sorted(set(current.cited_by + paper.cited_by))
            if current.status != "indexed" and paper.pdf_url:
                current.pdf_url = paper.pdf_url
                current.source = paper.source
                upgrade_candidates.append(current)
        selected_candidates = self._round_robin_sources(
            upgrade_candidates + new_candidates, source_names, limit
        )
        for paper in selected_candidates:
            if paper.pdf_url:
                existing[paper.paper_id] = client.download(paper, self.papers_dir)
            else:
                paper.status = "full_text_unavailable"
                existing[paper.paper_id] = paper
        self.save_manifest(list(existing.values()))
        self.rebuild_index()
        self.acquisition_path.write_text(
            json.dumps(
                {
                    "queries": queries,
                    "sources": source_names,
                    "discovered": len(candidates),
                    "new_candidates": len(new_candidates),
                    "upgrade_candidates": len(upgrade_candidates),
                    "selected_for_download": len(selected_candidates),
                    "errors": errors,
                },
                indent=2,
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        self._write_citation_graph()
        return self.load_manifest()

    @staticmethod
    def _round_robin_sources(
        papers: list[Paper], source_names: list[str], limit: int
    ) -> list[Paper]:
        queues: dict[str, list[Paper]] = {name: [] for name in source_names}
        queues.setdefault("other", [])
        for paper in papers:
            queues.get(paper.source, queues["other"]).append(paper)
        selected: list[Paper] = []
        order = [name for name in source_names if queues.get(name)]
        if queues["other"]:
            order.append("other")
        while len(selected) < limit and order:
            next_order = []
            for name in order:
                if queues[name] and len(selected) < limit:
                    selected.append(queues[name].pop(0))
                if queues[name]:
                    next_order.append(name)
            order = next_order
        return selected

    @staticmethod
    def _dedup_key(paper: Paper) -> str:
        if paper.doi:
            return "doi:" + paper.doi.lower().removeprefix("https://doi.org/")
        title = re.sub(r"[^a-z0-9]", "", paper.title.lower())
        return "title:" + title

    def _merge_candidates(self, candidates: dict[str, Paper], papers: list[Paper]) -> None:
        by_key = {self._dedup_key(paper): paper_id for paper_id, paper in candidates.items()}
        for paper in papers:
            key = self._dedup_key(paper)
            if key not in by_key:
                candidates[paper.paper_id] = paper
                by_key[key] = paper.paper_id
                continue
            current = candidates[by_key[key]]
            if not current.pdf_url and paper.pdf_url:
                current.pdf_url = paper.pdf_url
            current.external_ids.update(paper.external_ids)
            current.references = sorted(set(current.references + paper.references))
            current.cited_by = sorted(set(current.cited_by + paper.cited_by))

    def _write_citation_graph(self) -> None:
        papers = self.load_manifest()
        graph = {
            "nodes": [
                {"paper_id": paper.paper_id, "title": paper.title, "source": paper.source}
                for paper in papers
            ],
            "edges": [
                {"from": paper.paper_id, "to": reference, "type": "references"}
                for paper in papers
                for reference in paper.references
            ],
        }
        self.graph_path.write_text(json.dumps(graph, indent=2, ensure_ascii=False), encoding="utf-8")

    def rebuild_index(self) -> int:
        chunks: list[Chunk] = []
        papers = self.load_manifest()
        for paper in papers:
            if paper.status not in {"downloaded", "indexed", "parse_failed"} or not paper.local_file:
                continue
            path = Path(paper.local_file)
            if not path.exists():
                paper.status = "parse_failed"
                paper.error = "Local file no longer exists"
                continue
            try:
                chunks.extend(self._extract(paper, path))
                paper.status = "indexed"
                paper.error = None
            except Exception as exc:  # One malformed paper must not destroy the corpus.
                paper.status = "parse_failed"
                paper.error = str(exc)
        with self.chunks_path.open("w", encoding="utf-8") as handle:
            for chunk in chunks:
                handle.write(json.dumps(chunk.to_dict(), ensure_ascii=False) + "\n")
        self.save_manifest(papers)
        return len(chunks)

    def search(self, query: str, limit: int = 8) -> list[Chunk]:
        chunks = self.load_chunks()
        terms = [term.lower() for term in TOKEN_RE.findall(query)]
        if not terms:
            return []
        document_frequency = Counter()
        tokenized: list[Counter[str]] = []
        for chunk in chunks:
            counts = Counter(term.lower() for term in TOKEN_RE.findall(chunk.text))
            tokenized.append(counts)
            document_frequency.update(counts.keys())
        total = max(len(chunks), 1)
        query_text = re.sub(r"\s+", " ", query.lower()).strip()
        query_grams = self._char_ngrams(query_text)
        scored: list[tuple[float, Chunk]] = []
        for chunk, counts in zip(chunks, tokenized):
            score = sum(
                (1 + math.log(counts[term]))
                * (1 + math.log((total + 1) / (document_frequency[term] + 1)))
                for term in terms
                if counts[term]
            )
            title_terms = set(term.lower() for term in TOKEN_RE.findall(chunk.title))
            score += 1.5 * sum(1 for term in terms if term in title_terms)
            chunk_grams = self._char_ngrams(chunk.text.lower())
            if query_grams and chunk_grams:
                overlap = len(query_grams & chunk_grams) / len(query_grams)
                score += 2.0 * overlap
            if score > 0:
                scored.append((score, chunk))
        scored.sort(key=lambda pair: pair[0], reverse=True)
        return [chunk for _, chunk in scored[:limit]]

    @staticmethod
    def _char_ngrams(text: str, size: int = 4) -> set[str]:
        compact = re.sub(r"[^a-z0-9]+", " ", text)
        return {compact[index : index + size] for index in range(max(0, len(compact) - size + 1))}

    def load_manifest(self) -> list[Paper]:
        if not self.manifest_path.exists():
            return []
        data = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        return [Paper(**item) for item in data]

    def save_manifest(self, papers: list[Paper]) -> None:
        self.manifest_path.write_text(
            json.dumps([paper.to_dict() for paper in papers], indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

    def load_chunks(self) -> list[Chunk]:
        if not self.chunks_path.exists():
            return []
        with self.chunks_path.open(encoding="utf-8") as handle:
            return [Chunk(**json.loads(line)) for line in handle if line.strip()]

    def chunks_for_paper(self, paper_id: str) -> list[Chunk]:
        return [chunk for chunk in self.load_chunks() if chunk.paper_id == paper_id]

    def coverage(self) -> dict:
        papers = self.load_manifest()
        chunks = self.load_chunks()
        counts = Counter(chunk.paper_id for chunk in chunks)
        statuses = Counter(paper.status for paper in papers)
        return {
            "papers_total": len(papers),
            "papers_indexed": statuses.get("indexed", 0),
            "papers_without_full_text": statuses.get("full_text_unavailable", 0),
            "download_failures": statuses.get("download_failed", 0),
            "parse_failures": statuses.get("parse_failed", 0),
            "chunks_total": len(chunks),
            "papers": [
                {
                    "paper_id": paper.paper_id,
                    "title": paper.title,
                    "status": paper.status,
                    "chunks": counts.get(paper.paper_id, 0),
                    "error": paper.error,
                }
                for paper in papers
            ],
        }

    def _extract(self, paper: Paper, path: Path) -> list[Chunk]:
        if path.suffix.lower() == ".pdf":
            try:
                from pypdf import PdfReader
            except ImportError as exc:
                raise RuntimeError("Install pypdf to parse PDF files") from exc
            reader = PdfReader(path)
            pages = [(number, page.extract_text() or "") for number, page in enumerate(reader.pages, 1)]
        else:
            pages = [(None, path.read_text(encoding="utf-8", errors="replace"))]

        chunks: list[Chunk] = []
        section: str | None = None
        sequence = 0
        for page_number, raw_text in pages:
            text = re.sub(r"[ \t]+", " ", raw_text)
            paragraphs = [item.strip() for item in re.split(r"\n\s*\n", text) if item.strip()]
            buffer = ""
            for paragraph in paragraphs:
                first_line = paragraph.splitlines()[0].strip()
                if len(first_line) < 100 and SECTION_RE.match(first_line):
                    section = first_line
                normalized = re.sub(r"\s*\n\s*", " ", paragraph)
                if len(buffer) + len(normalized) > 3_500 and buffer:
                    sequence += 1
                    chunks.append(self._chunk(paper, path, page_number, section, sequence, buffer))
                    buffer = ""
                buffer = f"{buffer}\n\n{normalized}".strip()
            if buffer:
                sequence += 1
                chunks.append(self._chunk(paper, path, page_number, section, sequence, buffer))
        return chunks

    @staticmethod
    def _chunk(
        paper: Paper,
        path: Path,
        page: int | None,
        section: str | None,
        sequence: int,
        text: str,
    ) -> Chunk:
        return Chunk(
            chunk_id=f"{paper.paper_id}:{sequence}",
            paper_id=paper.paper_id,
            title=paper.title,
            page=page,
            section=section,
            text=text,
            source_file=str(path),
        )


def render_evidence(chunks: list[Chunk], max_chars: int) -> str:
    blocks: list[str] = []
    used = 0
    seen: set[str] = set()
    for chunk in chunks:
        if chunk.chunk_id in seen:
            continue
        seen.add(chunk.chunk_id)
        block = (
            f"SOURCE {chunk.citation()}\n"
            f"Title: {chunk.title}\nSection: {chunk.section or 'Unknown'}\n"
            f"Local file: {chunk.source_file}\nTEXT:\n{chunk.text}\n"
        )
        if used + len(block) > max_chars:
            break
        blocks.append(block)
        used += len(block)
    return "\n---\n".join(blocks)
