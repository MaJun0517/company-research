"""Claude Code CLI 子进程调用封装"""
import asyncio
import re


class ClaudeRunnerError(Exception):
    """Claude CLI 调用失败"""
    pass


def _sanitize_prompt(prompt: str) -> str:
    """清理 prompt 中的特殊字符和过长空白"""
    if not prompt or not prompt.strip():
        raise ValueError("prompt must not be empty")
    prompt = re.sub(r'\n{4,}', '\n\n\n', prompt)
    return prompt.strip()


async def run_claude(prompt: str, timeout: int = 600) -> str:
    """
    调用 claude -p 执行任务并返回 stdout。

    Args:
        prompt: 完整的 prompt 文本
        timeout: 超时秒数 (默认 600s)

    Returns:
        Claude 返回的 markdown 文本

    Raises:
        ValueError: prompt 为空
        ClaudeRunnerError: CLI 调用失败或超时
    """
    prompt = _sanitize_prompt(prompt)

    try:
        proc = await asyncio.create_subprocess_exec(
            'claude', '-p', prompt,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await asyncio.wait_for(
            proc.communicate(), timeout=timeout
        )
    except asyncio.TimeoutError:
        raise ClaudeRunnerError(
            f"Claude CLI timed out after {timeout}s. "
            "The research task took too long. Try again or use a more specific company name."
        )

    if proc.returncode != 0:
        err_msg = stderr.decode('utf-8', errors='replace')
        raise ClaudeRunnerError(
            f"Claude CLI exited with code {proc.returncode}: {err_msg}"
        )

    result = stdout.decode('utf-8', errors='replace').strip()
    if not result:
        raise ClaudeRunnerError(
            "Claude CLI returned empty output. The company name may be unrecognized."
        )

    return result
