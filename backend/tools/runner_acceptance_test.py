"""Offline regressions for acceptance filtering and directory write guards."""
from contextlib import nullcontext
import os
import subprocess
import sys
from types import SimpleNamespace

import pytest

import directory_flow_test as directory_flow
import run_all_tests as runner
import verify_mysql as mysql
from verify_mysql import Sandbox


def test_h2_discards_external_pytest_filters_and_plugins():
    env = runner.test_environment({
        "PATH": os.environ.get("PATH", ""),
        "PYTEST_ADDOPTS": "-k never_run --deselect=required",
        "PYTEST_PLUGINS": "missing_external_plugin",
        "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "0",
        "PYTHONPATH": "/external/plugins",
        "PYTHONOPTIMIZE": "1",
    })
    addopts, plugins = env.get("PYTEST_ADDOPTS"), env.get("PYTEST_PLUGINS")
    assert addopts is None
    assert plugins is None
    assert "PYTHONPATH" not in env
    assert "PYTHONOPTIMIZE" not in env
    assert env["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] == "1"


def test_mysql_discards_external_pytest_filters_and_plugins(monkeypatch):
    monkeypatch.setenv("PYTEST_ADDOPTS", "-k never_run")
    monkeypatch.setenv("PYTEST_PLUGINS", "missing_external_plugin")
    sandbox = Sandbox("unused-image", False)
    monkeypatch.setattr(sandbox, "address", lambda: "127.0.0.1:12345")
    env = sandbox.app_env("sms_verify_synthetic", demo=True)
    addopts, plugins = env.get("PYTEST_ADDOPTS"), env.get("PYTEST_PLUGINS")
    assert addopts is None
    assert plugins is None
    assert env["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] == "1"
    assert env["SPRING_PROFILES_ACTIVE"] == "mysql"


@pytest.mark.parametrize("failed", [None, "schedule"])
def test_mysql_campus_ui_uses_isolated_pytest_per_module(monkeypatch, tmp_path, failed):
    calls = []
    jar = tmp_path / "reviewed.jar"
    monkeypatch.setenv("SMS_TEST_JAR", "unreviewed.jar")
    monkeypatch.setenv("SMS_CAMPUS_DOCKER", "0")
    monkeypatch.setenv("SPRING_DATASOURCE_URL", "external")
    monkeypatch.setattr(sys, "argv", ["verify_mysql.py", "--jar", str(jar), "--campus-ui-only"])
    monkeypatch.setattr(mysql, "check_jar", lambda path: calls.append(path))

    def simulate(suite, *, env):
        assert env["SMS_TEST_JAR"] == str(jar.resolve())
        assert env["SMS_CAMPUS_DOCKER"] == "1"
        assert "SPRING_DATASOURCE_URL" not in env
        calls.append(suite)
        if failed and failed in suite:
            return subprocess.CompletedProcess([], 1, "2 passed, 1 skipped", "")
        return subprocess.CompletedProcess([], 0, "3 passed", "")

    monkeypatch.setattr(mysql, "run_pytest", simulate)
    if failed:
        with pytest.raises(RuntimeError, match=failed):
            mysql.main()
    else:
        assert mysql.main() == 0
    expected = ["campus", "schedule"] if failed else ["campus", "schedule", "results", "academic", "lessons"]
    assert calls == [jar.resolve(), *(f"tools/{name}_ui_test.py" for name in expected)]


def test_temporary_suite_stays_within_its_own_collection_root(tmp_path):
    folder = tmp_path / 'nested'
    folder.mkdir()
    (tmp_path / 'conftest.py').write_text("raise RuntimeError('unrelated parent loaded')\n", encoding='utf-8')
    suite = folder / 'test_nested.py'
    suite.write_text("def test_root(pytestconfig):\n"
                     "    from pathlib import Path\n"
                     "    assert pytestconfig.rootpath == Path(__file__).parent\n", encoding='utf-8')
    result = runner.run_pytest(suite)
    assert result.returncode == 0, result.stdout + result.stderr


def test_pytest_runs_all_cases_despite_host_filters_and_plugin_injection(tmp_path):
    suite = tmp_path / "test_acceptance.py"
    suite.write_text("def test_required(): pass\ndef test_other(): pass\n", encoding="utf-8")
    env = dict(os.environ, PYTEST_ADDOPTS="-k other", PYTEST_PLUGINS="missing_external_plugin")
    result = runner.run_pytest(suite, env=env)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "2 passed" in result.stdout


@pytest.mark.parametrize("suite_name", ["test_acceptance.py", "atmosphere_ui_test.py"])
@pytest.mark.parametrize("outcome", ["skip", "deselect"])
def test_pytest_rejects_partial_execution(tmp_path, outcome, suite_name):
    suite = tmp_path / suite_name
    required = "import pytest\ndef test_required(): pytest.skip('not executed')\n"
    if outcome == "deselect":
        required = "def test_required(): pass\n"
        (tmp_path / "conftest.py").write_text(
            "def pytest_collection_modifyitems(items, config):\n"
            "    removed = [item for item in items if item.name == 'test_required']\n"
            "    items[:] = [item for item in items if item not in removed]\n"
            "    config.hook.pytest_deselected(items=removed)\n", encoding="utf-8")
    suite.write_text(required + "def test_other(): pass\n", encoding="utf-8")
    result = runner.run_pytest(suite)
    assert result.returncode != 0, result.stdout + result.stderr
    assert ("skipped" if outcome == "skip" else "deselected") in result.stdout, result.stdout + result.stderr


def test_pytest_requires_the_live_case_to_appear_in_execution_report(tmp_path):
    suite = tmp_path / "directory_ui_test.py"
    suite.write_text("def test_other(): pass\n", encoding="utf-8")
    result = runner.run_pytest(suite)
    assert result.returncode != 0, result.stdout + result.stderr
    assert "test_live_built_directory_hooks_with_preview_only" in result.stderr


def test_pytest_accepts_the_required_live_case_when_it_passes(tmp_path):
    suite = tmp_path / "directory_ui_test.py"
    suite.write_text(
        "def test_live_built_directory_hooks_with_preview_only(): pass\n", encoding="utf-8")
    result = runner.run_pytest(suite)
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize("base, marker", [
    (None, None),
    ("http://127.0.0.1:12345", None),
    ("http://127.0.0.1:12345", "http://127.0.0.1:12346"),
    ("http://127.0.0.1:18179", "http://127.0.0.1:18179"),
    ("http://localhost:18179", "http://localhost:18179"),
    ("http://external.invalid:12345", "http://external.invalid:12345"),
    ("http://127.0.0.1:not-a-port", "http://127.0.0.1:not-a-port"),
])
def test_directory_rejects_unverified_targets_before_login(monkeypatch, base, marker):
    monkeypatch.delenv("SMS_BASE_URL", raising=False)
    monkeypatch.delenv("SMS_ISOLATED_BASE_URL", raising=False)
    if base is not None:
        monkeypatch.setenv("SMS_BASE_URL", base)
    if marker is not None:
        monkeypatch.setenv("SMS_ISOLATED_BASE_URL", marker)
    monkeypatch.setattr(directory_flow, "BASE", base)
    with pytest.raises(pytest.fail.Exception):
        directory_flow.isolated_directory_target.__wrapped__()


def test_directory_accepts_an_explicit_matching_loopback_target(monkeypatch):
    base = "http://127.0.0.1:12345"
    monkeypatch.setenv("SMS_BASE_URL", base)
    monkeypatch.setenv("SMS_ISOLATED_BASE_URL", base)
    monkeypatch.setattr(directory_flow, "BASE", base)
    directory_flow.isolated_directory_target.__wrapped__()


@pytest.mark.parametrize("backend", ["h2", "mysql"])
def test_atmosphere_gets_its_own_pytest_invocation(monkeypatch, tmp_path, backend):
    """Dry-run the real grouping logic without launching Java, Docker or browsers."""
    calls = []
    maven_calls = []
    base = "http://127.0.0.1:12345"
    output = "Tests run: 1, Failures: 0, Errors: 0, Skipped: 0\n通过 1 项，失败 0 项\n✔ 通过"
    success = subprocess.CompletedProcess([], 0, output, "")

    def capture_pytest(*suites, env=None):
        calls.append((suites, env))
        return subprocess.CompletedProcess([], 0, "1 passed", "")

    module = runner if backend == "h2" else mysql
    monkeypatch.setattr(module, "run_pytest", capture_pytest)
    monkeypatch.setattr(module, "test_server", lambda *args, **kwargs: nullcontext(base))
    if backend == "h2":
        import zipfile
        with zipfile.ZipFile(tmp_path / "student-management-system-1.0.0.jar", "w"):
            pass
        monkeypatch.chdir(runner.BACKEND)
        monkeypatch.setattr(sys, "argv", ["run_all_tests.py", "--build-dir", str(tmp_path)])
        monkeypatch.setattr(runner, "find_mvn", lambda: "unused-mvn")
        def capture_run(command, *args, **kwargs):
            if command[0] == "unused-mvn":
                maven_calls.append((command, kwargs.get("env")))
            return success

        monkeypatch.setenv("MAVEN_OPTS", "-Xmx16g -Dexternal=unsafe")
        monkeypatch.setenv("JAVA_TOOL_OPTIONS", "-Xmx16g")
        monkeypatch.setattr(runner, "run", capture_run)
        assert runner.main() == 0
        assert len(maven_calls) == 1
        command, env = maven_calls[0]
        assert "-DargLine=-Xms32m -Xmx512m -XX:+UseSerialGC" in command
        assert env["MAVEN_OPTS"] == "-Xms32m -Xmx384m -XX:+UseSerialGC"
        assert "JAVA_TOOL_OPTIONS" not in env
    else:
        def sql(_database, query):
            output = ""
            if query == "SHOW TABLES;":
                output = "\n".join(mysql.BUSINESS_TABLES)
            elif query.startswith("SELECT COUNT(*) FROM student;"):
                output = "33\n李明"
            return SimpleNamespace(stdout=output)

        db = SimpleNamespace(create_database=lambda _label: "sms_verify_synthetic", sql=sql,
                             app_env=lambda *args, **kwargs: {},
                             call=lambda *args, **kwargs: success)
        mysql.verify_demo(db, tmp_path / "unused.jar", False)
    atmosphere = [(suites, env) for suites, env in calls
                  if "tools/atmosphere_ui_test.py" in suites]
    assert len(atmosphere) == 1
    for file in ('tools/interaction_ui_test.py', 'tools/interaction_race_test.py',
                 'tools/board_studio_ui_test.py', 'tools/motion_scheduler_test.py'):
        selected = [suites for suites, _env in calls if file in suites]
        assert selected == [(file,)], 'Playwright suites must use separate processes'
    suites, env = atmosphere[0]
    assert suites == ("tools/atmosphere_ui_test.py",)
    assert env["SMS_BASE_URL"] == base
    assert env["SMS_ISOLATED_BASE_URL"] == base


@pytest.mark.parametrize("explicit_env", [False, True])
def test_test_server_uses_bounded_heap_and_serial_gc(monkeypatch, tmp_path, explicit_env):
    import local_test_server as server

    launches = []
    blocked = {"JAVA_TOOL_OPTIONS", "_JAVA_OPTIONS", "JDK_JAVA_OPTIONS", "MAVEN_OPTS", "MAVEN_ARGS"}
    supplied = {key: "-Xmx16g" for key in blocked}
    supplied["SPRING_DATASOURCE_URL"] = "jdbc:mysql://127.0.0.1:12345/sms_verify_synthetic"
    for key, value in supplied.items():
        monkeypatch.setenv(key, value)

    def start(command, **kwargs):
        launches.append((command, kwargs["env"]))
        kwargs["stdout"].write(b"Tomcat started on port 12345\n")
        kwargs["stdout"].flush()
        return SimpleNamespace(poll=lambda: None, terminate=lambda: None,
                               wait=lambda **_kwargs: 0)

    monkeypatch.setattr(server.subprocess, "Popen", start)
    with server.test_server("--spring.profiles.active=h2", jar=tmp_path / "unused.jar",
                            env=supplied if explicit_env else None) as base:
        assert base == "http://127.0.0.1:12345"
    assert not list(tmp_path.glob("sms-test-*.log"))
    command, env = launches[0]
    assert command[:6] == ["java", "-Xms32m", "-Xmx512m", "-XX:+UseSerialGC",
                           "-jar", str(tmp_path / "unused.jar")]
    assert not (blocked & env.keys())
    assert env["SPRING_DATASOURCE_URL"] == supplied["SPRING_DATASOURCE_URL"]


def test_server_log_is_cleaned_even_if_java_cannot_launch(monkeypatch, tmp_path):
    import local_test_server as server

    def fail(*args, **kwargs):
        raise FileNotFoundError("java missing")

    monkeypatch.setattr(server.subprocess, "Popen", fail)
    with pytest.raises(FileNotFoundError, match="java missing"):
        with server.test_server(jar=tmp_path / "unused.jar"):
            pytest.fail("The server should not start")
    assert not list(tmp_path.glob("sms-test-*.log"))


@pytest.fixture()
def reviewed_static_jar(tmp_path, monkeypatch):
    """A complete runtime-shaped ZIP; none of its entries execute."""
    import zipfile

    static = tmp_path / "static"
    static.mkdir()
    assets = {
        "index.html": b"<link href='board-studio.css'><script src='atmosphere.js'></script>",
        "atmosphere.js": b"window.FolioAtmosphere = {};\n",
        "board-studio.css": b"body { color: green; }\n",
        "art/paper.webp": b"RIFF\x00\xffWEBP",
    }
    for name, content in assets.items():
        target = static / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
    migrations = tmp_path / "migrations"
    migrations.mkdir()
    monkeypatch.setattr(mysql, "STATIC", static, raising=False)
    monkeypatch.setattr(mysql, "MIGRATIONS", migrations)

    def build(change=None, target="atmosphere.js"):
        jar = tmp_path / "reviewed.jar"
        entries = dict(assets)
        if change == "missing":
            entries.pop(target)
        elif change == "changed":
            entries[target] += b"stale"
        elif change == "extra":
            entries["obsolete.js"] = b"old code"
        with zipfile.ZipFile(jar, "w") as archive:
            for name, content in entries.items():
                archive.writestr("BOOT-INF/classes/static/" + name, content)
            for marker in ("com/example/sms/auth/Passwords.class", "application-prod.yml"):
                archive.writestr("BOOT-INF/classes/" + marker, b"runtime marker")
            for dependency in ("flyway-core-", "flyway-mysql-", "mysql-connector-j-", "spring-security-crypto-"):
                archive.writestr("BOOT-INF/lib/" + dependency + "test.jar", b"")
        return jar

    return build


def test_check_jar_accepts_identical_text_and_nested_binary_assets(reviewed_static_jar):
    mysql.check_jar(reviewed_static_jar())


@pytest.mark.parametrize("change,target", [
    ("missing", "atmosphere.js"),
    ("missing", "board-studio.css"),
    ("changed", "index.html"),
    ("changed", "art/paper.webp"),
    ("extra", "obsolete.js"),
])
def test_check_jar_rejects_stale_static_resources(reviewed_static_jar, change, target):
    with pytest.raises(RuntimeError, match="static") as failure:
        mysql.check_jar(reviewed_static_jar(change, target))
    assert target in str(failure.value)


@pytest.mark.parametrize("stage", ["enterprise", "atmosphere"])
@pytest.mark.parametrize("failure_kind", ["exit", "partial", "timeout"])
def test_mysql_pytest_failure_preserves_only_redacted_diagnostic_tail(monkeypatch, stage, failure_kind):
    sandbox = Sandbox("unused-image", False)
    monkeypatch.setattr(sandbox, "create_database", lambda _label: "sms_verify_synthetic")
    monkeypatch.setattr(sandbox, "app_env", lambda *args, **kwargs: {})

    def sql(_database, query):
        output = ""
        if query == "SHOW TABLES;":
            output = "\n".join(mysql.BUSINESS_TABLES)
        elif query.startswith("SELECT COUNT(*) FROM student;"):
            output = "33\n\u674e\u660e"
        return SimpleNamespace(stdout=output)

    monkeypatch.setattr(sandbox, "sql", sql)
    success = subprocess.CompletedProcess([], 0, "1 passed\n\u2714 \u901a\u8fc7\n\u901a\u8fc7 1 \u9879\uff0c\u5931\u8d25 0 \u9879", "")
    monkeypatch.setattr(sandbox, "call", lambda *args, **kwargs: success)
    monkeypatch.setattr(mysql, "test_server", lambda *args, **kwargs: nullcontext("http://127.0.0.1:12345"))
    raw_token = "A" * 43
    bearer_token = "header.payload.signature"
    detail = ("AssertionError: diagnostic sentinel\n"
              + sandbox.root_password + " " + sandbox.password + "\n"
              + "Authorization: Bearer " + bearer_token + "\n"
              + "unlabelled " + raw_token + "\n"
              + 'response={"token": "short-token-value"}\n')
    output = "LEADING_OUTPUT_MUST_BE_TRIMMED\n" + "x" * 5000 + "\n" + detail

    def pytest_result(*suites, env=None):
        if f"tools/{stage}_ui_test.py" not in suites:
            return success
        if failure_kind == "timeout":
            raise subprocess.TimeoutExpired(["pytest"], 9, output=output.encode(), stderr=b"timeout stderr sentinel")
        return subprocess.CompletedProcess([], 1 if failure_kind == "exit" else 0,
                                           output, "1 failed" if failure_kind == "exit" else "1 passed, 1 skipped")

    monkeypatch.setattr(mysql, "run_pytest", pytest_result)
    with pytest.raises(RuntimeError) as failure:
        mysql.verify_demo(sandbox, mysql.JAR, False)
    message = str(failure.value)
    assert stage in message and "diagnostic sentinel" in message
    assert "LEADING_OUTPUT_MUST_BE_TRIMMED" not in message
    assert len(message) < 3500
    for secret in (sandbox.root_password, sandbox.password, raw_token, bearer_token, "short-token-value"):
        assert secret not in message
    assert "[redacted]" in message
    if failure_kind == "timeout":
        assert "timeout" in message.lower() and "stderr sentinel" in message
    else:
        assert ("exit 1" if failure_kind == "exit" else "1 skipped") in message


@pytest.mark.parametrize("draws", [0, 1, 10])
def test_motion_profile_measures_whole_window_instead_of_only_drawing_burst(draws):
    import json
    import motion_profile as profile

    # Execute the real instrumentation with a deterministic clock, without a DOM or browser.
    program = r"""
const vm = require('vm');
let now = 0, frames = 0, pending = [];
const context = {performance:{now:()=>now}, window:{
  FolioAtmosphere:{getState:()=>({frames})},
  requestAnimationFrame:fn=>{pending.push(fn);return pending.length;}
}};
vm.runInNewContext(process.argv[1], context);
now = 1000;
context.window.startMotionSample();
for (let i=0;i<Number(process.argv[2]);i++) {
  now = 1100 + i*1000/60;
  context.window.requestAnimationFrame(()=>{frames++;now+=0.5;});
  pending.shift()(now);
}
now = 7000;
console.log(JSON.stringify(context.window.stopMotionSample()));
"""
    env = {key: value for key, value in os.environ.items()
           if key.upper() not in {"NODE_OPTIONS", "NODE_PATH"}}
    result = subprocess.run(["node", "-e", program, profile.INSTRUMENT, str(draws)],
                            check=True, capture_output=True, text=True, timeout=20, env=env)
    sample = profile.summarize_sample(json.loads(result.stdout))
    assert sample["durationMs"] == 6000
    assert sample["draws"] == draws
    assert sample["wholeWindowDrawRateHz"] == pytest.approx(draws / 6)
    assert sample["approximateFps"] == pytest.approx(draws / 6)
    assert sample["leadingIdleMs"] == (100 if draws else 6000)
    if draws:
        assert sample["trailingIdleMs"] == pytest.approx(5899.5 - (draws - 1) * 1000 / 60)
    else:
        assert sample["trailingIdleMs"] == 6000
    if draws > 1:
        assert sample["drawingRafCadenceHz"] == pytest.approx(60)
        assert "presentation" in sample["metricDefinitions"]["drawingRafCadenceHz"].lower()
    else:
        assert sample["drawingRafCadenceHz"] is None


@pytest.mark.parametrize("failure_at", ["new_context", "init_script", "context_close"])
def test_motion_profile_always_closes_its_owned_browser(monkeypatch, tmp_path, failure_at):
    import motion_profile as profile

    closed = []

    def fail():
        raise RuntimeError("profile setup sentinel")

    def close_context():
        closed.append("context")
        if failure_at == "context_close":
            raise RuntimeError("context close sentinel")

    context = SimpleNamespace(add_init_script=lambda _script: fail(), close=close_context)
    browser = SimpleNamespace(
        new_context=lambda **kwargs: fail() if failure_at == "new_context" else context,
        close=lambda: closed.append("browser"),
    )
    playwright = SimpleNamespace(chromium=SimpleNamespace(launch=lambda **kwargs: browser))
    monkeypatch.setattr(profile, "sync_playwright", lambda: nullcontext(playwright))
    monkeypatch.setattr(sys, "argv", ["motion_profile.py", "--output", str(tmp_path)])
    with pytest.raises(RuntimeError, match="sentinel"):
        profile.main()
    assert closed == (["browser"] if failure_at == "new_context" else ["context", "browser"])

