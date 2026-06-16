# Company Research — 设计规格书

> 📅 设计日期：2026-06-16  
> 🎯 项目目标：将"输入公司名→自动生成公司概况+行业调研报告"流程标准化为可分发工具  
> 🔗 依赖：Claude Code CLI + DeepSeek/Anthropic API Key

---

## 一、产品概述

### 1.1 一句话定义

基于 Claude Code 的企业信息自动调研工具，用户输入公司名，一键生成结构化的公司概况报告和行业调研报告（Markdown + Word 双格式）。

### 1.2 核心价值

| 传统方式 | 本工具 |
|----------|--------|
| 手动搜索多个网站 | 自动并发搜索 + 抓取 |
| 人工整理信息 | AI 结构化分析汇总 |
| 手写排版报告 | 自动生成 Markdown + Word |
| 不可复用 | 输入任意公司名即可复用 |

### 1.3 用户画像

- 投资人/分析师：快速了解目标公司
- 咨询顾问：竞品调研、行业分析素材
- 求职者/学生：面试前公司背景调研
- 企业内部：供应商/合作伙伴背调

---

## 二、架构设计

### 2.1 架构总览

```
┌──────────────────────────────────────────────────┐
│                  用户浏览器                         │
│            http://localhost:8080                   │
│        输入公司名 → 进度监控 → 下载报告               │
└────────────────────────┬─────────────────────────┘
                         │ HTTP + SSE (进度推送)
┌────────────────────────▼─────────────────────────┐
│                 Python FastAPI 后端                 │
│                                                    │
│  ┌──────────────┐  ┌───────────────────────────┐  │
│  │ Preflight 检查 │  │  Report Generator          │  │
│  │ (启动时执行)   │  │                            │  │
│  │               │  │  claude -p "company" ─┐    │  │
│  │ Claude CLI？  │  │  claude -p "industry" ─┤   │  │
│  │ API Key？     │  │       (并行子进程)      │    │  │
│  │ Python ver？  │  │                         │    │  │
│  │ Dependencies？│  │  .md → python-docx       │    │  │
│  │ Port？        │  │  → .docx                 │    │  │
│  │ Network？     │  │                            │  │  │
│  └──────────────┘  └───────────────────────────┘  │
└────────────────────────────────────────────────────┘
```

### 2.2 组件清单

| 组件 | 文件 | 职责 |
|------|------|------|
| **Web UI** | `static/index.html` | 单页界面：输入、进度条、下载 |
| **HTTP Server** | `server.py` | FastAPI 入口，路由分发 |
| **Preflight 检查** | `server.py` -> `preflight.py` | 启动前环境逐项检测与一键修复 |
| **Claude Runner** | `runner.py` | 封装 `claude -p` 子进程调用 |
| **Report Generator** | `generator.py` | 调度两个 runner 并行执行 |
| **Prompt Templates** | `prompts/` | 公司概况 / 行业报告 prompt |
| **Doc Converter** | `converter.py` | Markdown → Word 文档转换 |
| **SSE Progress** | `server.py` 内嵌 | 实时推送生成进度到前端 |

### 2.3 数据流

```
POST /api/generate  {"company": "蔚来汽车"}
        │
        ▼
  generator.py
        │
        ├─(并行)────────────────┐
        ▼                       ▼
  runner.py               runner.py
  claude -p @prompt/      claude -p @prompt/
  company_overview.md     industry_report.md
  "搜索蔚来汽车..."        "中国新能源汽车行业..."
        │                       │
        ▼                       ▼
  公司概况.md               行业报告.md
        │                       │
        ├─(合并)────────────────┘
        ▼
  converter.py (python-docx)
        │
        ▼
  公司概况.docx / 行业报告.docx
        │
        ▼
  GET /api/download/{filename}
```

### 2.4 并发策略

两个报告完全独立，通过 `asyncio` 并发执行，理论上总耗时为 `max(公司报告耗时, 行业报告耗时)` 而非两者之和。

