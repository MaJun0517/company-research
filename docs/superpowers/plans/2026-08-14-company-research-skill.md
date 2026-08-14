# company-research Skill Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Create a personal global Claude Code skill `company-research` that manually triggers the existing repo CLI to generate company research reports.

**Architecture:** A single `SKILL.md` file at `~/.claude/skills/company-research/`. Manual-trigger only (`/company-research`). Its instructions tell Claude to run the repo CLI (`.venv\Scripts\python.exe generator.py "<公司名>"`) and report the output.

**Tech Stack:** Claude Code skill (Markdown + YAML frontmatter). No Python code changes.

## Global Constraints

- File is created **outside the repo** at `C:\Users\Ma191\.claude\skills\company-research\SKILL.md` — no git commit for it.
- Content must match the design spec exactly: `docs/superpowers/specs/2026-08-14-company-research-skill-design.md`.
- **Manual trigger only**: description must not contain broad trigger keywords; it must state "仅通过 /company-research 显式调用，不自动触发".
- The skill must not modify repo code or templates.

---

### Task 1: Create the SKILL.md file

**Files:**
- Create: `C:\Users\Ma191\.claude\skills\company-research\SKILL.md` (outside the repo)

**Interfaces:**
- Consumes: repo path `C:\Users\Ma191\Desktop\company-research`, CLI `generator.py` (exact content from spec).
- Produces: a valid Claude Code skill invocable via `/company-research`.

- [ ] **Step 1: Write the file with the exact spec content**

```markdown
---
name: company-research
description: 企业调研报告生成器（公司概况 + 行业分析 Word 文档）。仅通过 /company-research 显式调用，不自动触发。用户输入公司名称后，调用本机仓库的 CLI 生成两份 Word 报告并汇报路径。
---

# company-research（企业调研报告生成）

手动触发：`/company-research`。仅当用户显式调用本 skill 时才执行。

## 输入
- 公司名称（必填）。若用户未提供，先询问。

## 执行步骤
1. 在仓库目录执行：
   ```
   cd C:\Users\Ma191\Desktop\company-research
   .venv\Scripts\python.exe generator.py "<公司名>"
   ```
2. 若无 `.venv` 目录，先创建并安装依赖：
   ```
   cd C:\Users\Ma191\Desktop\company-research
   python -m venv .venv
   .venv\Scripts\python.exe -m pip install -r requirements.txt
   ```
3. 命令会运行约 3-8 分钟（并行两次 `claude -p` 调研）。**等待其完成，不要中断。**
4. 命令结束（退出码 0）后，从 stdout 中读取"√ 已保存"行，向用户汇报两份 `.docx` 的完整路径：
   - `<output>/<公司名>_公司概况.docx`
   - `<output>/<公司名>_行业调研.docx`

## 完成后
询问用户是否要打开 output 文件夹；若同意，执行：
```
explorer.exe "C:\Users\Ma191\Desktop\company-research\output"
```

## 错误处理
- 退出码非 0 或 stderr 提示两份报告均失败 → 向用户汇报 stderr 中的失败原因。
- 只有一份成功 → 说明成功/失败各是哪个，并汇报失败原因。
- 公司名含非法字符被拒绝 → 把报错信息转达给用户。

## 约束
- 不修改仓库中的任何代码或 prompt 模板。
- 不自动触发：除非用户显式输入 `/company-research`，否则不要运行本 skill。
```

- [ ] **Step 2: Verify the file and frontmatter**

Run:

```bash
test -f "C:/Users/Ma191/.claude/skills/company-research/SKILL.md" && echo "file exists"
python - <<'EOF'
import re
path = r"C:\Users\Ma191\.claude\skills\company-research\SKILL.md"
text = open(path, encoding='utf-8').read()
assert text.startswith('---'), 'frontmatter must start with ---'
assert re.search(r'^name:\s*company-research\s*$', text, re.M), 'name missing'
assert re.search(r'^description:', text, re.M), 'description missing'
assert '不自动触发' in text, 'manual-trigger clause missing'
print('skill frontmatter OK')
EOF
```

Expected: prints `file exists` and `skill frontmatter OK`.

- [ ] **Step 3: Validate against skill conventions**

Follow `superpowers:writing-skills` to confirm the SKILL.md structure and frontmatter meet Claude Code skill requirements.

- [ ] **Step 4: No commit** (file is outside the repo)

Report the created path to the user and confirm the trigger (`/company-research`) works in a fresh session.
