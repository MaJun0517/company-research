import pytest
from runner import run_claude, ClaudeRunnerError


@pytest.mark.slow
@pytest.mark.asyncio
async def test_run_claude_returns_string():
    """基本调用：传入简单 prompt，应返回非空字符串"""
    result = await run_claude("用一句话介绍微软公司。", timeout=120)
    assert isinstance(result, str)
    assert len(result) > 10
    assert "微软" in result


@pytest.mark.slow
@pytest.mark.asyncio
async def test_run_claude_with_chinese_company():
    """中文公司名应正确处理"""
    result = await run_claude("用一句话介绍华为技术有限公司。", timeout=120)
    assert isinstance(result, str)
    assert len(result) > 10


@pytest.mark.asyncio
async def test_run_claude_empty_prompt_raises():
    """空 prompt 应抛出 ValueError"""
    with pytest.raises(ValueError, match="prompt must not be empty"):
        await run_claude("", timeout=10)