---

## 三、Preflight 环境检测

### 3.1 检测项定义

| # | 检测项 | 检测方法 | 严重级别 | 失败行为 |
|---|--------|----------|:---:|------|
| 1 | Claude Code CLI | `which claude` 或 `claude --version` | 🔴 BLOCK | 显示安装指引 + 一键执行 |
| 2 | `claude -p` 可用 | `claude -p "echo hello"` 试运行 | 🔴 BLOCK | 指向 API Key 配置 |
| 3 | Python 版本 | `python --version` >= 3.10 | 🟡 WARN | 警告但允许继续 |
| 4 | pip 依赖 | `pip show fastapi docx uvicorn` | 🔴 BLOCK | 一键 `pip install` |
| 5 | 端口可用 | `socket.bind(8080)` 试占 | 🟡 WARN | 自动选下一个可用端口 |
| 6 | 网络连通 | `requests.head("https://www.google.com")` | 🟡 WARN | 提示检查代理/VPN |
| 7 | 中文路径 | 写入中文文件名测试 | 🟡 WARN | 回退英文路径 |
| 8 | 磁盘空间 | `shutil.disk_usage` > 100MB | 🟢 INFO | 仅提醒 |

### 3.2 严重级别行为

| 级别 | 行为 |
|:---:|------|
| 🔴 BLOCK | 必须修复才能继续，提供一键修复按钮 |
| 🟡 WARN | 显示警告，用户可选择跳过继续 |
| 🟢 INFO | 仅展示状态，无阻塞 |

### 3.3 修复策略

| 检测项 | 自动修复方案 |
|--------|-------------|
| Claude 未安装 | 显示 `npm install -g @anthropic-ai/claude-code` 命令 |
| API Key 缺失 | 弹出输入框 → 写入 `~/.claude/.env` 或对应配置 |
| 依赖缺失 | `pip install -r requirements.txt` (fastapi, uvicorn, python-docx) |
| 端口占用 | 自动递增端口号（8080 → 8081 → 8082...） |

### 3.4 CLI 接口

```bash
python server.py              # 默认：运行检测 + 启动服务
python server.py --skip-check  # 跳过检测
python server.py --check-only  # 只检测不启动
```

---

## 四、Claude Runner 模块

### 4.1 调用方式

```python
# runner.py
import asyncio

async def run_claude(prompt_file: str, company: str) -> str:
    """调用 claude -p 执行研究任务，返回 markdown 文本"""
    with open(prompt_file, 'r', encoding='utf-8') as f:
        prompt = f.read().replace('{{COMPANY}}', company)
    
    proc = await asyncio.create_subprocess_exec(
        'claude', '-p', prompt,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE
    )
    stdout, stderr = await proc.communicate()
    
    if proc.returncode != 0:
        raise ClaudeRunnerError(stderr.decode())
    
    return stdout.decode()
```

### 4.2 超时与重试

| 配置项 | 默认值 | 说明 |
|--------|--------|------|
| 超时时间 | 600s (10分钟) | 单次 Claude 调用最长等待 |
| 最大重试 | 1 次 | 超时或失败后重试一次 |
| 重试间隔 | 5s | 重试前等待 |

### 4.3 Prompt 模板变量

两个 prompt 模板均支持 `{{COMPANY}}` 占位符，运行时替换为用户输入的公司名。

---

## 五、Prompt 模板设计

### 5.1 公司概况 Prompt 结构

```
你是企业调研分析师。请搜索并撰写"{{COMPANY}}"的公司概况报告。

## 报告结构（严格遵循）
1. 公司基本信息（注册信息、成立日期、法人、规模、地址）
2. 股东背景与股权结构（控股方、演变历史）
3. 核心管理团队
4. 主营业务与产品体系
5. 经营表现与市场地位（营收、客户、荣誉）
6. 融资历史与上市状态
7. 最新动态（近一年内）
8. 风险与挑战

## 要求
- 每个部分必须有数据支撑，使用表格呈现关键信息
- 来源必须引用原始链接
- 输出纯 Markdown 格式
- 信息不足时标注"未公开"而非编造
```

