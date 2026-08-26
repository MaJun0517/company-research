"""结构化抽取层：firecrawl /v2/scrape 的 json format 主力（云端 LLM + JSON schema）。

- FirecrawlExtractor：对章节来源 URL 用 schema 抽取结构化事实。走 reserved 预留配额，失败跳过不阻塞。
- Crawl4aiLlmExtractor：本地 crawl4ai /llm 抽取——仅当 cfg.crawl4ai_llm=true（容器配了 LLM provider key）时启用。

结果统一为 dict，写进 facts.json 与 facts.md 的「结构化数据」块。
"""
from __future__ import annotations

import json
import re

from .anysearch import rpc, rpc_text
from .fetch import _is_pdf_url
from .http import firecrawl, get_json, post_json

# 抽取来源偏好：财务/机构域优先，视频/社交排除
_GOOD_DOM = ('ir.', 'finance.', 'futu', 'eastmoney', 'cninfo', 'xueqiu', 'sina',
             '10jqka', 'mi.com', 'company', 'stock', 'corp', 'annual')
_BAD_DOM = ('youtube', 'bilibili', 'zhihu', 'weibo', 'douyin', 'video', 'v.qq', 'tiktok')


def score_url(url: str) -> int:
    """来源质量打分：PDF 年报/财务机构域加分、视频社交减分、财务路径加分。"""
    low = url.lower()
    s = 0
    if any(d in low for d in _GOOD_DOM):
        s += 2
    if any(d in low for d in _BAD_DOM):
        s -= 2
    if re.search(r'/(report|annual|financial|业绩|年报|財報|公告|ir)/', low):
        s += 1
    if _is_pdf_url(url):
        s += 3
    return s


def _has_brand(text: str, brand: str) -> bool:
    """来源标题/摘要是否命中目标品牌词（大小写不敏感）。"""
    return bool(brand) and len(brand) >= 2 and brand.lower() in text.lower()


def _looks_like_report(url: str, title: str) -> bool:
    """是否疑似某家公司的年报/公告（PDF 或标题含年报/公告字样）。"""
    if _is_pdf_url(url):
        return True
    return bool(re.search(r'年报|年度报告|招股说明书|招股书|公告', (title or '')[:60]))


def score_source(result, brand: str) -> int:
    """综合 质量 + 相关性 打分（深抓选页/抽取选源共用）。

    品牌词命中 +3；无品牌信号但疑似别家上市公司年报/公告 → -5 强降权，
    避免无关年报挤占深抓名额或抽取配额。
    """
    s = score_url(result.url)
    text = (result.title or '') + ' ' + (result.snippet or '')
    if _has_brand(text, brand):
        s += 3
    elif _looks_like_report(result.url, result.title):
        s -= 6  # 恒低于普通来源（财务域年报基础分最多 +5），垫底
    return s


def relevant_sources(sources, brand: str, n: int = 3):
    """按 质量+相关性 排序取前 n 个来源；无品牌信号的年报/公告类最多 1 个。

    对无公开财务的（私人）公司，避免把抽取配额空耗在别家上市公司年报上；
    同时保留最多 1 个疑似竞争对手年报的窗口，供对标类抽取使用。
    抽取目标优先 HTML：PDF 年报对 firecrawl/crawl4ai 的 json/llm 抽取可靠性差（实测失败）。
    """
    if not sources:
        return []

    def extract_score(r):
        s = score_source(r, brand)
        if _is_pdf_url(r.url):
            s -= 6
        return s

    ranked = sorted(sources, key=lambda r: -extract_score(r))
    no_brand_reports = []
    rest = []
    for r in ranked:
        text = (r.title or '') + ' ' + (r.snippet or '')
        if not _has_brand(text, brand) and _looks_like_report(r.url, r.title):
            no_brand_reports.append(r)
        else:
            rest.append(r)
    return (rest + no_brand_reports[:1])[:n]

