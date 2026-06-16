"""启动前环境检测模块。每项检测返回 CheckResult."""
import sys
import os
import socket
import tempfile
import shutil
import subprocess
from dataclasses import dataclass
from enum import Enum


class CheckLevel(Enum):
    PASS = "pass"
    INFO = "info"
    WARN = "warn"
    BLOCK = "block"


@dataclass
class CheckResult:
    name: str
    level: CheckLevel
    ok: bool
    detail: str
    fix: str | None = None


def check_claude_cli() -> CheckResult:
    """检测 Claude Code CLI 是否可执行"""
    try:
        result = subprocess.run(
            ['claude', '--version'],
            capture_output=True, text=True, timeout=15
        )
        if result.returncode == 0:
            version = result.stdout.strip() or result.stderr.strip()
            return CheckResult(
                name="Claude Code CLI",
                level=CheckLevel.PASS, ok=True,
                detail=f"已安装 ({version})"
            )
        return CheckResult(
            name="Claude Code CLI",
            level=CheckLevel.BLOCK, ok=False,
            detail="claude 命令返回异常",
            fix="请重新安装: npm install -g @anthropic-ai/claude-code"
        )
    except FileNotFoundError:
        return CheckResult(
            name="Claude Code CLI",
            level=CheckLevel.BLOCK, ok=False,
            detail="claude 命令未找到",
            fix="请安装: npm install -g @anthropic-ai/claude-code"
        )
    except subprocess.TimeoutExpired:
        return CheckResult(
            name="Claude Code CLI",
            level=CheckLevel.BLOCK, ok=False,
            detail="claude 命令超时",
            fix="请检查系统资源后重试"
        )


def check_claude_noninteractive() -> CheckResult:
    """检测 claude -p 非交互模式是否可用 (API Key 是否配置)"""
    try:
        result = subprocess.run(
            ['claude', '-p', 'reply with only the word: ok'],
            capture_output=True, text=True, timeout=60
        )
        if result.returncode == 0 and 'ok' in result.stdout.lower():
            return CheckResult(
                name="Claude 非交互模式",
                level=CheckLevel.PASS, ok=True,
                detail="claude -p 模式可用"
            )
        stderr = result.stderr.strip()
        if 'api' in stderr.lower() or 'auth' in stderr.lower() or 'key' in stderr.lower():
            return CheckResult(
                name="Claude 非交互模式",
                level=CheckLevel.BLOCK, ok=False,
                detail=f"API Key 未配置或无效",
                fix="请配置 API Key。运行 claude 并按照提示设置，或设置环境变量 ANTHROPIC_API_KEY。"
            )
        return CheckResult(
            name="Claude 非交互模式",
            level=CheckLevel.BLOCK, ok=False,
            detail=f"claude -p 执行失败",
            fix="请检查 claude 配置: claude --help"
        )
    except FileNotFoundError:
        return CheckResult(
            name="Claude 非交互模式",
            level=CheckLevel.BLOCK, ok=False,
            detail="claude 命令不可用",
            fix="请先安装 Claude Code CLI"
        )
    except subprocess.TimeoutExpired:
        return CheckResult(
            name="Claude 非交互模式",
            level=CheckLevel.BLOCK, ok=False,
            detail="claude -p 调用超时",
            fix="请检查网络连接和 API 配置"
        )


def check_python_version() -> CheckResult:
    """检测 Python 版本"""
    version = sys.version_info
    ver_str = f"{version.major}.{version.minor}.{version.micro}"
    if version >= (3, 10):
        return CheckResult(
            name="Python 版本",
            level=CheckLevel.PASS, ok=True,
            detail=f"Python {ver_str} (>= 3.10)"
        )
    return CheckResult(
        name="Python 版本",
        level=CheckLevel.WARN, ok=True,
        detail=f"Python {ver_str} (建议 >= 3.10)",
        fix="建议升级到 Python 3.10+ 以获得最佳体验"
    )


