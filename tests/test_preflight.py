"""Preflight 模块测试"""
from preflight import (
    CheckResult, CheckLevel,
    check_python_version, check_dependencies,
    check_port_available, check_disk_space,
    check_chinese_path, run_all_checks,
)


class TestCheckPythonVersion:
    def test_returns_check_result(self):
        result = check_python_version()
        assert isinstance(result, CheckResult)
        assert result.level in (CheckLevel.PASS, CheckLevel.WARN, CheckLevel.BLOCK)

    def test_detects_current_version(self):
        result = check_python_version()
        assert result.ok
        assert '3.' in result.detail


class TestCheckDependencies:
    def test_dependencies_installed(self):
        result = check_dependencies()
        assert result.ok
        assert '均已安装' in result.detail


class TestCheckPortAvailable:
    def test_port_available(self):
        result = check_port_available()
        assert result.ok


class TestCheckDiskSpace:
    def test_has_enough_space(self):
        result = check_disk_space()
        assert result.ok


class TestCheckChinesePath:
    def test_chinese_path_works(self):
        result = check_chinese_path()
        assert result.level != CheckLevel.BLOCK


class TestRunAllChecks:
    def test_returns_eight_results(self):
        results = run_all_checks()
        assert len(results) == 8
        for r in results:
            assert isinstance(r, CheckResult)
            assert r.name
            assert r.detail
