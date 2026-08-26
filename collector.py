"""企业调研数据采集器（重构版）。

anysearch batch_search 并行搜索 → crawl4ai /crawl 批量深抓（firecrawl/anysearch 兜底）→
firecrawl /v2/scrape json 结构化抽取 → facts.md + facts.json 双产物。

用法：python collector.py "公司名" [company_overview|industry_report] [--no-cache] [--no-extract] [--max-urls N]

公共 API（与旧版兼容）：
    collect(company, report_type, ...) -> facts markdown | None
    write_facts(company, report_type, out_dir=None, ...) -> .md 路径 | None
    detect_gaps(facts, report_type) / supplement_section(facts, section, block)
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import date

from collect.cache import Cache
from collect.config import load_config
from collect.log import configure_logging
from collect.pipeline import collect_facts
from collect.spec import COLLECTION_SPEC

PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))


def collect(company: str, report_type: str, use_cache: bool = True,
            enable_extraction: bool | None = None, max_urls: int | None = None,
            industry: str = '') -> str | None:
    """采集指定报告类型数据，返回 facts markdown；失败返回 None。"""
    if report_type not in COLLECTION_SPEC:
        return None
    cfg = load_config()
    cache = Cache(cfg.cache_dir, cfg.cache_ttl_hours, enabled=use_cache)
    result = collect_facts(cfg, company, report_type, cache,
                           enable_extraction=enable_extraction, max_urls=max_urls,
                           industry=industry)
    return result['md'] if result else None


def write_facts(company: str, report_type: str, out_dir: str | None = None,
                use_cache: bool = True, enable_extraction: bool | None = None,
                max_urls: int | None = None, industry: str = '') -> str | None:
    """采集并落盘 facts.md + facts.json（中间产物，默认写入 .work/），返回 .md 路径；无结果返回 None。"""
    if report_type not in COLLECTION_SPEC:
        return None
    cfg = load_config()
    cache = Cache(cfg.cache_dir, cfg.cache_ttl_hours, enabled=use_cache)
    result = collect_facts(cfg, company, report_type, cache,
                           enable_extraction=enable_extraction, max_urls=max_urls,
                           industry=industry)
    if not result:
        return None
    out_dir = out_dir or os.path.join(PROJECT_ROOT, '.work')  # 中间产物不进 output/
    os.makedirs(out_dir, exist_ok=True)
    label = '公司概况' if report_type == 'company_overview' else '行业调研'
    base = os.path.join(out_dir, f'{_safe_name(company)}_{label}_调研数据')
    with open(base + '.md', 'w', encoding='utf-8') as f:
        f.write(result['md'])
    with open(base + '.json', 'w', encoding='utf-8') as f:
        json.dump(result['json'], f, ensure_ascii=False, indent=2)
    return base + '.md'


# ---------------- 缺口检测 / 补充（基于 facts.md 字符串，契约不变） ----------------

GAP_THRESHOLD = 3    # 章节来源链接 < 3 视为缺口
MAX_SUPPLEMENTS = 2  # 每份报告最多补充章节数


def detect_gaps(facts: str, report_type: str) -> list[tuple[str, str]]:
    """解析 facts，返回缺口章节 [(章节名, 该章节首个查询模板)]"""
    if not facts:
        return []
    valid = {sname for sname, _ in COLLECTION_SPEC.get(report_type, [])}
    gaps = []
    for block in re.split(r'\n(?=###\s)', facts):
        m = re.match(r'###\s+(\S.*?)\n', block)
        if not m:
            continue
        section = m.group(1).strip()
        if section not in valid:  # 跳过深抓/全文等非采集章节
            continue
        if len(re.findall(r'\]\(https?://', block)) < GAP_THRESHOLD:
            for sname, queries in COLLECTION_SPEC.get(report_type, []):
                if sname == section and queries:
                    gaps.append((section, queries[0].template))
                    break
    return gaps


def supplement_section(facts: str, section: str, block: str) -> str:
    """把补充块插入指定章节末尾（不覆盖原内容），返回新 facts"""
    marker = f'### {section}\n'
    idx = facts.find(marker)
    if idx == -1:
        return facts + '\n' + block
    end = facts.find('\n### ', idx + len(marker))
    if end == -1:
        end = len(facts)
    return facts[:end] + '\n' + block + facts[end:]


def clean_work(company: str, report_type: str) -> int:
    """生成 docx 后清理该公司的中间产物（facts + 报告 md），返回删除文件数。

    .work/ 只存中间产物；交付物（docx）在 output/，不受影响。
    """
    label = '公司概况' if report_type == 'company_overview' else '行业调研'
    base = os.path.join(PROJECT_ROOT, '.work', f'{_safe_name(company)}_{label}')
    candidates = [base + '_调研数据.md', base + '_调研数据.json', base + '.md']
    removed = 0
    for path in candidates:
        try:
            if os.path.exists(path):
                os.remove(path)
                removed += 1
        except OSError:
            pass
    return removed


def _safe_name(name: str) -> str:
    """清理文件名中的非法字符（Windows），截断 60 字"""
    for ch in '<>:"/\\|?*':
        name = name.replace(ch, '')
    return name.strip().strip('.')[:60]


def _parse_args(argv: list[str]) -> argparse.Namespace:
    p = argparse.ArgumentParser(description='企业调研数据采集器')
    p.add_argument('company', help='公司名称')
    p.add_argument('report_type', nargs='?', default='company_overview',
                   choices=list(COLLECTION_SPEC.keys()),
                   help='company_overview | industry_report')
    p.add_argument('--no-cache', action='store_true', help='绕过磁盘缓存')
    p.add_argument('--no-extract', action='store_true', help='关闭结构化抽取')
    p.add_argument('--max-urls', type=int, default=None, help='深抓 URL 上限')
    p.add_argument('--industry', default='', help='行业词（如"人工智能决策"），补齐行业面查询；空则跳过')
    return p.parse_args(argv)


def main() -> int:
    configure_logging()
    args = _parse_args(sys.argv[1:])
    path = write_facts(args.company, args.report_type,
                       use_cache=not args.no_cache,
                       enable_extraction=False if args.no_extract else None,
                       max_urls=args.max_urls,
                       industry=args.industry)
    if path:
        print(f'facts 已写入: {path}（附 .json 结构化数据）')
        return 0
    print(f'采集失败（{args.company} / {args.report_type}）：无有效结果', file=sys.stderr)
    return 1


if __name__ == '__main__':
    sys.exit(main())
