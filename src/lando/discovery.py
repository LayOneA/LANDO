# Author: YANG Jiahao
# Github: LayOneA
# Email: layonea134@gmail.com

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from typing import Protocol

from .models import Paper


def request_json(url: str, headers: dict[str, str] | None = None) -> dict:
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "LANDO/1.0", **(headers or {})},
    )
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"Literature source request failed: {url}: {exc}") from exc


def stable_id(prefix: str, value: str) -> str:
    normalized = re.sub(r"[^a-zA-Z0-9]+", "-", value).strip("-").lower()
    return f"{prefix}-{normalized[:72]}"


class LiteratureSource(Protocol):
    name: str

    def search(self, query: str, limit: int) -> list[Paper]: ...


@dataclass
class ArxivSource:
    name: str = "arxiv"

    def search(self, query: str, limit: int) -> list[Paper]:
        params = urllib.parse.urlencode(
            {
                "search_query": f"all:{query}",
                "start": 0,
                "max_results": min(limit, 50),
                "sortBy": "relevance",
            }
        )
        request = urllib.request.Request(
            f"https://export.arxiv.org/api/query?{params}",
            headers={"User-Agent": "LANDO/1.0"},
        )
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                root = ET.fromstring(response.read())
        except (urllib.error.URLError, ET.ParseError) as exc:
            raise RuntimeError(f"arXiv search failed: {exc}") from exc
        ns = {"atom": "http://www.w3.org/2005/Atom"}
        papers = []
        for entry in root.findall("atom:entry", ns):
            url = entry.findtext("atom:id", default="", namespaces=ns)
            arxiv_id = url.rstrip("/").rsplit("/", 1)[-1]
            title = " ".join(entry.findtext("atom:title", default="", namespaces=ns).split())
            authors = [
                node.findtext("atom:name", default="", namespaces=ns)
                for node in entry.findall("atom:author", ns)
            ]
            published = entry.findtext("atom:published", default="", namespaces=ns)
            abstract = " ".join(
                entry.findtext("atom:summary", default="", namespaces=ns).split()
            )
            papers.append(
                Paper(
                    paper_id=stable_id("arxiv", arxiv_id),
                    title=title,
                    authors=authors,
                    year=int(published[:4]) if published[:4].isdigit() else None,
                    doi=None,
                    landing_url=url,
                    pdf_url=f"https://arxiv.org/pdf/{arxiv_id}",
                    source=self.name,
                    abstract=abstract,
                    external_ids={"arxiv": arxiv_id},
                )
            )
        return papers


@dataclass
class CrossrefSource:
    email: str = ""
    name: str = "crossref"

    def search(self, query: str, limit: int) -> list[Paper]:
        params = {"query": query, "rows": min(limit, 100), "select": "DOI,title,author,published,URL,link,abstract"}
        if self.email:
            params["mailto"] = self.email
        data = request_json("https://api.crossref.org/works?" + urllib.parse.urlencode(params))
        papers = []
        for item in data.get("message", {}).get("items", []):
            doi = item.get("DOI", "")
            title = (item.get("title") or ["Untitled"])[0]
            links = item.get("link") or []
            pdf_url = next(
                (link.get("URL") for link in links if "pdf" in link.get("content-type", "").lower()),
                None,
            )
            date_parts = (item.get("published") or {}).get("date-parts") or [[]]
            year = date_parts[0][0] if date_parts and date_parts[0] else None
            authors = [
                " ".join(filter(None, [author.get("given"), author.get("family")]))
                for author in item.get("author", [])
            ]
            papers.append(
                Paper(
                    paper_id=stable_id("doi", doi or title),
                    title=title,
                    authors=authors,
                    year=year,
                    doi=f"https://doi.org/{doi}" if doi else None,
                    landing_url=item.get("URL"),
                    pdf_url=pdf_url,
                    source=self.name,
                    abstract=item.get("abstract"),
                    external_ids={"doi": doi} if doi else {},
                )
            )
        return papers


@dataclass
class DblpSource:
    name: str = "dblp"

    def search(self, query: str, limit: int) -> list[Paper]:
        params = urllib.parse.urlencode({"q": query, "h": min(limit, 100), "format": "json"})
        data = request_json(f"https://dblp.org/search/publ/api?{params}")
        hits = data.get("result", {}).get("hits", {}).get("hit", [])
        papers = []
        for hit in hits:
            info = hit.get("info", {})
            authors_raw = (info.get("authors") or {}).get("author", [])
            if isinstance(authors_raw, dict):
                authors_raw = [authors_raw]
            authors = [entry.get("text", "") if isinstance(entry, dict) else str(entry) for entry in authors_raw]
            title = re.sub(r"<[^>]+>", "", info.get("title", "Untitled"))
            doi = info.get("doi")
            papers.append(
                Paper(
                    paper_id=stable_id("dblp", info.get("key", title)),
                    title=title,
                    authors=authors,
                    year=int(info["year"]) if str(info.get("year", "")).isdigit() else None,
                    doi=f"https://doi.org/{doi}" if doi else None,
                    landing_url=info.get("url"),
                    pdf_url=None,
                    source=self.name,
                    external_ids={"dblp": info.get("key", "")},
                )
            )
        return papers


@dataclass
class SemanticScholarSource:
    api_key_env: str = "SEMANTIC_SCHOLAR_API_KEY"
    name: str = "semantic-scholar"

    def search(self, query: str, limit: int) -> list[Paper]:
        params = urllib.parse.urlencode(
            {
                "query": query,
                "limit": min(limit, 100),
                "fields": "paperId,title,authors,year,abstract,externalIds,url,openAccessPdf,citations.paperId,references.paperId",
            }
        )
        key = os.getenv(self.api_key_env, "")
        headers = {"x-api-key": key} if key else {}
        data = request_json(
            f"https://api.semanticscholar.org/graph/v1/paper/search?{params}", headers
        )
        papers = []
        for item in data.get("data", []):
            external = {str(k).lower(): str(v) for k, v in (item.get("externalIds") or {}).items()}
            doi = external.get("doi")
            papers.append(
                Paper(
                    paper_id=stable_id("s2", item.get("paperId", item.get("title", ""))),
                    title=item.get("title") or "Untitled",
                    authors=[author.get("name", "") for author in item.get("authors", [])],
                    year=item.get("year"),
                    doi=f"https://doi.org/{doi}" if doi else None,
                    landing_url=item.get("url"),
                    pdf_url=(item.get("openAccessPdf") or {}).get("url"),
                    source=self.name,
                    abstract=item.get("abstract"),
                    external_ids=external,
                    cited_by=[entry.get("paperId", "") for entry in item.get("citations", [])],
                    references=[entry.get("paperId", "") for entry in item.get("references", [])],
                )
            )
        return papers


def build_sources(names: list[str], email: str, s2_key_env: str) -> list[LiteratureSource]:
    available = {
        "arxiv": lambda: ArxivSource(),
        "crossref": lambda: CrossrefSource(email),
        "dblp": lambda: DblpSource(),
        "semantic-scholar": lambda: SemanticScholarSource(s2_key_env),
    }
    return [available[name]() for name in names if name in available]
