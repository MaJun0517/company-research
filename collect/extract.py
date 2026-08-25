"""结构化抽取层：firecrawl /v2/extract 主力（云端 LLM + JSON schema）。

- FirecrawlExtractor：对章节来源 URL 用 schema 抽取结构化事实，enableWebSearch 补漏。受预算约束，失败跳过不阻塞。
- Crawl4aiLlmExtractor：本地 crawl4ai /llm 抽取——仅当容器配置了 LLM provider key 时可用（现状未配置，默认不用）。

结果统一为 dict，写进 facts.json 与 facts.md 的「结构化数据」块。
"""
from __future__ import annotations

import re

from .anysearch import rpc, rpc_text
from .http import firecrawl, post_json

# 抽取来源偏好：财务/机构域优先，视频/社交排除
_GOOD_DOM = ('ir.', 'finance.', 'futu', 'eastmoney', 'cninfo', 'xueqiu', 'sina',
             '10jqka', 'mi.com', 'company', 'stock', 'corp', 'annual')
_BAD_DOM = ('youtube', 'bilibili', 'zhihu', 'weibo', 'douyin', 'video', 'v.qq', 'tiktok')


def prefer_urls(urls: list[str], n: int = 3) -> list[str]:
    """按来源质量排序取前 n 个（稳定排序，同分保原序）。"""
    def score(u: str) -> int:
        low = u.lower()
        s = 0
        if any(d in low for d in _GOOD_DOM):
            s += 2
        if any(d in low for d in _BAD_DOM):
            s -= 2
        if re.search(r'/(report|annual|financial|业绩|年报|財報|公告|ir)/', low):
            s += 1
        return s
    return sorted(urls, key=lambda u: -score(u))[:n]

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
        for url in urls[:2]:
            body = {
                'url': url,
                'formats': [{'type': 'markdown'},
                            {'type': 'json', 'schema': schema, 'prompt': prompt}],
                'onlyMainContent': True,
            }
            try:
                d = firecrawl(self.cfg, self.budget, '/scrape', body, timeout=150, retries=1)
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


class Crawl4aiLlmExtractor:
    """本地 /llm 抽取。仅当容器配置 LLM provider key 时可用；否则异常被上层捕获降级。"""

    def __init__(self, cfg) -> None:
        self.cfg = cfg

    def extract(self, url: str, query: str, schema: dict) -> dict | None:
        hdr = {'Content-Type': 'application/json'}
        if self.cfg.crawl4ai_api_token:
            hdr['Authorization'] = f'Bearer {self.cfg.crawl4ai_api_token}'
        try:
            d = post_json(self.cfg.crawl4ai_url + '/llm/job',
                          {'url': url, 'q': query, 'schema': schema},
                          headers=hdr, timeout=60, retries=1)
            job_id = d.get('job_id')
            if not job_id:
                return None
            return self._poll(job_id, hdr)
        except Exception:
            return None

    def _poll(self, job_id: str, hdr: dict) -> dict | None:
        import time
        for _ in range(10):
            time.sleep(3)
            try:
                d = post_json(self.cfg.crawl4ai_url + f'/llm/job/{job_id}', {},
                              headers=hdr, timeout=30, retries=0)
            except Exception:
                continue
            status = d.get('status') or d.get('state')
            if status in ('completed', 'success', 'done'):
                return (d.get('result') or {}).get('extracted_content') or d.get('result') or d.get('data') or {}
            if status in ('failed', 'error'):
                return None
        return None


def extract_section(provider: str, cfg, budget, urls: list[str], section: str,
                    company: str, schema: dict) -> dict | None:
    """按 provider 路由：auto 优先本地 crawl4ai（若可用），否则 firecrawl。"""
    if provider in ('firecrawl', 'auto'):
        if provider == 'auto':
            # 本地 /llm 只在能跑时试一次，失败回退 firecrawl
            local = Crawl4aiLlmExtractor(cfg).extract(urls[0], PROMPTS.get(section, ''), schema)
            if local:
                return local
        return FirecrawlExtractor(cfg, budget).extract(urls, section, company, schema)
    if provider == 'crawl4ai':
        return Crawl4aiLlmExtractor(cfg).extract(urls[0], PROMPTS.get(section, ''), schema)
    return None
