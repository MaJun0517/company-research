# WebSearch 缺口补充（采集层）设计文档

- 日期：2026-08-14
- 状态：设计已获用户批准，待实现

## 背景

采集层目前只用 anysearch（搜索）+ crawl4ai `/md`（深抓）。为提高数据密度，对结果单薄的章节补一轮 **WebSearch**。技术现实：WebSearch 是 Claude 代理工具，Python 无法直接调用，因此补充 = 采集器额外派 `claude -p` 子进程去搜（复用 `runner.run_claude`）。

## 决策记录

1. **缺口判定**：facts.md 中某章节来源链接数 **< 3 条** = 缺口。
2. **补充上限**：每份报告最多补 **2 个章节**（控成本：每次 claude 调用 20-60s）。
3. **补充查询**：复用该章节在 `COLLECTION_SPEC` 中已有的查询模板（`{company}` 替换），不新增查询编写。
4. **补充提示词**：只让 claude 用 WebSearch 搜索并返回前 5 条结果的标题/URL/摘要，**不写报告正文、不用其他工具**（最小化调用）。
5. **补充超时**：每次 90s。
6. **合并方式**：解析/原样追加为该章节下的子块 `补充搜索（WebSearch）`，不覆盖 anysearch 结果。
7. **异步分层**：anysearch+crawl4ai+缺口检测保持同步（collect 线程内）；**WebSearch 补充在 generator 的 async 上下文跑**（`run_claude` 是 async，不嵌套事件循环）。
8. **降级**：补充调用失败 → 忽略该章节补充，facts 保持现状。
9. **成本边界**：一份报告 = 1 次 anysearch 采集 + 至多 2 次 WebSearch 补充 + 1 次组稿 = 至多 4 次 claude 相关调用。数据充足的公司（如小米）几乎不触发补充。

## 接口设计

### collector.py 新增/修改

```python
GAP_THRESHOLD = 3    # 章节来源链接 < 3 视为缺口
MAX_SUPPLEMENTS = 2  # 每份报告最多补充章节数

def detect_gaps(facts: str, report_type: str) -> list[tuple[str, str]]:
    """解析 facts，返回缺口章节 [(章节名, 该章节首个查询模板)]"""
    # 按 '### ' 拆分，每节统计 '](http' 链接数；< GAP_THRESHOLD 则为缺口
    # 查询模板从 COLLECTION_SPEC[report_type] 取该章节第一个

def supplement_section(facts: str, section: str, block: str) -> str:
    """把补充块插入指定章节末尾（不覆盖原内容），返回新 facts"""
```

`collect()` 保持不变（`collector.py` 现有逻辑不动）。

### generator.py 修改

`_generate_one` 在采集后、存盘前插入补充阶段：

```python
facts = await asyncio.to_thread(collect, company, report_type)
if facts:
    for section, q_template in detect_gaps(facts, report_type)[:MAX_SUPPLEMENTS]:
        try:
            query = q_template.replace('{company}', company)
            prompt = (f'仅使用 WebSearch 工具搜索以下内容，返回前 5 条最相关结果的'
                      f'【标题】【URL】【一句话摘要】，不要撰写报告正文，不要使用任何其他工具：{query}')
            text = await run_claude(prompt, timeout=90)
            if text.strip():
                facts = supplement_section(facts, section, f'#### 补充搜索（WebSearch）：{query}\n{text}')
        except Exception:
            pass  # 忽略补充失败，不中断
    # 存 facts.md → 组稿
```

## 验证

1. **缺口触发**：用一家数据薄弱/冷门公司实跑，确认薄弱章节出现 `补充搜索（WebSearch）` 子块。
2. **充足不触发**：用小米实跑，确认各章节链接充足时 `detect_gaps` 返回空（不产生 claude 调用）。
3. **降级**：模拟 `run_claude` 抛异常，确认补充被忽略、流程继续。

## 不在范围

- 并行补充（保持串行，简单可控）
- 更复杂的缺口判定（如深抓覆盖度、内容质量评分）——v2
- 修改 anysearch / crawl4ai 现有采集逻辑
- 缓存查询结果
