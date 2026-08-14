"""企业调研报告生成 CLI：输入公司名，并行生成公司概况 + 行业调研两份 Word 报告"""
from __future__ import annotations

import argparse
import asyncio
import glob
import os
import sys

from runner import run_claude
from converter import convert
from collector import collect, detect_gaps, supplement_section, MAX_SUPPLEMENTS

PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))
PROMPTS_DIR = os.path.join(PROJECT_ROOT, 'prompts')
OUTPUT_DIR = os.path.join(PROJECT_ROOT, 'output')


def _sanitize_filename(name: str) -> str:
    """清理公司名中的非法文件名字符，生成安全的文件名（最长 60 字）"""
    for ch in '<>:"/\\|?*':
        name = name.replace(ch, '')
    name = name.strip().strip('.')
    return name[:60]


def _load_prompt(filename: str, company: str, facts: str | None = None) -> str:
    """加载 prompt 模板、替换 {{COMPANY}}、注入采集 facts、追加反 Write 工具指令"""
    with open(os.path.join(PROMPTS_DIR, filename), 'r', encoding='utf-8') as f:
        template = f.read()
    prompt = template.replace('{{COMPANY}}', company)
    if facts:
        prompt += (f'\n\n以下是已采集的 {company} 调研数据（含来源）。请优先基于这些数据撰写报告，'
                   f'逐项引用并保留来源链接；数据不足的章节可自行联网搜索补充。'
                   f'请勿编造采集数据中未包含的具体数字。\n\n'
                   f'=== 调研数据开始 ===\n{facts}\n=== 调研数据结束 ===')
    prompt += ('\n\n**重要指令：你必须将完整报告内容直接输出在回复文本中，'
               '不要使用任何工具将报告写入文件。所有报告内容必须直接出现在你的最终回复里，不要只输出摘要。**')
    return prompt


def _snapshot_md_files(out_dir: str) -> set:
    """记录项目根目录和输出目录下已有的 .md 文件（排除 README.md）"""
    existing = set()
    for search_dir in (PROJECT_ROOT, out_dir):
        for f in glob.glob(os.path.join(search_dir, '*.md')):
            abspath = os.path.abspath(f)
            if not abspath.endswith('README.md'):
                existing.add(abspath)
    return existing


def _find_new_md_files(before: set, out_dir: str) -> set:
    """返回快照之后新增的 .md 文件（Claude 通过 Write 工具输出）"""
    return _snapshot_md_files(out_dir) - before


def _match_report_file(md_files: set, keywords: list) -> str | None:
    """按关键词匹配新 .md 文件；无命中则返回最大的新文件（兜底）"""
    for filepath in md_files:
        try:
            with open(filepath, 'r', encoding='utf-8') as f:
                content = f.read(3000)
            if any(kw in content for kw in keywords):
                return filepath
        except Exception:
            continue
    if md_files:
        try:
            return max(md_files, key=lambda fp: os.path.getsize(fp))
        except Exception:
            return None
    return None


async def _run_with_retry(prompt: str, timeout: int = 600) -> str:
    """运行 Claude 任务，失败后重试一次"""
    last_error = None
    for attempt in range(2):
        try:
            return await run_claude(prompt, timeout=timeout)
        except Exception as e:
            last_error = e
            if attempt == 0:
                await asyncio.sleep(5)
    raise last_error


