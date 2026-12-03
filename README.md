[English](README.md) | [简体中文](README.zh-CN.md)

# LANDO

**L**iterature **A**nalysis & **N**ovelty **D**iscovery **O**racle

LANDO 1.0 is a full-text-grounded AI research agent for computer-science ideation. It turns a
research brief into a validated literature landscape, several candidate ideas, a complete
proposal, independent multi-model reviews, a revised proposal, and a final blind re-review.

LANDO does not certify absolute novelty. It makes the search and reasoning boundary auditable:
which sources were queried, which papers were downloaded, which complete local texts entered a
model call, which exact quotations support a claim, and which papers were omitted.

## End-to-End Workflow

```text
User brief
   |
   v
Brief normalization -> multi-source search plan
   |
   v
OpenAlex + arXiv + Crossref + DBLP (+ optional Semantic Scholar)
   |
   v
OA download -> PDF parsing -> local corpus -> citation graph -> coverage report
   |
   v
Validated landscape -> 3+ candidate ideas -> selected structured proposal
   |
   +------------------------- proposal only --------------------------+
   v                                                                  v
Reviewer B: own queries + full text       Reviewer C/D: own queries + full text
   |                                                                  |
   +---------------------- independent reviews -----------------------+
                              |
                              v
               deterministic consensus/disagreement summary
                              |
                              v
                   writer revision -> blind re-review
                              |
                              v
                   final proposal + final review report
```

Reviewers never receive the writer's landscape, rejected ideas, or other reviewers' reports.
They first create search plans from the proposal alone. Available open-access matches are then
downloaded and indexed before each reviewer retrieves its own evidence.

## Reliability Controls

LANDO enforces more than prompt instructions:

- Every major artifact follows a checked JSON contract and is also rendered as Markdown.
- Landscape, proposal, revision, and review evidence must contain `claim`, `paper_id`, `page`,
  and an exact verbatim `quote`.
- The citation verifier rejects unknown papers, missing pages, invented quotations, citations to
  text not supplied in that model call, and closest-work/collision entries without evidence.
- Search ranks papers, but only complete parsed papers are admitted to a model context. A paper
  that does not fit the remaining context budget is skipped rather than truncated.
- Corpus coverage, skipped papers, failed downloads, parse failures, search plans, citation
  verification, and stage state are persisted.
- Evidence-backed direct collisions cannot be erased by majority vote.
- A failed run records its exact stage and can resume from validated artifacts.

Exact-quote verification proves quotation integrity, not semantic entailment. Domain researchers
must still judge whether a quote supports the model's claim and whether the search is complete.

## Supported Models

Writer and reviewers are configured independently and may use any combination.

| Provider | Config value | Authentication |
|---|---|---|
| OpenAI GPT | `gpt` | `OPENAI_API_KEY`; optional `OPENAI_BASE_URL` |
| Google Gemini | `gemini` | `GEMINI_API_KEY` |
| Claude Code | `claude-code` | Authenticated `claude` CLI; optional `CLAUDE_CODE_BIN` |
| DeepSeek | `deepseek` | `DEEPSEEK_API_KEY`; optional `DEEPSEEK_BASE_URL` |
| Doubao / Ark | `doubao` | `DOUBAO_API_KEY`; optional `DOUBAO_BASE_URL` |

Doubao normally uses an Ark endpoint ID as `model`. Model names and provider APIs evolve; verify
the identifiers supported by your account rather than treating the example values as permanent.

## Installation

Requirements: Python 3.11+, model credentials, and network access for literature acquisition and
hosted models. Claude Code must already be authenticated when selected.

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev]'
cp config.example.toml config.toml
lando doctor
```

To create a separate LANDO workspace:

```bash
lando --project ./my-research init
```

## Configuration

```toml
[writer]
provider = "gpt"
model = "gpt-5.2"

[[reviewers]]
name = "prior-art"
provider = "gemini"
model = "gemini-3-pro-preview"
focus = "Prior art, semantic collisions, and novelty"

[[reviewers]]
name = "methodology"
provider = "claude-code"
model = "sonnet"
focus = "Methodological validity, failure modes, and falsification"

[workflow]
papers = 20
chunks_per_query = 8
max_context_chars = 60000
review_workers = 4
candidate_ideas = 3
revision_rounds = 1
request_retries = 3
citation_papers = 10
sources = ["openalex", "arxiv", "crossref", "dblp"]

[openalex]
email = "researcher@example.org"

