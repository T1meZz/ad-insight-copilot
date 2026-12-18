# AdInsight Copilot — 规划文档 v0.1

> **AI-powered Advertising Insight & Sales Enablement Assistant**
> 状态：Draft，待确认 · 日期：2026-12-18
>
> ⚠️ 本项目所有演示数据均为**程序生成的模拟数据（Synthetic Demo Data）**，不来自 TikTok、Meta、Google 或任何真实广告平台。界面、数据文件、报告中均会显式标注。

---

## 目录

1. [产品需求文档 PRD](#1-产品需求文档-prd)
2. [系统架构](#2-系统架构)
3. [用户使用流程](#3-用户使用流程)
4. [数据库设计](#4-数据库设计)
5. [AI 工作流设计](#5-ai-工作流设计)
6. [MVP 功能范围](#6-mvp-功能范围)
7. [分阶段开发计划](#7-分阶段开发计划)
8. [验收标准](#8-验收标准)
9. [待确认事项](#9-待确认事项)

---

## 1. 产品需求文档 PRD

### 1.1 背景与问题

| 角色 | 现状痛点 |
|---|---|
| **Ad Ops（广告运营）** | 每天从后台导出 CSV，手工在 Excel 里算 CTR/CPA/ROAS，异常往往在预算已经浪费后才发现。 |
| **Ad Sales（广告销售）** | 向客户汇报时需要把数据翻译成"业务语言"，准备一份英文周报要 1–3 小时。 |
| **Account Manager（客户经理）** | 需要给客户提出优化建议，但建议质量依赖个人经验，难以标准化、难以复用历史案例。 |

**核心洞察**：数据计算是确定性问题，应交给代码；"解释原因 + 组织语言 + 关联经验"是 LLM 擅长的问题。两者混用（让 LLM 直接算数）会导致幻觉和不可信。

### 1.2 产品定位

一个**"确定性计算 + 可追溯 AI 解释 + 人工把关"**的广告分析与销售赋能工具：

- Python 负责所有数字 → **数字可信**
- LLM 只能引用已计算好的事实（Fact），并通过 RAG 引用知识库 → **解释可追溯**
- 所有 AI 产出必须经人工审核才能进入客户报告 → **对外内容可控**
- 内置评测模块持续量化 AI 质量 → **质量可度量**

### 1.3 目标用户与 Persona

- **P1 – Olivia, Ad Ops Specialist**：管理 20+ campaigns，关心"哪里出问题、为什么、先修什么"。
- **P2 – Daniel, Ad Sales Manager**：关心"怎么用数据讲一个让客户续费/加预算的故事"。
- **P3 – Grace, Account Manager**：关心"给客户的建议是否专业、有依据、能落地"。

### 1.4 产品目标与成功指标

| 目标 | 指标（North Star / Guardrail） | MVP 目标值（演示环境内测量） |
|---|---|---|
| 降低分析成本 | 从上传数据到看到异常列表的时间 | < 10 秒（5k 行数据） |
| 提高优化效率 | 每个异常附带可执行建议的比例 | 100% |
| 报告生成提效 | 从选择 campaign 到生成可审核报告草稿 | < 60 秒（含 LLM 调用） |
| **数值可信（Guardrail）** | AI 文本中数字与计算结果一致率 | 目标 100%，不一致即标红拦截 |
| 事实一致性 | AI 论断可追溯到 Fact ID 的比例 | 以评测模块真实运行结果为准 |
| 人工接受率 | HITL 中被"直接接受"的建议占比 | 以实际审核记录为准 |

> 注：上表"目标值"是设计目标，不是评测结果。评测页面只展示真实运行产生的数据，无运行记录时显示空状态。

### 1.5 用户故事（节选）

| ID | 作为… | 我想要… | 以便… |
|---|---|---|---|
| US-01 | Ad Ops | 上传 CSV/Excel 或一键加载模拟数据 | 快速开始分析 |
| US-02 | Ad Ops | 看到整体及分 campaign 的 CTR/CPC/CPM/CVR/CPA/ROAS 及趋势 | 掌握投放健康度 |
| US-03 | Ad Ops | 系统自动标出 CPA 飙升、CVR 下跌等异常 | 不再人工巡检 |
| US-04 | Ad Ops | 点击异常看到 AI 解释的可能原因及依据 | 快速定位问题 |
| US-05 | AM | 获得按优先级排序、可执行的优化建议 | 知道先做什么 |
| US-06 | AM | 检索指标定义、优化策略、历史案例 | 给出专业依据 |
| US-07 | Sales | 一键生成英文 Campaign Performance Report | 节省写报告时间 |
| US-08 | Sales/AM | 审核、编辑、确认 AI 内容后再导出 | 确保对外内容准确 |
| US-09 | PM/Lead | 查看 AI 数值准确性、一致性、延迟等评测结果 | 判断 AI 是否可上线 |

### 1.6 功能需求

#### F1 数据上传（Data Ingestion）
- 支持 `.csv`、`.xlsx`；单文件 ≤ 20MB / ≤ 100k 行。
- 必填字段：`date, campaign_id 或 campaign_name（至少一个）, impressions, clicks, spend, conversions`；可选：`revenue, ad_group, channel, objective, region, device, creative_id`。
  - *Phase 1 调整*：`revenue` 改为可选。缺失时存为 NULL（未知），Revenue/ROAS 显示 "—"，而不是当作 0 —— 避免把"没有数据"误算成"ROAS = 0"。
- 字段映射：自动识别常见别名（如 `cost`→`spend`, `conv`→`conversions`），无法识别时让用户手动映射。
- 数据校验：类型、负值、`clicks > impressions`、`conversions > clicks`、缺失日期等，生成**数据质量报告**（警告 vs 阻断）。
- **"Load Demo Dataset"** 按钮：加载内置模拟数据集（带注入异常，见 5.3），界面持续显示 `SYNTHETIC DATA` 徽标。

#### F2 数据分析看板（Overview + Campaign Analytics）
- KPI 卡片：Spend, Impressions, Clicks, Conversions, Revenue, CTR, CPC, CPM, CVR, CPA, ROAS，含环比（PoP）变化。
- 趋势图（Recharts）：按日/周，可切换指标，可叠加异常标记点。
- Campaign 表格：可排序、筛选（channel/region/objective），健康度标签。
- Campaign 详情：单 campaign 指标趋势、维度拆分（ad_group / device / region）。
- 日期范围选择 + 对比周期。

#### F3 异常检测（Anomaly Detection）
- 检测类型：CPA/CPC/CPM 上升、CTR/CVR/ROAS 下降、Spend 突增（pacing）、转化归零。
- 方法（见 5.2）：鲁棒 Z-score（Median/MAD）+ 周期对比 + 显著性检验。
- 每个异常输出：指标、对象、时间窗、基线值、当前值、变化幅度、严重度（High/Med/Low）、预估影响（如超额花费 `excess_spend`）。

#### F4 AI 智能洞察（AI Insights）
- 输入：结构化 Fact 包（只含 Python 计算结果）+ RAG 检索片段。
- 输出：结构化 JSON —— 可能原因（hypotheses）、支撑证据（引用 Fact ID / KB ID）、置信度、需进一步验证的数据。
- 所有数字由**模板占位符**渲染（`{{fact:F12.current_value}}`），LLM 不直接写数值；Numeric Guard 二次校验。

#### F5 RAG 知识库（Knowledge Base）
- 预置三类文档（全部为本项目自写的通用知识/虚构案例，明确标注）：
  1. 指标定义与计算口径
  2. 广告优化策略手册（出价、定向、素材、落地页、预算节奏）
  3. 历史案例（虚构、标注 `Fictional Case Study`）
- 支持上传 `.md/.txt/.pdf`，分块、向量化、入库。
- 搜索页：语义检索 + 显示来源与相似度。

#### F6 AI 优化建议（Recommendations）
- 每条建议：Action（动词开头）、Target（对象）、Rationale（引用 Fact/KB）、Expected Impact、Effort、Priority。
- 优先级：`Priority Score = Impact × Confidence ÷ Effort`（ICE 变体），其中 **Impact 由 Python 根据异常预估影响计算**，Confidence/Effort 由 LLM 给出档位（1–3）并可人工调整。

#### F7 Sales Enablement — 报告生成
- 英文 Campaign Performance Report，结构：Executive Summary / Key Metrics Table / Performance Highlights / Issues & Root-Cause Analysis / Recommendations & Next Steps / Appendix (Methodology & Data Disclaimer)。
- 数字表格由 Python 直接生成，LLM 只写叙述段落。
- 语气可选：Executive（精简）/ Detailed（详细）。
- 导出：Markdown、HTML（可打印为 PDF）。

#### F8 Human-in-the-loop
- 所有 AI 内容状态机：`draft → in_review → approved / rejected`，可 `edited`。
- 段落级编辑、接受、拒绝、重新生成；记录审核人、时间、修改前后 diff。
- 报告只有在全部段落 `approved` 后才可导出"Final"版本，否则带 `DRAFT` 水印。

#### F9 AI Evaluation
- 四个维度：数值准确性、事实一致性、建议有效性、生成延迟（详见 5.6）。
- 一键运行评测集，保存每次运行结果，支持对比不同模型/Prompt 版本。
- **只展示真实运行结果**，无数据时为空状态。

### 1.7 非功能需求
- **本地一键运行**：`docker compose up` 或 `make dev`；无 API Key 时可用 **Mock LLM 模式**跑通全流程（界面明确标注 "Mock LLM – output is templated, not model-generated"）。
- **可配置 LLM**：OpenAI 兼容接口（覆盖 OpenAI / DeepSeek / Qwen / 本地 Ollama 等）+ Anthropic；通过 `.env` 配置 provider、model、base_url。
- **安全**：API Key 只存于后端 `.env`，不入库、不传前端、不提交 Git。
- **可观测**：每次 LLM 调用记录 prompt 版本、模型、token、延迟、是否通过校验。
- **性能**：10 万行数据聚合 < 3 秒。
- 默认英文界面。

---

## 2. 系统架构

### 2.1 总体架构

```mermaid
flowchart LR
  subgraph FE[Frontend · React + Vite + Tailwind + Recharts]
    P1[Overview] --- P2[Campaign Analytics] --- P3[AI Insights]
    P4[Knowledge Base] --- P5[Report Generator] --- P6[AI Evaluation]
  end

  FE -- REST/JSON --> API[FastAPI Gateway]

  subgraph BE[Backend · Python]
    API --> ING[Ingestion & Validation<br/>pandas]
    API --> MET[Metrics Engine<br/>pandas / numpy]
    API --> ANO[Anomaly Detector<br/>numpy / scipy]
    API --> AIW[AI Orchestrator]
    API --> EVA[Evaluation Runner]
    AIW --> FACT[Fact Builder]
    AIW --> RAG[RAG Retriever]
    AIW --> LLM[LLM Gateway<br/>OpenAI-compat / Anthropic / Mock]
    AIW --> GUARD[Output Validator<br/>Numeric Guard + Schema + Citation Check]
    MET --> FACT
    ANO --> FACT
  end

  ING --> DB[(SQLite)]
  MET --> DB
  AIW --> DB
  EVA --> DB
  RAG --> VDB[(ChromaDB<br/>persistent)]
```

### 2.2 关键设计原则

| 原则 | 落地方式 |
|---|---|
| 数字只来自 Python | Metrics Engine 是唯一数字来源；LLM 输入为 Fact JSON，输出数字用占位符；Numeric Guard 正则抽取输出中所有数字，与 Fact 比对（容差 0.5%），不一致则拦截/标红。 |
| LLM 可替换 | `LLMProvider` 抽象接口：`generate(messages, schema) -> (json, usage, latency)`；实现 `OpenAICompatProvider`、`AnthropicProvider`、`MockProvider`。 |
| 可追溯 | 每个 AI 论断须带 `evidence: [fact_id | kb_chunk_id]`；无证据的论断被标记为 `unsupported`。 |
| Prompt 版本化 | prompts 存放于 `backend/app/prompts/*.yaml`，带 `version`，每次调用记录版本号。 |
| 离线可演示 | Mock 模式 + 本地 embedding，无网络也可完成整套演示。 |

### 2.3 技术选型

| 层 | 选型 | 说明 |
|---|---|---|
| 前端 | React 18 + Vite + TypeScript + Tailwind CSS + Recharts + React Router + TanStack Query | 企业 SaaS 风格，组件自写（可选 shadcn/ui 风格） |
| 后端 | FastAPI + Pydantic v2 + SQLAlchemy 2.0 | 自动生成 OpenAPI 文档 |
| 计算 | pandas, numpy, scipy | 确定性计算 |
| 向量库 | **ChromaDB**（persistent client） | 比 FAISS 自带元数据过滤与持久化，更适合 MVP |
| Embedding | 默认 Chroma 内置 `all-MiniLM-L6-v2`（ONNX，本地运行）；可选 API embedding | 首次运行需下载约 80MB 模型 |
| 存储 | SQLite | 单文件、零配置 |
| 测试 | pytest + httpx（后端），Vitest + Testing Library（前端），Playwright（E2E 演示流程，可选） | |
| 部署 | Docker Compose + 本地脚本 | |

### 2.4 目录结构（规划）

```
adinsight-copilot/
├── backend/
│   ├── app/
│   │   ├── main.py
│   │   ├── config.py               # .env 配置
│   │   ├── api/                    # routers: datasets, metrics, anomalies, insights, kb, reports, eval
│   │   ├── core/
│   │   │   ├── ingestion.py
│   │   │   ├── metrics.py          # 唯一数字来源
│   │   │   ├── anomaly.py
│   │   │   └── facts.py
│   │   ├── ai/
│   │   │   ├── llm/                # base.py, openai_compat.py, anthropic.py, mock.py
│   │   │   ├── rag.py
│   │   │   ├── orchestrator.py
│   │   │   ├── validator.py        # numeric guard, citation check
│   │   │   └── prompts/*.yaml
│   │   ├── eval/                   # metrics, runner, datasets
│   │   ├── db/                     # models.py, session.py
│   │   └── schemas/                # pydantic
│   ├── data/
│   │   ├── demo/                   # synthetic_campaigns.csv (+ generator script)
│   │   └── kb/                     # 自写知识库 markdown
│   ├── scripts/generate_demo_data.py
│   └── tests/
├── frontend/
│   └── src/{pages,components,api,hooks,lib}
├── docs/                           # PLANNING.md, ARCHITECTURE.md, TEST_REPORT.md
├── docker-compose.yml
├── Makefile
├── .env.example
└── README.md
```

### 2.5 主要 API

| Method | Path | 说明 |
|---|---|---|
| POST | `/api/datasets/upload` | 上传 CSV/Excel，返回映射建议+质量报告 |
| POST | `/api/datasets/demo` | 加载模拟数据集 |
| GET | `/api/datasets` / `/{id}` | 数据集列表/详情 |
| GET | `/api/metrics/overview?dataset_id&start&end&compare` | KPI + PoP |
| GET | `/api/metrics/timeseries?...&metric&granularity&campaign_id` | 趋势 |
| GET | `/api/metrics/campaigns?...` | Campaign 表 |
| POST | `/api/anomalies/detect` | 运行异常检测 |
| GET | `/api/anomalies?dataset_id` | 异常列表 |
| POST | `/api/insights/generate` | 针对异常生成洞察+建议 |
| PATCH | `/api/ai-items/{id}` | HITL：编辑/接受/拒绝 |
| GET/POST | `/api/kb/documents` · `/api/kb/search` | 知识库 |
| POST | `/api/reports` · GET `/api/reports/{id}` · POST `/{id}/export` | 报告 |
| POST | `/api/eval/runs` · GET `/api/eval/runs/{id}` | 评测 |
| GET | `/api/settings/llm` | 当前 LLM 配置（不含 key） |

---

## 3. 用户使用流程

### 3.1 端到端演示流程（Demo Script，约 5 分钟）

```mermaid
flowchart TD
  A[打开 App] --> B{有自己的数据?}
  B -- 否 --> C[Load Demo Dataset<br/>显示 SYNTHETIC 标识]
  B -- 是 --> D[上传 CSV/Excel → 字段映射 → 质量报告]
  C --> E[Overview Dashboard<br/>KPI + 趋势 + Top 异常]
  D --> E
  E --> F[Campaign Analytics<br/>下钻某个 campaign]
  F --> G[AI Insights<br/>查看异常 → Generate Insight]
  G --> H[查看原因假设 + 证据引用<br/>Fact / KB 来源]
  H --> I[优先级建议列表<br/>Accept / Edit / Reject]
  I --> J[Report Generator<br/>选择客户+campaign+周期]
  J --> K[逐段审核 HITL]
  K --> L{全部 Approved?}
  L -- 否 --> K
  L -- 是 --> M[Export Final Report<br/>Markdown / HTML-PDF]
  M --> N[AI Evaluation<br/>运行评测 → 查看准确性/一致性/延迟]
```

### 3.2 角色视角
- **Ad Ops**：Overview → Anomalies → Insight → 执行建议
- **Sales**：Report Generator → 审核 → 导出发给客户
- **AM**：Knowledge Base 检索 → Insight 中引用 → 编辑建议
- **PM / AI Lead**：AI Evaluation → 对比模型/Prompt 版本

### 3.3 页面信息架构

| 页面 | 核心模块 |
|---|---|
| **Overview Dashboard** | 数据集切换 · 日期范围 · 11 个 KPI 卡（含 PoP）· 主趋势图 · Top 5 异常 · 数据来源/模拟标识 |
| **Campaign Analytics** | Campaign 表（排序/筛选/健康度）· 详情抽屉：多指标趋势、维度拆分、该 campaign 的异常 |
| **AI Insights** | 左：异常列表（严重度筛选）· 右：洞察卡（原因假设、证据、置信度）+ 建议列表（优先级、HITL 操作）· 模型/Prompt 版本与延迟 |
| **Knowledge Base** | 文档列表（类型标签）· 上传 · 语义搜索与命中片段 |
| **Report Generator** | 配置面板（campaign、周期、语气）· 报告编辑器（段落级状态）· 预览 · 导出 |
| **AI Evaluation** | 运行评测 · 运行历史 · 维度分数卡 · 失败用例明细 · 延迟分布 |

---

## 4. 数据库设计

### 4.1 ER 概览

```mermaid
erDiagram
  datasets ||--o{ ad_records : contains
  datasets ||--o{ anomalies : has
  anomalies ||--o{ ai_items : explains
  datasets ||--o{ reports : for
  reports ||--o{ ai_items : sections
  ai_items ||--o{ review_logs : audited_by
  llm_calls ||--o{ ai_items : produced
  kb_documents ||--o{ kb_chunks : split_into
  eval_runs ||--o{ eval_results : contains
  eval_cases ||--o{ eval_results : evaluated_in
```

### 4.2 表结构

**datasets**
| 字段 | 类型 | 说明 |
|---|---|---|
| id | INTEGER PK | |
| name | TEXT | |
| source_type | TEXT | `synthetic` / `upload` |
| is_synthetic | BOOLEAN | 模拟数据强制为 true，UI 据此显示标识 |
| file_name | TEXT | |
| row_count | INTEGER | |
| date_min / date_max | DATE | |
| column_mapping | JSON | 原始列 → 标准列 |
| quality_report | JSON | 校验结果 |
| created_at | DATETIME | |

**ad_records**（标准化后的明细，粒度：日 × campaign × ad_group × 维度）
| 字段 | 类型 |
|---|---|
| id | INTEGER PK |
| dataset_id | FK → datasets |
| date | DATE（索引） |
| campaign_id / campaign_name | TEXT（索引） |
| ad_group | TEXT NULL |
| channel / objective / region / device / creative_id | TEXT NULL |
| impressions / clicks / conversions | INTEGER |
| spend / revenue | REAL |

> 派生指标（CTR 等）**不落库**，每次由 Metrics Engine 从原始量聚合计算（避免"平均的平均"错误：CTR = ΣClicks/ΣImpressions，而不是日 CTR 的平均）。

**anomalies**
| 字段 | 类型 | 说明 |
|---|---|---|
| id | INTEGER PK | |
| dataset_id | FK | |
| detection_run_id | TEXT | 同一批检测 |
| scope_type / scope_id | TEXT | `account` / `campaign` / `ad_group` |
| metric | TEXT | CPA, CVR… |
| direction | TEXT | up / down |
| anomaly_type | TEXT | `spike`, `drop`, `level_shift`, `zero_conversion`, `overpacing` |
| window_start / window_end | DATE | |
| baseline_value / current_value | REAL | |
| change_pct | REAL | |
| robust_z / p_value | REAL | |
| severity | TEXT | high/medium/low |
| est_impact | JSON | 如 `{"excess_spend": 1234.5}` |
| fact_id | TEXT | 对应 Fact，如 `F-A-0012` |

**ai_items**（所有 AI 生成内容的统一表，HITL 的核心）
| 字段 | 类型 | 说明 |
|---|---|---|
| id | INTEGER PK | |
| item_type | TEXT | `insight`, `recommendation`, `report_section` |
| parent_type / parent_id | TEXT/INT | 关联 anomaly 或 report |
| section_key | TEXT NULL | 报告段落 key |
| content_json | JSON | 结构化输出（AI 原始） |
| rendered_text | TEXT | 占位符渲染后的文本 |
| edited_text | TEXT NULL | 人工修改后 |
| evidence | JSON | `[{"type":"fact","id":"F-A-0012"},{"type":"kb","id":"kb_31#2"}]` |
| priority_score / impact / confidence / effort | REAL/INT NULL | 建议专用 |
| validation | JSON | numeric guard / schema / citation 结果 |
| status | TEXT | draft / in_review / approved / rejected |
| llm_call_id | FK → llm_calls | |
| created_at / updated_at | DATETIME | |

**review_logs**
| 字段 | 类型 |
|---|---|
| id, ai_item_id(FK), action(`edit/approve/reject/regenerate`), reviewer, before_text, after_text, comment, created_at |

**reports**
| 字段 | 类型 | 说明 |
|---|---|---|
| id | PK | |
| dataset_id | FK | |
| title, client_name | TEXT | client_name 演示时为虚构名称 |
| campaign_ids | JSON | |
| period_start / period_end / compare_start / compare_end | DATE | |
| tone | TEXT | executive / detailed |
| metrics_snapshot | JSON | 生成时的数字快照（保证报告可复现） |
| status | TEXT | draft / final |
| version | INTEGER | |
| created_at / finalized_at | DATETIME | |

**llm_calls**
| 字段 | 类型 |
|---|---|
| id, provider, model, prompt_name, prompt_version, input_tokens, output_tokens, latency_ms, status(`ok/error/validation_failed`), error, request_hash, created_at |

**kb_documents**
| 字段 | 类型 |
|---|---|
| id, title, doc_type(`metric_definition/strategy/case_study/custom`), source(`builtin/upload`), is_fictional, file_name, chunk_count, created_at |

**kb_chunks**（元数据镜像，向量存于 ChromaDB，`chroma_id` 关联）
| 字段 | 类型 |
|---|---|
| id, document_id(FK), chunk_index, text, chroma_id, token_count |

**eval_cases**
| 字段 | 类型 | 说明 |
|---|---|---|
| id | PK | |
| suite | TEXT | `numeric`, `anomaly_detection`, `consistency`, `recommendation`, `latency` |
| input | JSON | Fact 包/数据切片 |
| expected | JSON | 期望（如注入异常的 ground truth） |
| source | TEXT | `synthetic_injected` / `human_labeled` |

**eval_runs**
| 字段 | 类型 |
|---|---|
| id, name, provider, model, prompt_versions(JSON), started_at, finished_at, summary(JSON), status |

**eval_results**
| 字段 | 类型 |
|---|---|
| id, run_id(FK), case_id(FK), metric_name, score, passed, details(JSON), latency_ms |

---

## 5. AI 工作流设计

### 5.1 核心流水线（Insight & Recommendation）

```mermaid
sequenceDiagram
  participant U as User
  participant API as FastAPI
  participant M as Metrics/Anomaly (Python)
  participant F as Fact Builder
  participant R as RAG (ChromaDB)
  participant L as LLM Gateway
  participant V as Validator
  participant DB as SQLite

  U->>API: Generate insight for anomaly A12
  API->>M: 计算 anomaly 上下文 (趋势、维度拆分、相关指标变化)
  M->>F: 原始数字
  F->>F: 生成 Fact 包 (每个数字有 fact_id)
  F->>R: 用 "metric + direction + 维度信号" 构造检索 query
  R-->>F: Top-k 策略/案例/定义片段 (带 chunk_id)
  F->>L: system prompt + facts JSON + kb context + output JSON schema
  L-->>V: 结构化 JSON (占位符引用数字)
  V->>V: Schema 校验 → 引用存在性校验 → 占位符渲染 → Numeric Guard
  alt 校验失败
    V->>L: 带错误信息重试 1 次
  end
  V->>DB: 保存 ai_items (status=draft) + llm_calls
  API-->>U: 洞察 + 建议 (带证据、校验状态)
```

### 5.2 确定性计算层

**指标口径**（全部基于聚合后的原始量，分母为 0 时返回 `null`，UI 显示 "—"）：

| 指标 | 公式 |
|---|---|
| CTR | Clicks / Impressions |
| CPC | Spend / Clicks |
| CPM | Spend / Impressions × 1000 |
| CVR | Conversions / Clicks |
| CPA | Spend / Conversions |
| ROAS | Revenue / Spend |

**异常检测**（多方法组合，降低误报）：
1. **Robust Z-score**：对每个 scope × 指标的日序列，用滚动 14 天 Median 与 MAD 计算 `z = 0.6745·(x − median)/MAD`，|z| > 3.5 触发候选。
2. **Period-over-Period**：当前 7 天 vs 前 7 天，变化超过阈值（如 CPA +25%、CVR −20%）且基数满足最小样本（如 clicks ≥ 100、conversions ≥ 10）。
3. **显著性检验**：比率型指标用两比例 z 检验（CTR/CVR，scipy），p < 0.05 才升级为 medium/high。
4. **规则**：转化连续 ≥ 2 天为 0 但花费 > 0；日花费 > 历史 P95 的 1.5 倍（overpacing）。
5. **严重度**：结合 |change_pct|、显著性与 **est_impact**（例如 `excess_spend = spend_current − conversions_current × CPA_baseline`）。
> *Phase 3 实现调整*（详见 TEST_REPORT Phase 3）：日级鲁棒 Z-score 对比率指标噪声太大（日 CVR 波动约 13%，−33% 的真实下跌 z 仅约 2.5），因此比率指标改为"7 天窗口 vs 前 21 天基线 + 单侧 Mann-Whitney U 检验（p < 0.001）"；鲁棒 Z-score 只用于花费（超投）。两比例 z 检验不用于判定，因为日间真实波动大于二项分布假设，会高估显著性。阈值在演示种子上调定，并在 20 个未参与调参的种子上验证。

6. **根因信号（确定性）**：对异常 campaign 做维度拆分贡献度分析（哪个 ad_group/device/region 贡献了多少变化），作为 Fact 交给 LLM —— LLM 只负责"解释"，不负责"发现"。

### 5.3 模拟数据集设计

- 脚本 `scripts/generate_demo_data.py`，固定随机种子，可复现。
- 约 90 天 × 12 campaigns × 3 ad_groups × 3 devices ≈ 9–10k 行。
- 虚构品牌与 campaign 名（如 `Northwind Outdoor – Spring Sale`），channel 用泛化名称（`Social Feed`, `Search`, `Video`, `Display`），**不使用任何真实平台名**。
- 文件头与数据集元数据标注：`SYNTHETIC DEMO DATA – generated by AdInsight Copilot, not from any real ad platform`。
- **注入已知异常**（作为评测 ground truth）：如 C03 第 70 天起 CPA +60%（落地页转化下降）、C07 第 55 天 CTR 骤降（素材疲劳）、C10 第 80 天 overpacing、C05 连续 3 天零转化（追踪故障）。注入清单存于 `demo/injected_anomalies.json`。

### 5.4 Fact 包与防幻觉机制

```json
{
  "facts": [
    {"id": "F1", "scope": "campaign:C03", "metric": "CPA", "window": "2026-03-11..2026-03-17",
     "current_value": 48.20, "baseline_value": 30.10, "change_pct": 0.601, "unit": "USD"},
    {"id": "F2", "scope": "campaign:C03", "metric": "CTR", "change_pct": -0.02, "...": "..."},
    {"id": "F3", "scope": "campaign:C03/device:mobile", "metric": "CVR", "contribution_to_change": 0.78}
  ],
  "data_disclaimer": "synthetic"
}
```

LLM 输出示例（数字一律用占位符）：
```json
{
  "hypotheses": [{
    "title": "Post-click conversion drop on mobile",
    "explanation": "CPA rose to {{F1.current_value}} ({{F1.change_pct|pct}}) while CTR stayed flat ({{F2.change_pct|pct}}), and mobile accounts for {{F3.contribution_to_change|pct}} of the CVR decline...",
    "evidence": ["F1", "F2", "F3", "kb:strategy_landing_page#2"],
    "confidence": "medium",
    "validation_needed": "Check landing page load time and tracking on mobile."
  }],
  "recommendations": [...]
}
```

**Validator 三道关**：
1. **Schema**：Pydantic 校验 JSON 结构；
2. **Citation**：evidence 中每个 ID 必须存在于 Fact 包或检索结果中；占位符引用的 Fact 必须存在；
3. **Numeric Guard**：渲染后，抽取文本中所有"裸数字"（非占位符生成的），若 LLM 自行写了数字且与任何 Fact 不匹配（容差 0.5%）→ 标记 `numeric_violation`，重试一次，仍失败则在 UI 标红并阻止 approve 前须人工修改。

### 5.5 RAG 设计
- 分块：按 Markdown 标题 + 约 400 tokens，重叠 50。
- 检索：Chroma 向量检索 Top-8 → 按 `doc_type` 做配额（定义 ≤2、策略 ≤4、案例 ≤2）→ Top-5 送入 Prompt。
- Query 构造：模板化 `"{metric} {direction} {anomaly_type}; signals: {top_contributing_dimensions}"`，避免让 LLM 自由改写 query 引入噪声。
- 知识库演示内容全部由本项目编写，案例标注 `Fictional Case Study`。

### 5.6 报告生成工作流
1. 用户选择 dataset / campaigns / 周期 / 语气；
2. Python 生成 `metrics_snapshot` 和所有表格（Markdown 表）；
3. 收集该范围内**已 approved** 的洞察与建议（优先）+ 未审核的作为候选；
4. LLM 按段落生成叙述（Executive Summary、Highlights、Issues、Next Steps），同样走占位符 + Validator；
5. 段落进入 HITL；全部 approved → Final 导出；附录自动加入方法说明与 **数据来源声明**。

### 5.7 AI Evaluation 设计

| 维度 | 怎么测 | 指标 | 判定方式 |
|---|---|---|---|
| **数值准确性** | 对 AI 输出中所有数字与 Fact 比对 | Numeric Accuracy = 匹配数字 / 全部数字；违规率 | 确定性（规则） |
| **异常检测质量**（辅助） | 用注入异常作为 ground truth | Precision / Recall / F1 | 确定性 |
| **事实一致性** | ① 引用有效率（evidence 指向存在的 Fact/KB）② 论断方向一致（文本说"上升"而 Fact change_pct < 0 → 矛盾）③ 可选 LLM-as-Judge 对 "claim ↔ fact" 打分 | Citation Validity、Contradiction Rate、Judge Score | ①② 确定性；③ 标注为 LLM 评判，可关闭 |
| **建议有效性** | ① 规则检查：动词开头、有明确对象、引用异常、可执行（非空泛）② 与注入异常的"预期建议类别"匹配（如 CTR 骤降 → creative refresh）③ HITL 接受率 | Rule Pass Rate、Category Match Rate、Human Acceptance Rate | ①② 确定性；③ 来自真实审核记录 |
| **生成延迟** | 记录每次 LLM 调用与端到端耗时 | p50 / p95 / max，tokens | 确定性 |

**原则**：
- 评测页只显示 `eval_runs` 中真实存在的运行结果；Mock 模式下运行的评测会被明确标记为 `Mock LLM`，其分数不代表任何真实模型能力。
- 测试报告（`docs/TEST_REPORT.md`）只记录实际执行的命令与输出。

### 5.8 Prompt 管理
- `prompts/insight.v1.yaml`、`recommendation.v1.yaml`、`report_section.v1.yaml`、`judge_consistency.v1.yaml`。
- System Prompt 关键约束：只能使用提供的 facts；数字必须用占位符；不知道就说需要更多数据；不得提及真实平台；输出必须为 JSON。

---

## 6. MVP 功能范围

### ✅ In Scope（MVP）
| 模块 | MVP 内容 |
|---|---|
| 数据上传 | CSV/XLSX 上传、别名自动映射、质量校验、模拟数据一键加载 |
| 看板 | Overview + Campaign Analytics，11 个指标，日粒度趋势，PoP 对比，筛选 |
| 异常检测 | Robust Z + PoP + 两比例检验 + 零转化/overpacing 规则，维度贡献拆分 |
| AI 洞察 & 建议 | Fact 包 + RAG + 结构化输出 + 三道校验 + 优先级打分 |
| 知识库 | 内置约 15–20 篇自写文档；上传 md/txt；语义搜索 |
| 报告 | 英文报告、两种语气、段落级 HITL、Markdown/HTML 导出 |
| HITL | 编辑/接受/拒绝/重新生成 + 审计日志 |
| 评测 | 5 个维度的评测套件、运行历史、失败明细 |
| LLM | OpenAI 兼容 + Anthropic + Mock 三种 provider |
| 交付 | README、部署说明、测试报告、Docker Compose |

### ❌ Out of Scope（后续迭代）
- 用户登录/多租户/权限（MVP 用单一本地用户，reviewer 名称可填写）
- 直连真实广告平台 API
- PDF 上传解析进知识库（可作为 P2 增强）、原生 PDF 导出（MVP 用浏览器打印 HTML）
- 预测/预算分配优化模型、归因建模
- 多语言报告（MVP 仅英文）
- 定时报告与邮件发送

---

## 7. 分阶段开发计划

每个阶段结束：跑测试 → 输出阶段测试结果 → 你确认后进入下一阶段。

| 阶段 | 内容 | 交付物 | 阶段测试 |
|---|---|---|---|
| **Phase 0 · 脚手架** | 仓库结构、FastAPI/React 骨架、SQLite 模型、配置、Makefile、Docker | 前后端可启动，健康检查通过 | `pytest` 冒烟；前端 build |
| **Phase 1 · 数据与指标引擎** | 模拟数据生成器（含注入异常）、上传/映射/校验、Metrics Engine、指标 API | demo CSV、`/api/metrics/*` | 指标单元测试（手算样例对比、零除、聚合口径）、上传异常文件测试 |
| **Phase 2 · 看板 UI** | 布局与导航、Overview、Campaign Analytics、Recharts 趋势 | 两个可交互页面 | 前端组件测试、手动走查截图 |
| **Phase 3 · 异常检测** | 检测算法、严重度与影响、维度贡献拆分、异常 API + UI 标注 | 异常列表 | 对注入异常的 Precision/Recall 测试、边界（小样本、全零）测试 |
| **Phase 4 · LLM 网关 + RAG** | Provider 抽象（含 Mock）、KB 文档编写与入库、检索 API、Knowledge Base 页面 | 可检索知识库 | Provider 单测（mock HTTP）、检索命中测试 |
| **Phase 5 · AI 洞察与建议 + HITL** | Fact Builder、Prompt、Validator、优先级、AI Insights 页面、审核操作 | 端到端洞察 | Validator 单测（伪造违规输出必须被拦截）、HITL 状态机测试 |
| **Phase 6 · 报告生成** | 报告编排、段落 HITL、导出 | Report Generator 页面 | 报告数字与 snapshot 一致性测试、未审核禁止 Final 导出测试 |
| **Phase 7 · AI Evaluation** | 评测用例生成、Runner、评测页面 | 评测模块 | 评测指标函数自身的单元测试；用 Mock 与（若有 Key）真实模型各跑一次并如实记录 |
| **Phase 8 · 打磨与交付** | UI 打磨、空状态/错误态、README、部署说明、TEST_REPORT、演示脚本 | 可上传 GitHub 的仓库 | 全量测试 + E2E 演示流程 |

---

## 8. 验收标准

### 8.1 功能验收
| # | 标准 |
|---|---|
| AC-01 | 点击 Load Demo Dataset 后 5 秒内 Overview 展示全部 KPI，且页面始终可见 `SYNTHETIC DATA` 标识 |
| AC-02 | 上传含别名列的 CSV/XLSX 可自动映射；缺必填列时给出明确错误；非法值出现在质量报告中 |
| AC-03 | 任一 KPI 数值与独立手算（pandas 测试脚本）结果完全一致（浮点误差 < 1e-9）；分母为 0 显示 "—" |
| AC-04 | 对模拟数据的注入异常，检测 Recall = 100%（注入的 4+ 个异常全部检出），误报数在测试报告中如实记录 |
| AC-05 | 每条 AI 洞察均带至少 1 个有效 Fact 引用；点击引用可看到对应数字来源 |
| AC-06 | 人为构造"LLM 自行写错数字"的输出，Numeric Guard 100% 拦截（单元测试覆盖） |
| AC-07 | 每条建议均有 Priority Score，列表按分数降序；Impact 的计算可在 UI 查看公式 |
| AC-08 | 知识库搜索返回来源文档与片段；虚构案例带 `Fictional` 标签 |
| AC-09 | 报告包含 6 个规定章节，表格数字与 `metrics_snapshot` 一致；附录含数据声明 |
| AC-10 | 存在未 approved 段落时只能导出 DRAFT（带水印）；全部 approved 后可导出 Final |
| AC-11 | 每次 HITL 操作写入 review_logs，可查看修改前后 |
| AC-12 | 评测可一键运行，输出 5 个维度结果并持久化；无运行时页面为空状态，不显示任何示例分数 |
| AC-13 | 无 API Key 时 Mock 模式可完整跑通演示流程，且 Mock 输出处处标注 |

### 8.2 非功能验收
| # | 标准 |
|---|---|
| NF-01 | 新机器按 README 在 10 分钟内启动（Docker 或本地两种方式） |
| NF-02 | 后端核心模块（metrics / anomaly / validator / eval）测试覆盖率 ≥ 80% |
| NF-03 | API Key 不出现在前端、日志、数据库、Git 仓库中（`.env` 在 `.gitignore`） |
| NF-04 | 10 万行数据 Overview 接口 < 3 秒（本机实测并记录在测试报告） |
| NF-05 | 所有页面有加载态、空状态、错误态 |
| NF-06 | 仓库中任何文档、数据、UI 不声称数据来自真实广告平台 |

### 8.3 交付物清单
- [ ] 源代码（backend / frontend）
- [ ] `README.md`（产品介绍、截图、功能、架构图、快速开始、演示脚本、PM 视角的设计取舍）
- [ ] `docs/DEPLOYMENT.md`（Docker / 本地 / 环境变量 / 切换模型）
- [ ] `docs/TEST_REPORT.md`（真实测试命令、结果、覆盖率、已知问题）
- [ ] `docs/PLANNING.md`（本文档）
- [ ] 模拟数据集 + 生成脚本 + 注入异常清单
- [ ] `.env.example`

---

## 9. 待确认事项

1. **默认 LLM Provider**：建议 OpenAI 兼容接口（可接 OpenAI / DeepSeek / Qwen / Ollama）+ Anthropic + Mock 三种都做。你手上实际有哪家的 API Key？这决定 Phase 7 能否跑真实模型评测。
2. **向量库**：建议 ChromaDB（持久化、元数据过滤方便）。是否同意？
3. **Embedding**：建议本地 `all-MiniLM-L6-v2`（免费、离线，首次下载约 80MB）。是否接受？
4. **产品名**：暂定 **AdInsight Copilot**，可更改。
5. **报告导出**：MVP 用 Markdown + 可打印 HTML（浏览器另存 PDF），是否需要原生 PDF？
6. **运行方式**：本地是否已装 Python 3.11+、Node 18+？是否需要 Docker 作为首选？