# 高价值章节 -> JSON schema（firecrawl extract 用，也是 crawl4ai /llm 的 schema）
EXTRACT_SCHEMAS = {
    "经营表现": {
        "type": "object",
        "properties": {
            "period": {"type": "string", "description": "报告期，如 2024年报 / 2025H1"},
            "revenue": {"type": "string", "description": "营业收入，含币种与单位"},
            "net_profit": {"type": "string", "description": "净利润（归母）"},
            "revenue_growth": {"type": "string", "description": "营收同比增速"},
            "profit_growth": {"type": "string", "description": "净利润同比增速"},
            "market_rank": {"type": "string", "description": "行业排名或市场份额"},
            "sources": {"type": "array", "items": {"type": "string"}, "description": "数据来源 URL"},
        },
        "required": ["period"],
    },
    "股权结构": {
        "type": "object",
        "properties": {
            "controlling_shareholder": {"type": "string", "description": "控股股东/实际控制人"},
            "shareholders": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "name": {"type": "string"},
                        "stake": {"type": "string", "description": "持股比例"},
                    },
                    "required": ["name"],
                },
                "description": "主要股东及持股比例",
            },
        },
    },
    "竞争格局": {
        "type": "object",
        "properties": {
            "competitors": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "name": {"type": "string"},
                        "market_share": {"type": "string"},
                        "key_strength": {"type": "string", "description": "核心优势"},
                    },
                    "required": ["name"],
                },
            },
        },
    },
    "融资历史": {
        "type": "object",
        "properties": {
            "rounds": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "round": {"type": "string", "description": "轮次，如 A轮 / IPO"},
                        "amount": {"type": "string"},
                        "investors": {"type": "string"},
                        "date": {"type": "string"},
                    },
                    "required": ["round"],
                },
            },
        },
    },
    # 行业报告「对标分析」章节是公司概况核心落点：公司指标 + 竞对指标
    "对标分析": {
        "type": "object",
        "properties": {
            "period": {"type": "string", "description": "报告期，如 2024年报 / 2025H1"},
            "company": {
                "type": "object",
                "description": "目标公司核心经营指标",
                "properties": {
                    "revenue": {"type": "string"},
                    "net_profit": {"type": "string"},
                    "revenue_growth": {"type": "string"},
                    "market_cap": {"type": "string"},
                    "market_share": {"type": "string"},
                },
            },
            "competitors": {
                "type": "array",
                "description": "同梯队竞争对手核心指标",
                "items": {
                    "type": "object",
                    "properties": {
                        "name": {"type": "string"},
                        "revenue": {"type": "string"},
                        "net_profit": {"type": "string"},
                        "market_cap": {"type": "string"},
                        "growth": {"type": "string"},
                    },
                    "required": ["name"],
                },
            },
        },
    },
}

PROMPTS = {
    "经营表现": "从提供的页面中抽取该公司近两年的营业收入、净利润、同比增速、行业排名/市场份额等经营数据。数据不足的字段留空，不要编造。",
    "股权结构": "从提供的页面中抽取该公司控股股东/实际控制人，以及主要股东及持股比例。",
    "竞争格局": "从提供的页面中抽取该公司所在行业的主要竞争对手及其市场份额、核心优势。",
    "融资历史": "从提供的页面中抽取该公司的融资轮次、金额、投资方、时间。",
    "对标分析": "从提供的页面中抽取目标公司（目标公司名见 prompt）与同梯队竞争对手的核心经营指标：营收、净利、增速、市值、市场份额。数据不足的字段留空，不要编造。",
}


class FirecrawlExtractor:
    """用 /v2/scrape 的 json format 做结构化抽取（/v2/extract 已废弃）。

    逐 URL 尝试，取第一个有实质内容的抽取结果（全占位/全空视为失败换下一个）。
    """

    def __init__(self, cfg, budget) -> None:
        self.cfg = cfg
        self.budget = budget

    def extract(self, urls: list[str], section: str, company: str, schema: dict) -> dict | None:
        if not urls:
            return None
        prompt = f"{PROMPTS.get(section, '')} 目标公司：{company}。数据不足的字段留空，不要编造。"
        for url in urls:
            body = {
                'url': url,
                'formats': [{'type': 'markdown'},
                            {'type': 'json', 'schema': schema, 'prompt': prompt}],
                'onlyMainContent': True,
            }
            try:
                # reserved=True：抽取是最高价值阶段，占用为它预留的配额
                d = firecrawl(self.cfg, self.budget, '/scrape', body, timeout=150, retries=1,
                              reserved=True)
                data = d.get('data') or {}
                extracted = data.get('json') or {}
            except Exception:
                continue
            if isinstance(extracted, dict) and _is_substantial(extracted):
                extracted['_source_url'] = url
                return extracted
        return None


