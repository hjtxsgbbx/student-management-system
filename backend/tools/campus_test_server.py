"""Isolated school workflow fixtures. Never accept a shared database or server URL."""
from contextlib import contextmanager
import os

import pytest

from local_test_server import BACKEND, DEMO_ASSETS, JAR, test_server
from verify_mysql import IMAGE, Sandbox, check_jar


@pytest.fixture(scope='module')
def campus_engine():
    """Default to private H2. MySQL opt-in always provisions a new container."""
    if os.environ.get('SMS_CAMPUS_DOCKER') != '1':
        yield None
        return
    check_jar(JAR)
    with Sandbox(IMAGE, False).open() as db:
        yield db


@contextmanager
def campus_server(db):
    if db is None:
        with test_server(verification_fixture=True) as base:
            yield base
        return
    database = db.create_database('flows')
    for sql in ('01-schema.sql', '02-data.sql', '03-indexes-mysql.sql'):
        db.sql(database, (BACKEND / 'sql' / sql).read_text(encoding='utf-8'))
    env = dict(db.app_env(database, demo=True), SPRING_WEB_RESOURCES_STATIC_LOCATIONS=DEMO_ASSETS)
    with test_server('--spring.profiles.active=mysql', env=env, jar=JAR) as base:
        yield base
