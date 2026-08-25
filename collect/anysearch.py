"""anysearch JSON-RPC 调用封装：tools/call + 文本提取 + 指数退避重试。"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.request


class AnysearchError(RuntimeError):
    pass


def rpc(cfg, tool: str, arguments: dict, timeout: int = 40, retries: int = 3) -> dict:
    """调用 anysearch JSON-RPC，返回 result（含 error 时抛 AnysearchError）。"""
    payload = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
               "params": {"name": tool, "arguments": arguments}}
    headers = {'Content-Type': 'application/json'}
    if cfg.anysearch_api_key:
        headers['Authorization'] = f'Bearer {cfg.anysearch_api_key}'

    last: BaseException | None = None
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(cfg.anysearch_endpoint,
                                         data=json.dumps(payload).encode('utf-8'),
                                         headers=headers)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = json.loads(resp.read().decode('utf-8'))
            if 'error' in data:
                raise AnysearchError(str(data['error']))
            return data['result']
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
        except AnysearchError:
            raise
    raise last


def rpc_text(result: dict) -> str:
    """提取 tools/call 响应 result.content[].text。"""
    parts = []
    for item in result.get('content', []):
        if isinstance(item, dict) and item.get('text'):
            parts.append(item['text'])
    return '\n'.join(parts)
