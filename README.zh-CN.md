[English](README.md) | [简体中文](README.zh-CN.md)

# LANDO

**L**iterature **A**nalysis & **N**ovelty **D**iscovery **O**racle

LANDO 1.0 是面向计算机科研、以论文全文为依据的 AI Research Agent。它把 research brief
转化为经过验证的领域地图、多个候选 idea、一份完整 proposal、多模型独立评审、修订版
proposal，以及最终的再次盲审。

LANDO 不会认证一个 idea 绝对新颖。它的目标是让检索和判断边界可审计：检索了哪些来源、
下载了哪些论文、哪些完整本地文本真正进入了模型上下文、哪些原文支持某项判断，以及哪些
论文因为全文或上下文限制而没有被阅读。

## 完整工作流

```text
用户 research brief
   |
   v
规范化 brief -> 多来源检索计划
   |
   v
OpenAlex + arXiv + Crossref + DBLP（可选 Semantic Scholar）
   |
   v
开放全文下载 -> PDF 解析 -> 本地语料库 -> 引用关系图 -> 覆盖报告
   |
   v
结构化领域地图 -> 3 个以上候选 idea -> 选定并生成完整 proposal
   |
   +------------------------- 只传递 proposal -------------------------+
   v                                                                    v
Reviewer B：独立检索 + 阅读全文             Reviewer C/D：独立检索 + 阅读全文
   |                                                                    |
   +-------------------------- 独立 reviews ----------------------------+
                                |
                                v
                      确定性汇总共识与分歧
                                |
                                v
                       Writer 修订 -> 再次盲审
                                |
                                v
                    最终 proposal + 最终 review report
```

Reviewer 不会获得 Writer 的 landscape、被淘汰的 ideas 或其他 Reviewer 的报告。它们先只根据
proposal 生成独立检索计划；系统下载并索引能够合法获取的开放全文后，每个 Reviewer 再根据
自己的查询读取证据。

## 可靠性约束

LANDO 不再只依靠 prompt 要求模型自觉：

- 主要产物必须通过 JSON 契约校验，同时渲染为 Markdown。
- Landscape、proposal、修订稿和 review 中的证据必须包含 `claim`、`paper_id`、`page` 和
  逐字 `quote`。
- Citation Verifier 会拒绝不存在的论文、错误页码、虚构引文、未在该次模型调用中提供的
  论文，以及没有证据支持的 closest-work/collision 条目。
- 本地检索只负责给论文排序；进入模型上下文的必须是完整的已解析论文。一篇论文如果无法
  完整放入剩余预算，会被整体跳过，不会静默截断。
- 语料覆盖、跳过论文、下载失败、解析失败、检索计划、引用验证结果和阶段状态全部落盘。
- 有全文证据的直接撞车不能被多数投票抹去。
- 失败任务会记录具体阶段，并可从已验证产物继续运行。

逐字引文校验能够证明 quote 确实来自指定本地文本，但不能从形式上证明 quote 在语义上支持
claim。该判断以及检索是否充分，仍然需要领域研究人员完成。

## 支持的模型

写作模型和评审模型分别配置，可以任意组合：

| 提供商 | 配置值 | 身份认证 |
|---|---|---|
| OpenAI GPT | `gpt` | `OPENAI_API_KEY`；可选 `OPENAI_BASE_URL` |
| Google Gemini | `gemini` | `GEMINI_API_KEY` |
| Claude Code | `claude-code` | 已登录的 `claude` CLI；可选 `CLAUDE_CODE_BIN` |
| DeepSeek | `deepseek` | `DEEPSEEK_API_KEY`；可选 `DEEPSEEK_BASE_URL` |
| 豆包 / Ark | `doubao` | `DOUBAO_API_KEY`；可选 `DOUBAO_BASE_URL` |

豆包的 `model` 通常填写 Ark endpoint ID。模型名称和 API 会发生变化，应以账户当前支持的
标识符为准，不能把示例值视为长期兼容保证。

## 安装

