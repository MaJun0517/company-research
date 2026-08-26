"""采集规范：每报告类型 章节 -> [Query]。年份用 {year}/{prev_year} 运行时替换，避免硬编码过时。

vertical 为 anysearch 垂直域提示（finance/business 等），best-effort：解析不到 sub_domain 时降级为通用搜索。
"""
from __future__ import annotations

from dataclasses import dataclass

BATCH_MAX = 5  # anysearch batch_search 单次最多查询数


@dataclass(frozen=True)
class Query:
    template: str
    vertical: str | None = None
    max_results: int = 5


COLLECTION_SPEC = {
    "company_overview": [
        ("基本信息", [Query("{company} 公司 成立时间 注册资本 法人代表 注册地址")]),
        ("股权结构", [Query("{company} 股权结构 主要股东 持股比例", vertical="business")]),
        ("管理团队", [Query("{company} 管理层 高管 简介 背景 任职")]),
        ("主营业务", [Query("{company} 主营业务 产品线 业务板块", vertical="business")]),
        ("经营表现", [Query("{company} 营业收入 净利润 {prev_year} {year} 业绩", vertical="finance"),
                      Query("{company} 行业排名 市场份额 市占率")]),
        ("融资历史", [Query("{company} 融资 投资方 IPO 上市 估值", vertical="finance")]),
        ("最新动态", [Query("{company} 最新新闻 动态 {year}")]),
        ("风险与挑战", [Query("{company} 风险 挑战 争议 处罚 诉讼")]),
    ],
    # 行业调研为唯一报告产物：公司概况内容揉进对应行业章节，
    # 因此各章节补充公司特定查询（财务/份额/风险/战略），一次采集覆盖全部。
    # {industry} 为可选行业词（collector --industry）：未指定时该查询自动跳过。
    # 纯行业查询（去公司名）补齐市场规模/政策/技术等"行业面"数据，
    # 避免章节被公司相关报道占满而缺行业全景。
    "industry_report": [
        ("行业定义", [Query("{company} 所属行业 产业链 上下游 细分", vertical="business"),
                      Query("{industry} 行业定义 产业链 上下游 细分", vertical="business")]),
        ("市场规模", [Query("{company} 所属行业 市场规模 {prev_year} {year} 增速", vertical="finance"),
                      Query("{company} 市场份额 行业地位 营收规模 排名"),
                      Query("{industry} 市场规模 {prev_year} {year} 增速 预测", vertical="finance"),
                      Query("{industry} 市场规模 报告 研报 {prev_year} {year}", vertical="finance")]),
        ("政策环境", [Query("{company} 所属行业 政策 监管 法规 {year}"),
                      Query("{industry} 政策 监管 法规 {year}")]),
        ("竞争格局", [Query("{company} 竞争对手 市场份额 排名 TOP", vertical="business"),
                      Query("{company} 竞争格局 主要玩家 头部企业"),
                      Query("{industry} 竞争格局 主要玩家 头部企业 排名", vertical="business")]),
        ("技术趋势", [Query("{company} 所属行业 技术趋势 数字化 AI 创新"),
                      Query("{industry} 技术趋势 数字化 AI 创新")]),
        ("商业模式", [Query("{company} 所属行业 商业模式 盈利模式", vertical="business"),
                      Query("{company} 商业模式 盈利模式 收入结构"),
                      Query("{industry} 商业模式 盈利模式 收入")]),
        ("对标分析", [Query("{company} 对标 同行 指标比较 优劣势", vertical="finance"),
                      Query("{company} 营业收入 净利润 {prev_year} {year} 业绩 财务", vertical="finance"),
                      Query("{company} 竞争对手 对比 竞品 优劣势"),
                      Query("{industry} 主要厂商 头部企业 营收 排名")]),
        ("风险与挑战", [Query("{company} 所属行业 风险 挑战 瓶颈"),
                        Query("{company} 风险 挑战 争议 处罚"),
                        Query("{industry} 风险 挑战 瓶颈 监管")]),
        ("发展趋势", [Query("{company} 所属行业 发展趋势 展望 预测 {year}"),
                      Query("{company} 战略 布局 新业务 前景 {year}"),
                      Query("{industry} 发展趋势 展望 预测 {year}")]),
    ],
}


def resolve_query(q: Query, company: str, year: int, prev_year: int,
                  industry: str = '') -> str:
    """替换 {company}/{year}/{prev_year}/{industry} 占位符。"""
    return (q.template
            .replace('{company}', company)
            .replace('{year}', str(year))
            .replace('{prev_year}', str(prev_year))
            .replace('{industry}', industry))