def _is_substantial(obj: dict) -> bool:
    """过滤全占位/全空的结果（firecrawl 对缺数据字段填 '未提供' 等）。"""
    vals = [v for v in obj.values() if not isinstance(v, (dict, list))]
    if not vals:
        return False
    placeholders = {'', '未提供', '暂无', 'n/a', 'na', 'null', 'none', '-'}
    return any(str(v).strip().lower() not in placeholders for v in vals)


def _unwrap_llm_result(d: dict) -> dict | None:
    """解包 /llm 完成结果：result 可能是 抽取列表 / {extracted_content} / 直接对象。"""
    result = d.get('result') or d.get('data')
    if isinstance(result, list):            # 服务器返回抽取数组：[{...}, ...]
        for item in result:
            if isinstance(item, dict) and item:
                return item
        return None
    if isinstance(result, dict):
        inner = result.get('extracted_content')
        return inner if isinstance(inner, dict) else result
    return result if isinstance(result, dict) else None


class Crawl4aiLlmExtractor:
    """本地 /llm 抽取。仅当容器配置 LLM provider key 时可用；否则异常被上层捕获降级。"""

    def __init__(self, cfg) -> None:
        self.cfg = cfg

    def extract(self, url: str, query: str, schema: dict) -> dict | None:
        hdr = {'Content-Type': 'application/json'}
        if self.cfg.crawl4ai_api_token:
            hdr['Authorization'] = f'Bearer {self.cfg.crawl4ai_api_token}'
        try:
            # 服务器 LlmJobPayload.schema 要求 JSON 字符串（dict 会 422）
            d = post_json(self.cfg.crawl4ai_url + '/llm/job',
                          {'url': url, 'q': query, 'schema': json.dumps(schema, ensure_ascii=False)},
                          headers=hdr, timeout=60, retries=1)
            task_id = d.get('task_id') or d.get('job_id')
            if not task_id:
                return None
            return self._poll(task_id, hdr)
        except Exception:
            return None

    def _poll(self, task_id: str, hdr: dict) -> dict | None:
        import time
        # 状态端点是 GET /llm/job/{task_id}；轮询上限 30s（DeepSeek 首次调用较慢）
        for _ in range(10):
            time.sleep(3)
            try:
                d = get_json(self.cfg.crawl4ai_url + f'/llm/job/{task_id}',
                             headers=hdr, timeout=30, retries=0)
            except Exception:
                continue
            status = d.get('status') or d.get('state')
            if status in ('completed', 'success', 'done'):
                return _unwrap_llm_result(d)
            if status in ('failed', 'error'):
                return None
        return None


def extract_section(provider: str, cfg, budget, urls: list[str], section: str,
                    company: str, schema: dict) -> dict | None:
    """按 provider 路由：auto 仅在显式开启本地 LLM 时先试 crawl4ai，否则直接 firecrawl。

    /llm 需要 crawl4ai 容器配置 LLM provider key（CRAWL4AI_LLM=true）；未开启时跳过，
    避免每章节空轮询白等。
    """
    if provider in ('firecrawl', 'auto'):
        if provider == 'auto' and cfg.crawl4ai_llm:
            local = Crawl4aiLlmExtractor(cfg).extract(
                urls[0], f"{PROMPTS.get(section, '')} 目标公司：{company}。数据不足的字段留空，不要编造。", schema)
            if local:
                return local
        return FirecrawlExtractor(cfg, budget).extract(urls, section, company, schema)
    if provider == 'crawl4ai':
        return Crawl4aiLlmExtractor(cfg).extract(
            urls[0], f"{PROMPTS.get(section, '')} 目标公司：{company}。数据不足的字段留空，不要编造。", schema)
    return None
