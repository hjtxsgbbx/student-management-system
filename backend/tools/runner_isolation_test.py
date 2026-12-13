"""Regression checks for test-only environments; never connects to a database."""
import os
from unittest.mock import patch

from run_all_tests import test_environment as clean_test_environment
from verify_mysql import Sandbox


HOST_CONFIGURATION = {
    "PATH": os.environ.get("PATH", ""),
    "SMS_BROWSER_CHANNEL": "chromium",
    "SPRING_FLYWAY_URL": "jdbc:mysql://unreachable.invalid/keep",
    "SPRING_FLYWAY_USER": "external_user",
    "SPRING_FLYWAY_PASSWORD": "external_secret",
    "SPRING_APPLICATION_JSON": '{"spring":{"flyway":{"url":"external"}}}',
    "SPRING_CONFIG_LOCATION": "file:/external/application.yml",
    "SPRING_DATASOURCE_URL": "external",
    "JAVA_TOOL_OPTIONS": "-Dspring.flyway.url=external",
    "_JAVA_OPTIONS": "-Dspring.datasource.url=external",
    "JDK_JAVA_OPTIONS": "-Dspring.application.json=external",
    "MAVEN_OPTS": "-Dspring.flyway.url=external",
    "MAVEN_ARGS": "-Dspring.flyway.url=external",
    "APP_AUTH_DEMO_MODE": "true",
    "PYTEST_ADDOPTS": "-k never_run",
    "PYTEST_PLUGINS": "missing_external_plugin",
    "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "0",
    "PYTHONPATH": "/external/plugins",
}


def test_h2_and_junit_remove_host_configuration():
    assert clean_test_environment(HOST_CONFIGURATION) == {
        "PATH": HOST_CONFIGURATION["PATH"], "SMS_BROWSER_CHANNEL": "chromium",
        "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1"
    }


def test_mysql_uses_only_its_disposable_database():
    with patch.dict(os.environ, HOST_CONFIGURATION, clear=True):
        sandbox = Sandbox("unused-image", False)
        with patch.object(sandbox, "address", return_value="127.0.0.1:12345"):
            env = sandbox.app_env("sms_verify_synthetic")
    assert env["SPRING_DATASOURCE_URL"].startswith("jdbc:mysql://127.0.0.1:12345/sms_verify_synthetic?")
    assert env["SPRING_DATASOURCE_USERNAME"] == "sms_test"
    assert env["SPRING_FLYWAY_ENABLED"] == "true"
    assert env["SPRING_PROFILES_ACTIVE"] == "prod"
    assert env["APP_AUTH_DEMO_MODE"] == "false"
    assert env["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] == "1"
    assert not ({"PYTEST_ADDOPTS", "PYTEST_PLUGINS", "PYTHONPATH"} & env.keys())
    for name in ("SPRING_FLYWAY_URL", "SPRING_FLYWAY_USER", "SPRING_FLYWAY_PASSWORD",
                 "SPRING_APPLICATION_JSON", "SPRING_CONFIG_LOCATION", "JAVA_TOOL_OPTIONS",
                 "_JAVA_OPTIONS", "JDK_JAVA_OPTIONS", "MAVEN_OPTS", "MAVEN_ARGS"):
        assert name not in env


def test_mysql_demo_removes_external_migration_configuration():
    with patch.dict(os.environ, HOST_CONFIGURATION, clear=True):
        sandbox = Sandbox("unused-image", False)
        with patch.object(sandbox, "address", return_value="127.0.0.1:12345"):
            env = sandbox.app_env("sms_verify_synthetic", demo=True)
    assert env["SPRING_FLYWAY_ENABLED"] == "false"
    assert env["APP_AUTH_DEMO_MODE"] == "true"
    assert env["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] == "1"
    assert not ({"PYTEST_ADDOPTS", "PYTEST_PLUGINS", "PYTHONPATH"} & env.keys())
    assert "SPRING_FLYWAY_URL" not in env
    assert "SPRING_APPLICATION_JSON" not in env
