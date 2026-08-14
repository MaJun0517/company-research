"""Claude Code CLI 子进程调用封装"""
import asyncio
import os
import re
import shutil


class ClaudeRunnerError(Exception):
    """Claude CLI 调用失败"""
    pass


def _find_claude() -> str:
    """查找 claude CLI 可执行文件路径"""
    # 首先尝试直接查找
    claude_path = shutil.which('claude')
    if claude_path:
        return claude_path
    # Windows: 检查 npm 全局安装路径
    if os.name == 'nt':
        for base in [os.path.expandvars(r'%APPDATA%\\npm'),
                     os.path.expandvars(r'%LOCALAPPDATA%\\npm')]:
            for name in ['claude.cmd', 'claude.exe', 'claude']:
                path = os.path.join(base, name)
                if os.path.exists(path):
                    return path
    return 'claude'  # fallback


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
    claude_bin = _find_claude()

    try:
        # prompt 经 stdin 传入（UTF-8），避免 Windows 命令行 8191 字符上限
        proc = await asyncio.create_subprocess_exec(
            claude_bin, '-p',
            '--output-format', 'text',
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await asyncio.wait_for(
            proc.communicate(prompt.encode('utf-8')), timeout=timeout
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
