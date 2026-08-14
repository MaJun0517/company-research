# company-research Skill 设计文档

- 日期：2026-08-14
- 状态：设计已获用户批准，待实现

## 背景

用户已将 company-research 重构为纯本机 CLI。希望把它封装成 Claude Code skill，通过 `/company-research` **手动触发**，在任意会话中生成企业调研报告。

## 决策记录

1. **形态**：封装现有 CLI（复用 `generator.py` / `runner.py` / `converter.py`），不重写采集/制作逻辑。
2. **位置**：个人全局 `~/.claude/skills/company-research/`。
3. **触发**：手动 `/company-research`；**不自动触发**（description 刻意不含"调研/报告"等广谱关键词，防止误触发 3-8 分钟 + 嵌套 claude 的昂贵任务）。
4. **生成后**：询问用户是否用 `explorer` 打开 output 文件夹，同意才打开。
5. **结构**：单文件 `SKILL.md`，无参考文件。

## Skill 结构

```
~/.claude/skills/company-research/SKILL.md
```

### SKILL.md 内容（完整）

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

## 边界

- 首次运行需授权 Bash（运行 python / explorer）。
- 仓库路径写死（`C:\Users\Ma191\Desktop\company-research`），日后移动仓库需改一行。
- skill 不改仓库任何代码/模板。

## 验证

1. `~/.claude/skills/company-research/SKILL.md` 存在且 frontmatter 合法（`name` / `description`）。
2. description 明确声明"仅通过 /company-research 显式调用，不自动触发"。自动触发是软性机制（由 Claude 依据 description 判断），若在真实会话中发现误触发，将措辞改为更中性的表述。
3. 端到端：用户手动 `/company-research` 后在真实会话中验收（skill 无法在此自动端到端测试）。

## 不在范围

- 多公司批量、新功能、重写采集/制作逻辑。
- 修改仓库代码。