### 5.2 行业报告 Prompt 结构

```
你是行业研究分析师。请基于"{{COMPANY}}"所属行业，撰写行业调研报告。

## 报告结构（严格遵循）
1. 行业定义与范围
2. 市场规模与增长（近3年数据）
3. 政策环境（最新政策文件）
4. 竞争格局（TOP5 对标对比表格）
5. 技术趋势
6. 商业模式分析
7. {{COMPANY}} 对标分析（差异化优势与短板）
8. 风险与挑战
9. 发展趋势与展望

## 要求
- 使用对比表格呈现竞争格局
- 来自权威来源的数据优先
- 输出纯 Markdown 格式
```

---

## 六、Web UI 设计

### 6.1 界面状态机

```
┌────────┐   检测通过    ┌──────────┐   点击生成    ┌──────────┐
│ 检测页  │─────────────→│  主界面   │─────────────→│  运行中   │
│ Preflight│              │ 输入框   │               │ 进度条   │
│ 逐项动画  │              │ 生成按钮  │               │ SSE推送  │
└────────┘              └──────────┘              └────┬─────┘
                                                       │
                                                  ┌────▼─────┐
                                                  │  完成页   │
                                                  │ 下载按钮  │
                                                  │ 预览区    │
                                                  └──────────┘
```

### 6.2 界面布局

```
┌─────────────────────────────────────────────┐
│  🏢 Company Research                         │
│  一键生成企业调研报告                          │
├─────────────────────────────────────────────┤
│                                              │
│  ┌────────────────────────────┐  ┌─────────┐│
│  │ 输入公司名称...              │  │ 🔍 生成  ││
│  └────────────────────────────┘  └─────────┘│
│                                              │
│  ┌──────────────────────────────────────────┐│
│  │  📊 生成进度                              ││
│  │                                          ││
│  │  ████████████████░░░░░░  75%            ││
│  │  ✅ 公司信息搜索完成                      ││
│  │  ✅ 公司概况报告生成                      ││
│  │  ⏳ 行业调研进行中...                     ││
│  └──────────────────────────────────────────┘│
│                                              │
│  ┌─────────────┐  ┌─────────────┐           │
│  │ 📄 公司概况   │  │ 📄 行业报告   │           │
│  │   .docx ↓    │  │   .docx ↓    │           │
│  └─────────────┘  └─────────────┘           │
│                                              │
├─────────────────────────────────────────────┤
│  Powered by Claude Code | GitHub            │
└─────────────────────────────────────────────┘
```

### 6.3 进度推送 (SSE)

后端通过 Server-Sent Events 实时推送阶段状态：

```json
{"step": "searching", "message": "正在搜索公司信息...", "progress": 20}
{"step": "generating_company", "message": "正在生成公司概况...", "progress": 50}
{"step": "generating_industry", "message": "正在生成行业报告...", "progress": 80}
{"step": "converting", "message": "正在生成Word文档...", "progress": 95}
{"step": "done", "progress": 100, "files": ["公司概况.docx", "行业报告.docx"]}
```

---

## 七、文档生成模块

### 7.1 Markdown → Word 转换规则

| Markdown 元素 | Word 映射 |
|---------------|-----------|
| `# 标题` | Heading 1 (微软雅黑 22pt) |
| `## 标题` | Heading 2 (微软雅黑 16pt) |
| `### 标题` | Heading 3 (微软雅黑 14pt) |
| `| 表格 |` | Word Table (Light Grid Accent 1 样式) |
| `> 引用` | 缩进 + 斜体 + 灰色 |
| `- 列表` | Bullet List |
| `**加粗**` | Bold |
| `---` | 水平分隔线 |
| 普通段落 | Normal (微软雅黑 10.5pt) |
| `` `代码` `` | Consolas 9pt |

### 7.2 页面设置