[semantic_scholar]
api_key_env = "SEMANTIC_SCHOLAR_API_KEY"
```

Add `"semantic-scholar"` to `sources` to enable it. The API key is optional for the source but
recommended for rate limits. `citation_papers` controls one-hop backward/forward OpenAlex citation
expansion. `revision_rounds = 1` means initial review, one revision, and a final blind re-review.

`max_context_chars` is a strict complete-paper budget. Increase it only when the selected models'
context windows support the resulting prompt.

## Corpus Management

Ingest papers already available locally:

```bash
lando ingest ~/papers/paper.pdf ~/papers/related-work/
lando index
lando search "temporal robustness after corpus updates"
lando coverage
```

Or explicitly acquire open-access literature:

```bash
lando acquire "temporal retrieval augmented generation" "dynamic knowledge base reliability"
```

LANDO accepts PDF, TXT, and Markdown. It stores original files in `corpus/papers/`, extracted
page-aware chunks in `corpus/chunks.jsonl`, discovery status in `corpus/manifest.json`, acquisition
errors in `corpus/acquisition.json`, and citation edges in `corpus/citation-graph.json`.

Metadata-only discoveries remain visible but cannot become evidence until a lawful local full text
is available. LANDO does not bypass publisher access controls.

## Generate a Research Proposal

```bash
lando run --brief "Study low-cost reliability methods for RAG over frequently updated corpora. The project must fit one researcher and two GPUs for six months."
```

Use a curated fixed corpus without literature-network calls:

```bash
lando run --brief-file examples/brief.md --skip-acquire
```

Resume a failed or interrupted named run:

```bash
lando run --brief-file examples/brief.md --run-name rag-study --resume
```

The same brief and configuration should be used when resuming. Existing artifacts are reused only
when their JSON contract and citation verification are valid.

Review a LANDO structured proposal independently:

```bash
lando review runs/rag-study/proposal.json --run-name external-review
```

Standalone review accepts JSON, not arbitrary Markdown, because the review contract depends on
explicit method, experiment, evidence, and risk fields.

## Run Artifacts

Important files include:

```text
runs/<run>/
  state.json
  brief.md
  brief.json
  search-plan.json
  corpus-coverage.json
  landscape.json
  landscape-verification.json
  landscape.md
  ideas.json
  ideas.md
  proposal.json
  proposal-verification.json
  proposal.md
  reviews/
    round-0/<reviewer>-search-plan.json
    round-0/<reviewer>-evidence.json
    round-0/<reviewer>.json
    round-0/<reviewer>-verification.json
    round-1/...
  review-aggregate-0.json
  proposal-revision-1.json
  proposal-revision-1-verification.json
  final-proposal.json
  final-proposal.md
  review-report.md
  writer-usage.json
  run.json
```

Audit a completed or interrupted run:

```bash
lando audit rag-study
```

An audit succeeds only when the run contains citation-verification artifacts and none is invalid.

## Package Layout

LANDO uses the standard Python `src` layout:

```text
src/                 # import source root, not a Python package name
  lando/             # installed package: import lando
tests/               # tests, excluded from the runtime package
pyproject.toml        # build metadata and `lando` console entry point
```

`src/` prevents tests from accidentally importing an uninstalled repository copy. `src/lando/`
is installed as the `lando` package; users never import `src.lando`.

## Testing

```bash
pytest -q
python -m compileall -q src tests
```

The offline suite covers contracts, citation rejection, complete-paper budgeting, writer/reviewer
isolation, revision and re-review, corpus indexing, and all provider adapter response contracts.

## Known Boundaries

- No literature service provides complete coverage; unavailable full text remains a disclosed gap.
- `pypdf` cannot reliably reconstruct scanned pages, complex tables, equations, figures, or every
  multi-column layout. OCR is not included.
- Retrieval combines lexical scoring, query expansion, and character n-gram similarity; it is not
  a learned semantic embedding index.
- Complete-paper admission avoids silent truncation, but context limits can reduce the number of
  papers actually read in one stage.
- Citation verification checks source integrity, not scientific truth or semantic entailment.
- Hosted API behavior, model identifiers, limits, and costs can change.
- Human domain review remains required before claiming novelty or investing in a project.

## Naming Origin

The name LANDO pays homage to Lando Norris, my favourite Formula 1 driver. This agent shares the
spirit of rigorous, precise pursuit and continuous improvement that he demonstrates on the track.

## Author

- YANG Jiahao
- GitHub: [LayOneA](https://github.com/LayOneA)
- Email: [layonea134@gmail.com](mailto:layonea134@gmail.com)

## License

LANDO is released under the [MIT License](LICENSE). Copyright (c) 2026 YANG Jiahao.

## Responsible Use

Respect copyright, provider terms, and institutional data policies. Do not send confidential
manuscripts to hosted models without permission. A LANDO report is decision support, not peer
review, legal clearance, or a novelty certification.
