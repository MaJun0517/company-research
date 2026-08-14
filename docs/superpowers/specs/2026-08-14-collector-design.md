# 采集层设计：anysearch + crawl4ai 两阶段 — 设计文档

- 日期：2026-08-14
- 状态：设计已获用户批准，待实现

## 背景

现有采集完全依赖 `claude -p` 子进程内置的 `WebSearch`，而该子进程走 DeepSeek 兼容端点，搜索能力受限。为提高数据质量（报告质量的上限），引入专用检索工具：**anysearch**（搜索层）+ **crawl4ai**（抓取层），在 Python 侧采集结构化事实，再让 claude 基于事实组稿。

两个工具均已验证可用：
- anysearch：CLI + JSON-RPC（`https://api.anysearch.com/mcp`，方法 `tools/call`，工具 `search`/`batch_search`/`extract`/`get_sub_domains`；batch 上限 5 查询/次；匿名可用）
- crawl4ai：Docker 容器 `tender-crawl4ai`（`unclecode/crawl4ai:0.9.2`），`http://localhost:11237`，需 `CRAWL4AI_API_TOKEN`（Bearer）

## 决策记录

1. **职责划分**：Python 用 anysearch+crawl4ai 采集 facts.md 作为权威数据；claude -p 组稿时**优先基于 facts**，仍保留 WebSearch 补充缺口（安全网）。
2. **查询规划**：静态查询模板 `collection_spec`（按报告章节，`{company}` 占位），确定、可控、零额外 claude 调用；缺口由 claude 兜底补。
3. **crawl4ai 角色**：anysearch 负责搜索发现 URL；crawl4ai 抓每报告 top 3-5 个 URL 成 markdown。
4. **垂直搜索**：best-effort。`finance`/`business` 域偏美股（us_stock、SEC filings、ticker 参数），对 A/H 股/中国公司不友好；垂直查询在可解析出 sub_domain + 必填参数时使用，否则**回退通用搜索**。
5. **facts.md 保留原始采集**（标题+URL+片段+全文），提炼交给 claude，不做两源交叉去重（v1）。
6. **失败降级**：任一采集工具失败 → 跳过 facts，prompt 不带采集数据，行为与现状一致。

## 架构

```
_generate_one 扩展（每份报告独立走链，两份并行）
┌──────────────────────────────────────────────────────────┐
│ 1. collector.collect(company, report_type) → facts_md     │
│    ├─ get_sub_domains 缓存（finance/business，可选）        │
│    ├─ batch_search 按章节分批并行（≤5 查询/批）             │
│    ├─ 挑 top 3-5 唯一 URL → crawl4ai /crawl 抓全文         │
│    └─ 组装 facts.md（字符串）并落盘 output/                 │
│ 2. prompt = _load_prompt(prompt_file, company, facts)     │
│ 3. run_claude（可自行搜索补充缺口）→ convert → docx          │
└──────────────────────────────────────────────────────────┘
```

## collector.py 模块设计

新增 `collector.py`（不动 `runner.py`/`converter.py`）。

### 接口

```python
def collect(company: str, report_type: str) -> str | None
# report_type ∈ {'company_overview', 'industry_report'}
# 返回 facts markdown 字符串；任何失败返回 None（调用方跳过注入）
```

### anysearch 集成

- 直接 POST JSON-RPC 到 `ANYSEARCH_ENDPOINT`（默认 `https://api.anysearch.com/mcp`），不依赖 CLI 文本解析
- 负载：`{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":<tool>,"arguments":{...}}}`
- 工具：`search` / `batch_search`（≤5 查询/批）/ `extract` / `get_sub_domains`
- 垂直解析：初始化时对用到的域调一次 `get_sub_domains`，缓存 sub_domain + 必填参数；查询若无法满足必填参数（如无 ticker）→ 通用搜索

### crawl4ai 集成

- `POST {CRAWL4AI_URL}/crawl`，header `Authorization: Bearer {CRAWL4AI_API_TOKEN}`，body `{"urls":[...], "priority":5}`
- 取返回的 markdown/clean 内容；无 token 或调用失败 → 跳过（anysearch 仍可用）

### facts 组装

按报告章节组织；每个查询结果保留 title/url/snippet；末尾"关键页面全文"放 crawl4ai 抓取内容。落盘 `output/{company}_调研数据.md`（`output/*` 已被 .gitignore 忽略）。

