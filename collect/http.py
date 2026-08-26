"""共享 HTTP：JSON 请求 + 指数退避重试 + firecrawl 额度护栏。"""
from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.request

from .log import get_logger

logger = get_logger('http')

# firecrawl 账户欠费/额度耗尽（HTTP 402）后毒化本次运行：后续调用全部短路，不再空耗配额
_fc_poisoned = False
_fc_poison_lock = threading.Lock()


def _mark_fc_poisoned() -> None:
    global _fc_poisoned
    with _fc_poison_lock:
        _fc_poisoned = True


class Budget:
    """firecrawl 云额度计数器（线程安全）。单次采集总调用数护栏。

    reserve 为高价值阶段（结构化抽取）预留的配额：普通调用最多用到 limit - reserve，
    预留调用（reserved=True）可一直用到 limit。预算/预留耗尽只告警一次。
    """

    def __init__(self, limit: int = 12, reserve: int = 0) -> None:
        self.limit = limit
        self.reserve = reserve
        self.used = 0
        self._lock = threading.Lock()
        self._warned = False

    def allow(self, reserved: bool = False) -> bool:
        with self._lock:
            cap = self.limit if reserved else self.limit - self.reserve
            if self.used >= cap:
                if not self._warned:
                    self._warned = True
                    if cap < self.limit:
                        logger.warning('firecrawl 非预留配额已用完（%d/%d）——'
                                       '剩余 %d 留给结构化抽取',
                                       self.used, cap, self.limit - self.used)
                    else:
                        logger.warning('firecrawl 预算已耗尽（%d/%d）', self.used, self.limit)
                return False
            self.used += 1
            return True

    @property
    def used_now(self) -> int:
        return self.used


def post_json(url: str, body: dict, headers: dict | None = None,
              timeout: int = 40, retries: int = 2) -> dict:
    """POST JSON，429/5xx/超时按 2^n 指数退避重试；仍失败抛异常。"""
    last: BaseException | None = None
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(
                url, data=json.dumps(body).encode('utf-8'),
                headers=headers or {'Content-Type': 'application/json'})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode('utf-8'))
        except urllib.error.HTTPError as e:
            last = e
            if e.code in (429,) or e.code >= 500:
                if attempt < retries:
                    time.sleep(2 ** attempt)
                    continue
            raise
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            last = e
            if attempt < retries:
                time.sleep(2 ** attempt)
                continue
            raise
    raise last


def get_json(url: str, headers: dict | None = None,
             timeout: int = 40, retries: int = 2) -> dict:
    """GET JSON，429/5xx/超时按 2^n 指数退避重试；仍失败抛异常。"""
    last: BaseException | None = None
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(url, headers=headers or {'Content-Type': 'application/json'})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode('utf-8'))
        except urllib.error.HTTPError as e:
            last = e
            if e.code in (429,) or e.code >= 500:
                if attempt < retries:
                    time.sleep(2 ** attempt)
                    continue
            raise
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            last = e
            if attempt < retries:
                time.sleep(2 ** attempt)
                continue
            raise
    raise last


def firecrawl(cfg, budget: Budget | None, path: str, body: dict,
              timeout: int = 90, retries: int = 2, reserved: bool = False) -> dict:
    """调 firecrawl REST；无 key、已欠费或超出预算直接抛错（由调用方降级）。

    reserved=True 使用为高价值阶段（结构化抽取）预留的配额。
    HTTP 402（余额/额度不足）会毒化本次运行，后续调用全部短路。
    """
    global _fc_poisoned
    if not getattr(cfg, 'enable_firecrawl', True):
        raise RuntimeError('firecrawl: disabled by config (ENABLE_FIRECRAWL=false)')
    if _fc_poisoned:
        raise RuntimeError('firecrawl: account out of credit (402 previously)')
    if not cfg.firecrawl_api_key:
        raise RuntimeError('firecrawl: no api key')
    if budget is not None and not budget.allow(reserved=reserved):
        raise RuntimeError('firecrawl: budget exhausted')
    try:
        return post_json(cfg.firecrawl_base_url + path, body,
                         headers={'Content-Type': 'application/json',
                                  'Authorization': f'Bearer {cfg.firecrawl_api_key}'},
                         timeout=timeout, retries=retries)
    except urllib.error.HTTPError as e:
        if e.code == 402:
            _mark_fc_poisoned()
            logger.warning('firecrawl 余额/额度不足（HTTP 402）——'
                           '本次运行剩余 firecrawl 调用全部降级，请充值或更换 key')
        raise
