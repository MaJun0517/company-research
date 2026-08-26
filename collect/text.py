"""文本工具：关键词打分 + 智能截断（HTML / PDF 深抓共用）。

PDF 与 HTML 深抓的输出上限不同，但都用同一个策略：
优先保留开头 + 关键词命中最多的段落，而不是一刀切前 N 字符。
"""
from __future__ import annotations

import re

# 年报/研究页关键财务段关键词（用于智能截断保留）
FINANCE_KEYWORDS = [
    '主要会计数据', '财务指标', '营业收入', '净利润', '总资产', '净资产',
    '资产负债率', '基本每股收益', '毛利率', '经营活动现金流量', '资产负债表',
    '利润表', '现金流量表', '合并利润表', '扣除非经常性损益',
]

# 公司名后缀/地域前缀（用于提取品牌词，判断来源相关性）
_COMPANY_SUFFIXES = (
    '股份有限公司', '有限责任公司', '有限公司', '股份公司', '集团公司', '集团',
    '控股', '科技', '智能', '技术', '信息', '网络', '电子',
)
_LOCALITY_PREFIXES = (
    '北京', '上海', '广州', '深圳', '天津', '重庆', '杭州', '南京', '苏州', '成都',
    '武汉', '西安', '宁波', '青岛', '厦门', '大连', '长沙', '郑州', '济南', '合肥',
    '福州', '昆明', '哈尔滨', '长春', '沈阳', '石家庄', '太原', '南昌', '贵阳',
    '兰州', '南宁', '无锡', '常州', '佛山', '东莞', '珠海', '中山', '嘉兴', '绍兴',
    '台州', '金华', '南通', '徐州', '温州', '烟台', '潍坊', '洛阳', '柳州', '桂林',
)


def company_brand(company: str) -> str:
    """从公司全名提取品牌词（去地域前缀/公司后缀），用于来源相关性判断。

    例：'北京杉数智能科技有限公司' -> '杉数'；'小米科技有限责任公司' -> '小米'。
    提取失败返回原串。
    """
    name = (company or '').strip()
    for p in _LOCALITY_PREFIXES:
        if name.startswith(p) and len(name) > len(p) + 1:
            name = name[len(p):]
            break
    changed = True
    while changed:
        changed = False
        for suf in _COMPANY_SUFFIXES:
            if name.endswith(suf) and len(name) > len(suf):
                name = name[:-len(suf)]
                changed = True
                break
    return name or (company or '').strip()


def smart_truncate(text: str, limit: int, extra_keywords: list[str] | None = None) -> str:
    """优先保留开头 + 含关键词的段落；否则取前 limit 字符。

    段落按空行切分；每段按关键词命中数打分，取分最高的一段附近（±8 段）。
    head（前 3 段）+ 高分 chunk 拼装，超长时保留 chunk 本身。
    """
    if not text or len(text) <= limit:
        return text
    paras = [p.strip() for p in re.split(r'\n\s*\n', text) if p.strip()]
    keywords = FINANCE_KEYWORDS + (extra_keywords or [])
    best: tuple[int, int] | None = None  # (score, index)
    for i, p in enumerate(paras):
        score = sum(p.count(kw) for kw in keywords)
        if score and (best is None or score > best[0]):
            best = (score, i)
    head = '\n\n'.join(paras[:3])
    if best:
        chunk = '\n\n'.join(paras[best[1]:best[1] + 8])
        if len(chunk) <= limit - len(head) - 2:
            return (head + '\n\n' + chunk)[:limit]
        return chunk[:limit]
    return text[:limit]


_CJK_ANY = re.compile(r'[一-鿿]')
_CJK_RUN = re.compile(r'[一-鿿]{3,}')

# 导航/菜单行：整行由一个或多个"短标签链接"组成（如 [首页](url)、- [企业列表](url)）
_LINK_ONLY_LINE = re.compile(
    r'^(?:-\s*)?(?:\s*\[[^\]\n]{1,20}\]\(\S+\))+\s*$'
)


def _is_link_only_line(line: str) -> bool:
    return bool(_LINK_ONLY_LINE.match(line))


def strip_nav_links(text: str) -> str:
    """去除深抓页面里的导航/菜单行（整行仅为短标签链接），保留正文。

    站内导航（如 iyiou/天眼查的 [首页](url) [企业列表](url) 菜单）在 markdown 里
    表现为"整行都是短链接"（标签可含空格、可多链接同行）；正文段落通常含其它文字。
    """
    out = []
    for line in text.splitlines():
        if _is_link_only_line(line.strip()):
            continue
        out.append(line)
    return '\n'.join(out)


def clean_pdf_fragments(text: str) -> str:
    """去除 PDF 版式碎片行（PPT 转 PDF 的乱序单字行），保留可读正文/标题。

    判定：行内含连续 >=3 个无空格汉字 → 可读行保留；有汉字但最长连续 run < 3
    （如"技 科 数 杉"）→ 版式碎片行丢弃；英文/正文行保留；纯数字/符号行丢弃。
    碎片行替换为空行再折叠，避免正文粘连。
    """
    kept = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            kept.append('')
            continue
        if _CJK_RUN.search(line):
            kept.append(raw)                       # 可读中文行（含正文/标题/混合行）
        elif _CJK_ANY.search(line):
            kept.append('')                        # 有汉字但无连续 run → 版式碎片
        elif re.search(r'[A-Za-z]{3,}', line):
            kept.append(raw)                       # 英文内容行
        else:
            kept.append('')                        # 纯数字/符号/页码
    out = []
    prev_blank = False
    for line in kept:
        blank = not line.strip()
        if blank and prev_blank:
            continue
        out.append(line)
        prev_blank = blank
    return '\n'.join(out).strip()