## collection_spec 完整清单

```python
COLLECTION_SPEC = {
    "company_overview": [
        ("基本信息", [("{company} 公司 成立时间 注册资本 法人代表", None)]),
        ("股权结构", [("{company} 股权结构 主要股东 持股比例", "finance")]),
        ("管理团队", [("{company} 管理层 高管 简介 背景", None)]),
        ("主营业务", [("{company} 主营业务 产品线 业务板块", "business")]),
        ("经营表现", [("{company} 营业收入 净利润 2024 2025", "finance"),
                       ("{company} 行业排名 市场份额", None)]),
        ("融资历史", [("{company} 融资 投资方 IPO 上市", "finance")]),
        ("最新动态", [("{company} 最新新闻 2025 2026", None)]),
        ("风险与挑战", [("{company} 风险 挑战 争议 处罚", None)]),
    ],
    "industry_report": [
        ("行业定义", [("{company} 所属行业 产业链 上下游 细分", "business")]),
        ("市场规模", [("{company} 所属行业 市场规模 2024 2025 增速", "finance")]),
        ("政策环境", [("{company} 所属行业 政策 监管 2024 2025", None)]),
        ("竞争格局", [("{company} 竞争对手 市场份额 排名", "business")]),
        ("技术趋势", [("{company} 所属行业 技术趋势 数字化 AI", None)]),
        ("商业模式", [("{company} 所属行业 商业模式 盈利模式", "business")]),
        ("对标分析", [("{company} 对标 同行 指标比较", "finance")]),
        ("风险与挑战", [("{company} 所属行业 风险 挑战", None)]),
        ("发展趋势", [("{company} 所属行业 发展趋势 展望 2026", None)]),
    ],
}
```

`{company}` 运行时替换；垂直域为 best-effort（见决策 4）。

## facts.md 格式

```markdown
# {company} 调研数据（采集时间：YYYY-MM-DD）

## 公司概况
### 基本信息
- [来源标题](url) — 片段摘要
### 股权结构
- ...

## 关键页面全文
### https://www.mi.com/about
{crawl4ai markdown}
```

## Prompt 注入

`_load_prompt(prompt_file, company, facts=None)`：facts 非空时在模板与反 Write 指令之间插入：

```
以下是已采集的 {company} 调研数据（含来源）。请优先基于这些数据撰写报告，逐项引用并保留来源链接；
数据不足的章节可自行联网搜索补充。请勿编造采集数据中未包含的具体数字。

=== 调研数据开始 ===
{facts}
=== 调研数据结束 ===
```

## 配置

项目根 `.env`（gitignored）：

```
ANYSEARCH_ENDPOINT=https://api.anysearch.com/mcp
CRAWL4AI_URL=http://localhost:11237
CRAWL4AI_API_TOKEN=<从 docker inspect tender-crawl4ai 读出一次写入>
```

- `CRAWL4AI_API_TOKEN` 缺失 → 跳过 crawl4ai
- anysearch 无 key 用匿名（限流较低，可接受）

## 错误处理 / 降级

- `collect()` 全程 try/except，任一步失败返回 `None` → prompt 不带 facts（行为与现状一致）
- batch_search 单批失败不影响其他批
- crawl4ai 失败不影响 anysearch 结果

## 与现有代码关系

- 新增：`collector.py`、`collection_spec`（并入 collector.py）、`.env`（gitignored）、`.env.example`
- 修改：`generator.py` 的 `_generate_one`（采集 → 注入）与 `_load_prompt`（新增 facts 参数）
- 不动：`runner.py`、`converter.py`、`prompts/*`
- `--no-collect` CLI 标志：跳过采集（回到纯 claude 行为）

## 验证

1. 采集器实跑：`collect('小米', 'company_overview')` → facts.md 非空、含来源、含 crawl4ai 全文；再跑 industry
2. 降级：临时改坏 CRAWL4AI_URL → facts 仍生成（anysearch 部分），docx 正常
3. 端到端：`generator.py "某公司"` → 两份 docx 正常，正文明显引用了采集数据与来源

## 不在范围

- 两源交叉核验 / 去重（v2）
- crawl4ai 结构化抽取 schema（v2）
- 垂直搜索的完整 sub_domain 适配（对美股标的的增强，v2）
- 修改 prompts/* 模板结构