需要 Python 3.11 或更高版本、模型凭据，以及访问文献服务和托管模型的网络。使用
Claude Code 时，CLI 必须已经完成身份认证。

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev]'
cp config.example.toml config.toml
lando doctor
```

初始化一个独立的 LANDO 工作目录：

```bash
lando --project ./my-research init
```

## 配置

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

把 `"semantic-scholar"` 加入 `sources` 即可启用该来源。API key 不是硬性要求，但建议配置
以获得更稳定的 rate limit。`citation_papers` 控制 OpenAlex 前向和后向一跳引用扩展数量。
`revision_rounds = 1` 表示初审一次、修订一次、再对修订稿盲审一次。

`max_context_chars` 是完整论文的严格预算。只有在所选模型上下文窗口足够大时才应提高。

## 管理论文语料库

导入已有本地论文：

```bash
lando ingest ~/papers/paper.pdf ~/papers/related-work/
lando index
lando search "temporal robustness after corpus updates"
lando coverage
```

主动获取开放文献：

```bash
lando acquire "temporal retrieval augmented generation" "dynamic knowledge base reliability"
```

LANDO 支持 PDF、TXT 和 Markdown。原文件保存在 `corpus/papers/`，带页码的解析文本保存在
`corpus/chunks.jsonl`，发现与下载状态位于 `corpus/manifest.json`，采集错误位于
`corpus/acquisition.json`，引用边位于 `corpus/citation-graph.json`。

只有元数据而没有本地全文的论文仍会记录，但在合法全文可用之前不能作为证据。LANDO 不会
绕过出版商访问控制。

## 生成 Research Proposal

```bash
lando run --brief "Study low-cost reliability methods for RAG over frequently updated corpora. The project must fit one researcher and two GPUs for six months."
```

固定人工筛选的语料库，不访问在线文献服务：

```bash
lando run --brief-file examples/brief.md --skip-acquire
```

恢复中断或失败的具名任务：

```bash
lando run --brief-file examples/brief.md --run-name rag-study --resume
```

恢复运行时应使用相同的 brief 和配置。只有通过 JSON 契约与引用验证的已有产物才会复用。

独立评审 LANDO 生成的结构化 proposal：

```bash
lando review runs/rag-study/proposal.json --run-name external-review
```

独立评审只接受 JSON，不接受任意 Markdown，因为 review contract 依赖明确的方法、实验、证据
和风险字段。

## 运行产物

主要文件如下：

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

审计一个已完成或中断的任务：

```bash
lando audit rag-study
```

只有当任务包含 citation verification 产物且没有无效项时，audit 才会成功。

## 为什么源码位于 `src/lando/`

LANDO 使用标准 Python `src layout`：

```text
src/                 # 可导入源码根目录，不是 Python 包名
  lando/             # 安装后的包：import lando
tests/               # 测试，不进入运行时包
pyproject.toml        # 构建配置和 lando 命令入口
```

`src/` 可以防止测试意外导入尚未安装的仓库副本，从而掩盖打包问题。`src/lando/` 安装后就是
`lando` 包，用户不需要也不应该写 `import src.lando`。

## 测试

```bash
pytest -q
python -m compileall -q src tests
```

离线测试覆盖结构化契约、虚构引用拒绝、完整论文预算、Writer/Reviewer 隔离、修订与复审、
语料索引，以及所有模型 provider 的响应契约。

## 已知边界

- 没有任何文献服务能够保证完整覆盖；无法取得全文的论文会作为覆盖缺口明确披露。
- `pypdf` 无法可靠重建扫描页、复杂表格、公式、图片和所有双栏排版；当前不包含 OCR。
- 检索结合词法评分、模型生成的 query expansion 和字符 n-gram 相似度，不是学习式语义向量索引。
- 完整论文准入避免了静默截断，但上下文限制仍会减少某个阶段实际阅读的论文数量。
- Citation verification 校验来源完整性，不校验科学真理或语义蕴含关系。
- 托管 API 的行为、模型标识、限额和费用都可能变化。
- 在宣称新颖或投入研究资源之前，必须由领域研究人员完成最终判断。

## 命名缘起

LANDO 一名致敬我最喜爱的 F1 车手兰多・诺里斯（Lando Norris）。本智能体寄寓着与他在
赛道上同样的精神：严谨审慎、精准求索、持续精进。

## 作者

- YANG Jiahao
- GitHub：[LayOneA](https://github.com/LayOneA)
- Email：[layonea134@gmail.com](mailto:layonea134@gmail.com)

## 开源许可证

LANDO 采用 [MIT License](LICENSE) 开源。Copyright (c) 2026 YANG Jiahao。

## 负责任使用

请遵守版权、模型提供商条款和所在机构的数据政策。未经许可，不要把保密稿件发送给托管模型。
LANDO 报告只用于辅助决策，不等同于正式同行评审、法律许可或新颖性认证。
