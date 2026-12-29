"""Verification fixtures must stay outside the runtime artifact and user databases."""
import shutil
import subprocess
import sys
from types import SimpleNamespace
import zipfile

import pytest
import local_test_server as server
import verify_compose


FIXTURE = server.BACKEND / "src/test/resources/verification/teaching-fixture.sql"
CONFIG = server.BACKEND / "src/test/resources/application-verification.yml"


def test_runtime_mappings_cannot_silently_replace_another_handler():
    from verify_routes import discover

    def entry(method, name):
        handler = dict(className="com.example.sms.Sample", name=name, descriptor="()V")
        conditions = dict(methods=[method], patterns=["/api/sample"])
        return dict(details=dict(handlerMethod=handler, requestMappingConditions=conditions))

    entries = [entry("GET", "read"), entry("GET", "read"), entry("POST", "write")]
    mappings = dict(contexts={"app": dict(mappings=dict(dispatcherServlets={"main": entries}))})
    assert discover(mappings) == {
        ("GET", "/api/sample"): "Sample#read",
        ("POST", "/api/sample"): "Sample#write",
    }
    entries.append(entry("GET", "another"))
    with pytest.raises(ValueError, match="Different handlers share GET /api/sample"):
        discover(mappings)


def test_legacy_domain_generator_preserves_current_sources(tmp_path):
    tools = tmp_path / "tools"
    tools.mkdir()
    script = shutil.copyfile(server.BACKEND / "tools/gen_domain.py", tools / "gen_domain.py")
    current = tmp_path / "src/main/java/com/example/sms/domain/StudentCourseRow.java"
    current.parent.mkdir(parents=True)
    current.write_text("existing fields", encoding="utf-8")
    subprocess.run([sys.executable, str(script)], cwd=tmp_path, check=True)
    assert current.read_text(encoding="utf-8") == "existing fields"
    assert list(current.parent.iterdir()) == [current]
    assert (tmp_path / "target/legacy-domain/StudentCourseRow.java").is_file()


def test_teaching_fixture_is_test_only_and_runtime_h2_disables_demo_policy():
    resources = server.BACKEND / "src/main/resources"
    assert not (resources / "db/h2/data.sql").exists()
    assert not (resources / "application-verification.yml").exists()
    assert FIXTURE.is_file() and CONFIG.is_file()
    h2 = (resources / "application-h2.yml").read_text(encoding="utf-8")
    assert "data-locations:" not in h2
    assert "demo-mode: false" in h2
    assert "self-registration-enabled: false" in h2


def test_verification_server_forces_owned_ephemeral_h2_and_ignores_host_config(monkeypatch, tmp_path):
    launches = []
    supplied = {
        "PATH": "unused", "JAVA_TOOL_OPTIONS": "-Dspring.datasource.url=external",
        "spring_datasource_url": "jdbc:mysql://unreachable.invalid/user_database",
        "SPRING_CONFIG_LOCATION": "file:/external/application.yml",
        "SPRING_APPLICATION_JSON": '{"spring":{"datasource":{"url":"external"}}}',
        "APP_AUTH_DEMO_MODE": "false", "SERVER_PORT": "8080",
    }

    def start(command, **kwargs):
        launches.append((command, kwargs["env"]))
        kwargs["stdout"].write(b"Tomcat started on port 12345\n")
        kwargs["stdout"].flush()
        return SimpleNamespace(poll=lambda: None, terminate=lambda: None, wait=lambda **kw: 0)

    monkeypatch.setattr(server.subprocess, "Popen", start)
    for _ in range(2):
        with server.test_server(verification_fixture=True, jar=tmp_path / "unused.jar", env=supplied) as base:
            assert base == "http://127.0.0.1:12345"
    urls = []
    for command, env in launches:
        assert env == {"PATH": "unused"}
        options = dict(arg[2:].split("=", 1) for arg in command if arg.startswith("--"))
        assert options["spring.profiles.active"] == "h2,verification"
        assert options["spring.config.location"] == "classpath:/," + CONFIG.as_uri()
        assert options["spring.sql.init.data-locations"] == FIXTURE.as_uri()
        assert options["spring.datasource.driver-class-name"] == "org.h2.Driver"
        assert options["spring.sql.init.mode"] == "always"
        assert options["spring.flyway.enabled"] == "false"
        assert options["spring.h2.console.enabled"] == "false"
        assert options["server.address"] == "127.0.0.1" and options["server.port"] == "0"
        urls.append(options["spring.datasource.url"])
    assert all(url.startswith("jdbc:h2:mem:sms_verification_") for url in urls)
    assert urls[0] != urls[1]


def test_fixture_mode_rejects_datasource_overrides_before_launch(monkeypatch, tmp_path):
    def forbidden(*args, **kwargs):
        pytest.fail("Fixture validation must happen before launching a JVM")
    monkeypatch.setattr(server.subprocess, "Popen", forbidden)
    with pytest.raises(ValueError, match="arguments"):
        with server.test_server("--spring.datasource.url=jdbc:mysql://unreachable.invalid/user_database",
                                verification_fixture=True, jar=tmp_path / "unused.jar"):
            pass


@pytest.mark.parametrize("entry", ["db/h2/data.sql", "verification/teaching-fixture.sql", "db/misnamed.sql"])
def test_artifact_guard_rejects_preexisting_teaching_sql_even_when_renamed(tmp_path, entry):
    jar = tmp_path / "contaminated.jar"
    original = FIXTURE if FIXTURE.exists() else server.BACKEND / "src/main/resources/db/h2/data.sql"
    with zipfile.ZipFile(jar, "w") as archive:
        archive.writestr("BOOT-INF/classes/" + entry, original.read_bytes())
    with pytest.raises(ValueError, match="fixture|teaching"):
        server.assert_runtime_fixture_free(jar)


def test_artifact_guard_accepts_schema_only_runtime(tmp_path):
    jar = tmp_path / "schema-only.jar"
    with zipfile.ZipFile(jar, "w") as archive:
        archive.writestr("BOOT-INF/classes/db/h2/schema.sql",
                         (server.BACKEND / "src/main/resources/db/h2/schema.sql").read_bytes())
    server.assert_runtime_fixture_free(jar)


def test_compose_restart_uses_new_loopback_port(monkeypatch):
    bindings = iter(['127.0.0.1:43210', '127.0.0.1:43211'])
    probes = []

    def compose(*command):
        assert command == ('port', 'app', '8080')
        return next(bindings)

    def probe(base, method, path):
        probes.append((base, path))
        return 200, {'status': 'UP'}

    monkeypatch.setattr(verify_compose, 'api', probe)
    for port in (43210, 43211):
        base = f'http://127.0.0.1:{port}'
        assert verify_compose.ready_url(compose) == base
        assert probes[-2:] == [(base, '/actuator/health/readiness'), (base, '/actuator/health/liveness')]


@pytest.mark.parametrize('binding', ['0.0.0.0:43210', '127.0.0.1:43210\n127.0.0.1:43211'])
def test_compose_rejects_ambiguous_or_public_bindings(binding):
    with pytest.raises(RuntimeError, match='loopback'):
        verify_compose.endpoint(lambda *args: binding, 'db', '3306')
