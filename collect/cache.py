"""磁盘缓存：搜索按 (report_type, section, query, date)，抓取按 (url, date)。TTL 24h。

key = sha1(version + parts + 当天日期)，避免跨天复用旧数据。
CACHE_VERSION 在缓存结构/抓取截断策略变更时递增，使旧缓存自动失效。
"""
from __future__ import annotations

import hashlib
import json
import os
import threading
import time
from datetime import date

CACHE_VERSION = 'v4'  # 缓存结构/内容策略版本；变更会失效全部旧缓存（v4: HTML 导航清洗）


class Cache:
    def __init__(self, cache_dir: str, ttl_hours: int = 24, enabled: bool = True) -> None:
        self.dir = cache_dir
        self.ttl = ttl_hours * 3600
        self.enabled = enabled
        self.hits = 0
        self.misses = 0
        self._lock = threading.Lock()
        if enabled:
            try:
                os.makedirs(cache_dir, exist_ok=True)
            except OSError:
                self.enabled = False

    def _key_path(self, kind: str, *parts: str) -> str:
        s = '|'.join((CACHE_VERSION,) + parts) + '|' + date.today().isoformat()
        h = hashlib.sha1(s.encode('utf-8')).hexdigest()[:20]
        return os.path.join(self.dir, f'{kind}_{h}.json')

    def _read(self, path: str) -> dict | None:
        if not self.enabled or not os.path.exists(path):
            return None
        try:
            if time.time() - os.path.getmtime(path) > self.ttl:
                return None
            with open(path, encoding='utf-8') as f:
                return json.load(f)
        except Exception:
            return None

    def _write(self, path: str, obj: dict) -> None:
        if not self.enabled:
            return
        try:
            with self._lock:
                with open(path, 'w', encoding='utf-8') as f:
                    json.dump(obj, f, ensure_ascii=False)
        except Exception:
            pass

    # ---- 搜索 ----
    def get_search(self, report_type: str, section: str, query: str):
        d = self._read(self._key_path('search', report_type, section, query))
        if d is not None:
            self.hits += 1
            return d.get('results')
        self.misses += 1
        return None

    def set_search(self, report_type: str, section: str, query: str, results: list) -> None:
        self._write(self._key_path('search', report_type, section, query),
                    {'results': [r._asdict() for r in results]})

    # ---- 抓取 ----
    def get_fetch(self, url: str):
        d = self._read(self._key_path('fetch', url))
        if d is not None:
            self.hits += 1
            return d.get('markdown')
        self.misses += 1
        return None

    def set_fetch(self, url: str, markdown: str) -> None:
        self._write(self._key_path('fetch', url), {'markdown': markdown})

    # ---- 结构化抽取（按 报告类型+章节+公司+来源URL+日期） ----
    def get_extract(self, report_type: str, section: str, company: str, urls: list[str]):
        d = self._read(self._key_path('extract', report_type, section, company,
                                      hashlib.sha1('|'.join(urls).encode()).hexdigest()[:10]))
        if d is not None:
            self.hits += 1
            return d.get('data')
        self.misses += 1
        return None

    def set_extract(self, report_type: str, section: str, company: str, urls: list[str], data: dict) -> None:
        self._write(self._key_path('extract', report_type, section, company,
                                   hashlib.sha1('|'.join(urls).encode()).hexdigest()[:10]),
                    {'data': data})