async def _generate_one(company: str, prompt_file: str, keywords: list,
                        filename: str, label: str, out_dir: str,
                        report_type: str, no_collect: bool = False) -> str:
    """生成单份报告并保存 docx，返回文件路径"""
    print(f'正在生成：{label}...')
    facts = None
    if not no_collect:
        try:
            facts = await asyncio.to_thread(collect, company, report_type)
            if facts:
                facts = await _supplement_gaps(company, report_type, facts)
                facts_path = os.path.join(out_dir, filename + '_调研数据.md')
                with open(facts_path, 'w', encoding='utf-8') as f:
                    f.write(facts)
        except Exception as e:
            print(f'（采集跳过，使用 claude 自带搜索: {e}）', file=sys.stderr)

    prompt = _load_prompt(prompt_file, company, facts)
    before = _snapshot_md_files(out_dir)
    md_content = await _run_with_retry(prompt)

    # Claude 可能用 Write 工具写出比 stdout 更完整的 .md 文件，优先采用
    new_files = _find_new_md_files(before, out_dir)
    matched = _match_report_file(new_files, keywords)
    if matched:
        with open(matched, 'r', encoding='utf-8') as f:
            md_content = f.read()
        os.remove(matched)

    md_path = os.path.join(out_dir, filename + '.md')
    docx_path = os.path.join(out_dir, filename + '.docx')
    with open(md_path, 'w', encoding='utf-8') as f:
        f.write(md_content)
    convert(md_path, docx_path)
    os.remove(md_path)
    return docx_path


async def _supplement_gaps(company: str, report_type: str, facts: str) -> str:
    """对结果单薄的章节补一轮 WebSearch，返回补充后的 facts；失败不中断"""
    for section, q_template in detect_gaps(facts, report_type)[:MAX_SUPPLEMENTS]:
        try:
            query = q_template.replace('{company}', company)
            prompt = (f'仅使用 WebSearch 工具搜索以下内容，返回前 5 条最相关结果的'
                      f'【标题】【URL】【一句话摘要】，不要撰写报告正文，不要使用任何其他工具：{query}')
            text = await run_claude(prompt, timeout=90)
            if text.strip():
                facts = supplement_section(facts, section,
                                           f'#### 补充搜索（WebSearch）：{query}\n{text}')
        except Exception:
            pass  # 补充失败不中断
    return facts


async def _run(company: str, out_dir: str, no_collect: bool = False) -> int:
    """并行生成两份报告，支持优雅降级，返回进程退出码"""
    os.makedirs(out_dir, exist_ok=True)
    safe = _sanitize_filename(company)
    base_overview = f'{safe}_公司概况'
    base_industry = f'{safe}_行业调研'

    overview, industry = await asyncio.gather(
        _generate_one(company, 'company_overview.md', ['公司概况', '公司概况报告'],
                      base_overview, '公司概况报告', out_dir, 'company_overview', no_collect),
        _generate_one(company, 'industry_report.md', ['行业调研', '行业调研报告'],
                      base_industry, '行业调研报告', out_dir, 'industry_report', no_collect),
        return_exceptions=True,
    )

    errors = []
    if isinstance(overview, Exception):
        errors.append(f'公司概况生成失败: {overview}')
    if isinstance(industry, Exception):
        errors.append(f'行业报告生成失败: {industry}')

    for result in (overview, industry):
        if isinstance(result, str):
            print(f'√ 已保存  {result}')

    if errors:
        for e in errors:
            print(e, file=sys.stderr)
        if not (isinstance(overview, str) or isinstance(industry, str)):
            print('两份报告均生成失败。', file=sys.stderr)
            return 1
    return 0


def main():
    # 控制台编码兜底：遇到无法编码的字符时用 ? 代替，避免整个命令崩溃
    try:
        sys.stdout.reconfigure(errors='replace')
        sys.stderr.reconfigure(errors='replace')
    except Exception:
        pass

    parser = argparse.ArgumentParser(description='生成企业调研报告（公司概况 + 行业调研）')
    parser.add_argument('company', nargs='?', help='公司名称；不传则交互提示')
    parser.add_argument('--out', default=OUTPUT_DIR, help='输出目录（默认 output/）')
    parser.add_argument('--no-collect', action='store_true', help='跳过数据采集（用 claude 自带搜索）')
    args = parser.parse_args()

    company = args.company
    if not company:
        company = input('请输入公司名称: ').strip()
    if not company:
        parser.error('公司名称不能为空')

    out_dir = os.path.abspath(args.out)
    sys.exit(asyncio.run(_run(company, out_dir, args.no_collect)))


if __name__ == '__main__':
    main()