def check_dependencies() -> CheckResult:
    """检测 Python 依赖包是否安装"""
    missing = []
    for pkg in ['fastapi', 'uvicorn', 'docx']:
        try:
            __import__(pkg)
        except ImportError:
            missing.append(pkg)
    if not missing:
        return CheckResult(
            name="Python 依赖",
            level=CheckLevel.PASS, ok=True,
            detail="fastapi, uvicorn, python-docx 均已安装"
        )
    return CheckResult(
        name="Python 依赖",
        level=CheckLevel.BLOCK, ok=False,
        detail=f"缺少: {', '.join(missing)}",
        fix=f"pip install {' '.join(missing)}"
    )


def check_port_available(start_port: int = 8080) -> CheckResult:
    """检测端口是否可用，不可用时自动推荐下一个"""
    port = start_port
    max_port = start_port + 100
    while port <= max_port:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            if s.connect_ex(('127.0.0.1', port)) != 0:
                if port == start_port:
                    return CheckResult(
                        name="端口可用",
                        level=CheckLevel.PASS, ok=True,
                        detail=f"端口 {port} 可用"
                    )
                else:
                    return CheckResult(
                        name="端口可用",
                        level=CheckLevel.WARN, ok=True,
                        detail=f"端口 {start_port} 被占用，将使用端口 {port}",
                        fix=f"如需使用 {start_port}，请释放该端口后重试"
                    )
        port += 1
    return CheckResult(
        name="端口可用",
        level=CheckLevel.BLOCK, ok=False,
        detail=f"端口 {start_port}-{max_port} 均被占用",
        fix="请释放一个端口后重试"
    )


def check_network() -> CheckResult:
    """检测网络连通性"""
    import urllib.request
    try:
        urllib.request.urlopen('https://www.google.com', timeout=10)
        return CheckResult(
            name="网络连通",
            level=CheckLevel.PASS, ok=True,
            detail="外网连接正常"
        )
    except Exception:
        try:
            urllib.request.urlopen('https://www.baidu.com', timeout=10)
            return CheckResult(
                name="网络连通",
                level=CheckLevel.WARN, ok=True,
                detail="部分外网连通（可能需要代理访问某些站点）",
                fix="如搜索国外公司，请确保代理/VPN可用"
            )
        except Exception:
            return CheckResult(
                name="网络连通",
                level=CheckLevel.WARN, ok=True,
                detail="无法连接外网",
                fix="请检查网络连接和代理设置"
            )


def check_chinese_path() -> CheckResult:
    """检测中文路径写入是否正常"""
    try:
        with tempfile.TemporaryDirectory() as tmpdir:
            test_path = os.path.join(tmpdir, '中文测试.txt')
            with open(test_path, 'w', encoding='utf-8') as f:
                f.write('test')
            if os.path.exists(test_path):
                return CheckResult(
                    name="中文路径",
                    level=CheckLevel.PASS, ok=True,
                    detail="中文文件名写入正常"
                )
    except Exception:
        pass
    return CheckResult(
        name="中文路径",
        level=CheckLevel.WARN, ok=True,
        detail="中文文件名写入可能有问题",
        fix="报告将使用英文文件名保存"
    )


def check_disk_space(min_mb: int = 100) -> CheckResult:
    """检测磁盘剩余空间"""
    total, used, free = shutil.disk_usage(os.getcwd())
    free_mb = free // (1024 * 1024)
    if free_mb >= min_mb:
        return CheckResult(
            name="磁盘空间",
            level=CheckLevel.PASS, ok=True,
            detail=f"剩余 {free_mb} MB"
        )
    return CheckResult(
        name="磁盘空间",
        level=CheckLevel.INFO, ok=True,
        detail=f"剩余仅 {free_mb} MB (建议 > {min_mb} MB)",
        fix="建议清理磁盘空间"
    )


def run_all_checks() -> list[CheckResult]:
    """执行全部 8 项检测，返回结果列表"""
    checks = [
        check_claude_cli,
        check_claude_noninteractive,
        check_python_version,
        check_dependencies,
        check_port_available,
        check_network,
        check_chinese_path,
        check_disk_space,
    ]
    results = []
    for check_fn in checks:
        try:
            result = check_fn()
        except Exception as e:
            result = CheckResult(
                name=check_fn.__name__,
                level=CheckLevel.WARN, ok=True,
                detail=f"检测异常: {str(e)}"
            )
        results.append(result)
    return results
