"""配置加载：环境变量 > 项目 .env > anysearch skill .env > 默认值。

新增 firecrawl 配置与采集阈值；key 只从 .env / 环境变量读取，不硬编码。
"""
from __future__ import annotations

import os
from dataclasses import dataclass

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# 环境变量 / .env key -> Config 字段
_KEY_MAP = {
    'ANYSEARCH_ENDPOINT': 'anysearch_endpoint',
    'ANYSEARCH_API_KEY': 'anysearch_api_key',
    'CRAWL4AI_URL': 'crawl4ai_url',
    'CRAWL4AI_API_TOKEN': 'crawl4ai_api_token',
    'FIRECRAWL_BASE_URL': 'firecrawl_base_url',
    'FIRECRAWL_API_KEY': 'firecrawl_api_key',
    'MAX_CRAWL_URLS': 'max_crawl_urls',
    'CACHE_TTL_HOURS': 'cache_ttl_hours',
    'ENABLE_EXTRACTION': 'enable_extraction',
    'EXTRACTION_PROVIDER': 'extraction_provider',
    'MAX_FIRECRAWL_CALLS': 'max_firecrawl_calls',
}
_INT_KEYS = {'max_crawl_urls', 'cache_ttl_hours', 'max_firecrawl_calls'}
_BOOL_KEYS = {'enable_extraction'}


@dataclass
class Config:
    anysearch_endpoint: str = 'https://api.anysearch.com/mcp'
    anysearch_api_key: str = ''
    crawl4ai_url: str = 'http://localhost:11237'
    crawl4ai_api_token: str = ''
    firecrawl_base_url: str = 'https://api.firecrawl.dev/v2'
    firecrawl_api_key: str = ''
    max_crawl_urls: int = 8
    cache_ttl_hours: int = 24
    enable_extraction: bool = True
    extraction_provider: str = 'firecrawl'  # auto|firecrawl|crawl4ai|off
    max_firecrawl_calls: int = 12
    cache_dir: str = ''

    def __post_init__(self) -> None:
        if not self.cache_dir:
            self.cache_dir = os.path.join(PROJECT_ROOT, '.cache')


def _parse_env_file(path: str) -> dict:
    out = {}
    if not os.path.exists(path):
        return out
    with open(path, encoding='utf-8-sig') as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith('#') or '=' not in line:
                continue
            k, _, v = line.partition('=')
            v = v.strip().strip('"').strip("'")
            if v:  # 只接受非空值，避免空占位覆盖已配置项
                out[k.strip()] = v
    return out


def load_config() -> Config:
    cfg = Config()
    merged: dict = {}

    # 优先级从低到高：anysearch skill .env → 项目 .env → 环境变量
    skill_env = os.path.join(os.path.expanduser('~'), '.claude', 'skills', 'anysearch', '.env')
    for path in (skill_env, os.path.join(PROJECT_ROOT, '.env')):
        merged.update(_parse_env_file(path))
    for key in _KEY_MAP:
        if os.environ.get(key):
            merged[key] = os.environ[key]

    for env_key, attr in _KEY_MAP.items():
        if env_key not in merged:
            continue
        value = merged[env_key]
        if attr in _INT_KEYS:
            try:
                setattr(cfg, attr, int(value))
            except (TypeError, ValueError):
                pass
        elif attr in _BOOL_KEYS:
            setattr(cfg, attr, str(value).strip().lower() in ('1', 'true', 'yes', 'on'))
        else:
            setattr(cfg, attr, value)
    return cfg
