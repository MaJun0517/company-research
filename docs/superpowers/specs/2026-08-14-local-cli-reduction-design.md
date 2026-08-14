# 大幅删减为纯本地 CLI —— 设计文档

- 日期：2026-08-14
- 状态：设计已获用户批准，待实现

## 背景

本项目（company-research）是用户个人的企业调研报告生成器，仅本机使用。现有代码包含大量面向"其他用户"的设计——Web UI、Quick Setup 向导、环境检测、并发限制、下载/保存流程、多提供商预设、SSE 进度流等——对个人使用而言都是负担。目标：大幅删减代码，优化本机使用体验。

## 决策记录（来自需求澄清）

1. 交互形态：**纯命令行 CLI**（删除 Web 层）
2. 行业报告：3 段拆分 → **单次 Claude 调用**（复用已有 `prompts/industry_report.md` 单段模板）
3. 失败处理：保留**优雅降级**（一份失败，另一份仍生成保存）
4. 测试：**全部删除**
5. 结构方案：**方案 A** —— `runner.py` / `converter.py` / `generator.py` 三文件，`generator.py` 兼作 CLI 入口
6. 保留的核心机制：并行生成（`asyncio.gather`）、重试（1 次、间隔 5s）、文件快照兜底

## 目标文件结构

- **保留**：`runner.py`、`converter.py`、`prompts/company_overview.md`、`prompts/industry_report.md`、`docs/`、`output/`
- **重写**：`generator.py`（编排 + CLI 入口，约 150 行）
- **修改**：`requirements.txt`、`CLAUDE.md`、`README.md`、`使用说明书.md`、`AGENTS.md`、`.gitignore`
- **删除**：`server.py`、`preflight.py`、`static/`、`tests/`、`pytest.ini`、`prompts/industry_report_part{1,2,3}.md`
- **无新增文件**

## 删除清单

| 删除项 | 说明 |
|---|---|
| `server.py` | FastAPI Web 层：路由、SSE、并发控制、session 生命周期、端口选择、下载/保存/open-folder |
| `preflight.py` | 8 项环境检测 |
| `static/` | `index.html` / `app.js` / `style.css` |
| `tests/` | `test_converter.py` / `test_preflight.py` / `test_runner.py` |
| `pytest.ini` | 无测试后不再需要 |
| `prompts/industry_report_part{1,2,3}.md` | 3 段行业模板废弃 |
| `requirements.txt` 中 `fastapi`、`uvicorn` | 只保留 `python-docx` |
| `_load_prompt_plain()`（在 generator.py 内） | 加载器统一为 `_load_prompt()` |

## 新 generator.py 设计

### CLI 用法

```bash
python generator.py "小米"                # 生成两份报告到 output/
python generator.py                       # 无参数则交互提示输入公司名
python generator.py "小米" --out D:\报告   # 自定义输出目录（默认 output/）
```

### 组件

| 组件 | 说明 |
|---|---|
| `main(company, out_dir)` | CLI 入口。确保输出目录存在；`asyncio.gather` 并行跑两份报告（`return_exceptions=True`）；打印结果路径；两份全失败则打印错误并以退出码 1 结束 |
| `_generate_one()` | 泛化单报告生成器：加载模板 → 文件快照 → `run_claude` → 优先采用新写入的 .md 文件（读完即删）→ `convert` → 存输出目录。公司概况与行业报告共用，仅模板与匹配关键词不同 |
| `_load_prompt()` | 唯一加载器：替换 `{{COMPANY}}` + 追加"不要用 Write 工具，内容直接输出在回复里"指令 |
| `_snapshot_md_files()` / `_find_new_md_files()` | 文件快照兜底，扫描项目根 + `output/` 两处（Claude 可能写到 output/） |
| `_match_report_file()` | 按关键词（`公司概况` / `行业调研`）匹配新文件，无命中取最大文件兜底 |
| `_run_with_retry()` | 失败重试 1 次，间隔 5s |
| `_sanitize_filename()` | 非法字符清理 + 60 字截断，保证中文文件名安全 |

### 进度打印

以简单 `print` 替代整套 SSE/回调机制（并行打印会交错，无需加锁）：

```
正在生成：公司概况报告...
正在生成：行业调研报告...
✔ 已保存  output/小米_公司概况.docx
✔ 已保存  output/小米_行业调研.docx
```

### 错误处理

- 一份报告失败 → 另一份仍保存，并在终端打印失败原因
- 两份都失败 → 打印错误信息，进程退出码 1
- 单次 `claude -p` 调用超时仍由 `runner.py` 的 600s 兜底

## 运行前提（无代码）

CLI 直接调用 `claude -p`，凭据来自本机已存在的 `~/.claude/settings.json`（`ANTHROPIC_AUTH_TOKEN` / `BASE_URL` / `MODEL` / `permissions.allow`，由之前的 Quick Setup 写入）。不写任何配置/设置代码。

## 配置、依赖、文档调整

| 文件 | 处理 |
|---|---|
| `requirements.txt` | 只留 `python-docx>=1.1.0` |
| `CLAUDE.md` | 重写：新架构（3 文件 + 2 模板）、CLI 用法、保留的 gotchas |
| `README.md` / `使用说明书.md` | 用法章节改为 CLI，删除 Web / Quick Setup / 下载按钮等内容 |
| `AGENTS.md` | 命令段更新为 CLI 用法（风格/提交规范保留） |
| `.gitignore` | 核对 `output/`、`.venv/`、`__pycache__/` 忽略规则；补 `.pytest_cache` |

## 保留的关键机制（不变）

- 并行生成（`asyncio.gather`）
- 优雅降级（一份失败另一份仍保存）
- 重试（1 次、间隔 5s）
- 文件快照兜底（双目录扫描）
- `runner.py` 不传 `--dangerously-skip-permissions`（配置在 settings.json 全局生效）

## 不在范围内

- `docs/` 历史设计文档（保留不动）
- `converter.py` / `runner.py` 内部实现改动
- 任何新功能
