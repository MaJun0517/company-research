"""报告生成调度器：并行执行 Claude 研究任务，生成 MD + DOCX 文件"""
import os
import asyncio
from runner import run_claude, ClaudeRunnerError
from converter import convert

PROMPTS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'prompts')
OUTPUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'output')


def _load_prompt(filename: str, company: str) -> str:
    """加载 prompt 模板并替换公司名占位符"""
    path = os.path.join(PROMPTS_DIR, filename)
    with open(path, 'r', encoding='utf-8') as f:
        template = f.read()
    return template.replace('{{COMPANY}}', company)


async def _run_with_retry(prompt: str, label: str, timeout: int = 600, max_retries: int = 1) -> str:
    """运行 Claude 任务，失败后重试一次"""
    last_error = None
    for attempt in range(max_retries + 1):
        try:
            return await run_claude(prompt, timeout=timeout)
        except (ClaudeRunnerError, Exception) as e:
            last_error = e
            if attempt < max_retries:
                await asyncio.sleep(5)
    raise last_error


async def generate_reports(company: str, session_id: str, progress_callback=None) -> dict:
    """
    并行生成两份报告，通过 progress_callback 推送进度。

    Args:
        company: 公司名称
        session_id: 本次生成的唯一标识
        progress_callback: async def callback(step: str, message: str, progress: int)

    Returns:
        {
            "session_id": str,
            "company_overview": {"md": str, "docx": str},
            "industry_report": {"md": str, "docx": str}
        }
    """
    os.makedirs(OUTPUT_DIR, exist_ok=True)

    overview_prompt = _load_prompt('company_overview.md', company)
    industry_prompt = _load_prompt('industry_report.md', company)

    # 文件名使用 session_id 保证唯一性，避免中文路径问题
    base_name_company = f"company_overview_{session_id}"
    base_name_industry = f"industry_report_{session_id}"

    async def generate_overview():
        """生成公司概况"""
        if progress_callback:
            await progress_callback('searching', f'正在搜索 {company} 相关信息...', 10)
        md_content = await _run_with_retry(overview_prompt, '公司概况')
        if progress_callback:
            await progress_callback('generating_company', f'公司概况报告已生成', 45)

        md_path = os.path.join(OUTPUT_DIR, f'{base_name_company}.md')
        docx_path = os.path.join(OUTPUT_DIR, f'{base_name_company}.docx')
        with open(md_path, 'w', encoding='utf-8') as f:
            f.write(md_content)
        convert(md_path, docx_path)
        return {'md': md_path, 'docx': docx_path}

    async def generate_industry():
        """生成行业报告"""
        if progress_callback:
            await progress_callback('searching_industry', f'正在调研 {company} 所属行业...', 15)
        md_content = await _run_with_retry(industry_prompt, '行业报告')
        if progress_callback:
            await progress_callback('generating_industry', '行业调研报告已生成', 80)

        md_path = os.path.join(OUTPUT_DIR, f'{base_name_industry}.md')
        docx_path = os.path.join(OUTPUT_DIR, f'{base_name_industry}.docx')
        with open(md_path, 'w', encoding='utf-8') as f:
            f.write(md_content)
        convert(md_path, docx_path)
        return {'md': md_path, 'docx': docx_path}

    # 并行执行两份报告
    overview_future = asyncio.ensure_future(generate_overview())
    industry_future = asyncio.ensure_future(generate_industry())

    overview_result, industry_result = await asyncio.gather(
        overview_future, industry_future, return_exceptions=True
    )

    # 检查结果，支持优雅降级
    result = {
        'session_id': session_id,
        'company_overview': None,
        'industry_report': None,
        'errors': [],
    }

    if isinstance(overview_result, Exception):
        result['errors'].append(f'公司概况生成失败: {str(overview_result)}')
    else:
        result['company_overview'] = overview_result

    if isinstance(industry_result, Exception):
        result['errors'].append(f'行业报告生成失败: {str(industry_result)}')
    else:
        result['industry_report'] = industry_result

    if not result['company_overview'] and not result['industry_report']:
        raise RuntimeError('两份报告均生成失败: ' + '; '.join(result['errors']))

    return result