- A4 纸张
- 上下左右页边距：2.5cm
- 默认字体：微软雅黑（中文） / Segoe UI（英文）

---

## 八、项目文件结构

```
company-research/
├── README.md                   # 项目说明 + 用户指南
├── LICENSE                     # MIT License
├── requirements.txt            # Python 依赖
├── server.py                   # FastAPI 主入口（含 preflight）
├── preflight.py                # 环境检测模块
├── runner.py                   # Claude CLI 调用封装
├── generator.py                # 报告生成调度器
├── converter.py                # Markdown → Word 转换
├── prompts/
│   ├── company_overview.md     # 公司概况 prompt
│   └── industry_report.md      # 行业报告 prompt
├── static/
│   ├── index.html              # Web UI
│   ├── style.css               # 样式
│   └── app.js                  # 前端逻辑 (SSE + 下载)
├── output/                     # 生成报告输出目录 (gitignore)
│   └── .gitkeep
└── tests/
    ├── test_preflight.py
    ├── test_runner.py
    └── test_converter.py
```

---

## 九、错误处理

### 9.1 错误分类与处理

| 错误类型 | 场景 | 前端展示 | 后端处理 |
|----------|------|----------|----------|
| Claude 调用超时 | 搜索/生成超过 10 分钟 | "生成超时，请重试" | 重试 1 次后报错 |
| Claude 返回空 | 搜索无结果 | "未找到该公司信息" | 提示用户检查公司名 |
| Word 转换失败 | python-docx 异常 | "文档生成失败" | 至少返回 Markdown 文件 |
| 端口占用 | 启动时 | 自动切换 + 提示新地址 | 递增端口号 |
| 网络不通 | Claude 调用失败 | "网络异常，请检查连接" | 显示检查建议 |
| 进程崩溃 | Claude CLI 崩溃 | "服务异常，请重启" | 返回 500 + 详情 |

### 9.2 优雅降级原则

1. **Word 失败 → 保留 Markdown**：即使 docx 生成失败，md 文件必须可用
2. **行业报告失败 → 公司概况独立可用**：两份报告解耦，一份失败不影响另一份
3. **无网络 → 给出清晰指引**：不静默失败

---

## 十、安全考量

| 风险 | 措施 |
|------|------|
| 命令注入 | 公司名做输入校验，禁止 shell 特殊字符 |
| 文件路径穿越 | 所有路径使用 `os.path.join` + 白名单 |
| 资源耗尽 | 限制并发请求数（最多 2 个同时） |
| 输出文件泄露 | 每次生成使用随机 session ID 隔离 |

---

## 十一、分发与部署

### 11.1 GitHub 仓库结构

```
https://github.com/<user>/company-research
```

README 需包含：
- 前置条件说明（Claude Code + API Key）
- 3 步启动指南
- 环境检测说明
- FAQ（常见错误处理）
- Demo 截图

### 11.2 PyPI 可选发布

```bash
pip install company-research
company-research          # 启动 web 服务
company-research --cli    # CLI 模式：直接输出报告
```

---

## 十二、测试策略

| 层级 | 测试内容 | 工具 |
|------|----------|------|
| 单元测试 | converter.py、preflight.py | pytest |
| 集成测试 | runner.py 真实调用 claude CLI | pytest + mock |
| E2E | 完整流程：输入公司名 → 下载报告 | 手动 / Playwright |

---

## 十三、后续迭代方向

- [ ] CLI 模式支持（非 Web，终端直接出报告）
- [ ] 报告模板自定义（用户上传自己的 prompt）
- [ ] 批量研究（导入公司名列表，批量生成）
- [ ] 历史记录（之前生成过的公司可回溯查看）
- [ ] 报告格式扩展（PPT 生成）
- [ ] DeepSeek API 直接调用模式（不依赖 Claude Code 用户安装）

---

> 🔗 相关文档：  
> - 本项目设计讨论：本次会话完整记录  
> - Claude Code 文档: https://docs.anthropic.com/claude-code
