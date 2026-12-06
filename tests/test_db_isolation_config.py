import json
import os
import subprocess
import sys

import pytest
import sqlalchemy as sa

from config import MYSQL_POOL_RECYCLE_SECONDS, db_engine_options


def config_for(level, database_url='mysql+pymysql://user:pass@localhost/example'):
    env = os.environ.copy()
    env['DATABASE_URL'] = database_url
    if level is None:
        env.pop('DB_ISOLATION_LEVEL', None)
    else:
        env['DB_ISOLATION_LEVEL'] = level
    return subprocess.run([sys.executable, '-c',
        'import json; from config import Config; '
        'print(json.dumps(Config.SQLALCHEMY_ENGINE_OPTIONS))'],
        env=env, capture_output=True, text=True)


@pytest.mark.parametrize('database_url', [
    'mysql+pymysql://user:pass@localhost/example',
    'mariadb+pymysql://user:pass@localhost/example',
])
@pytest.mark.parametrize('level', [None, ''])
def test_mysql_and_mariadb_default_to_read_committed_with_pool_resilience(database_url, level):
    result = config_for(level, database_url=database_url)
    assert result.returncode == 0
    assert json.loads(result.stdout) == {
        'pool_pre_ping': True,
        'pool_recycle': MYSQL_POOL_RECYCLE_SECONDS,
        'isolation_level': 'READ COMMITTED',
    }


@pytest.mark.parametrize('level', [None, ''])
def test_sqlite_defaults_to_database_setting(level):
    result = config_for(level, database_url='sqlite:///tmp/example.sqlite3')
    assert result.returncode == 0
    assert json.loads(result.stdout) == {}


@pytest.mark.parametrize('level', ['READ COMMITTED', 'READ UNCOMMITTED', 'REPEATABLE READ', 'SERIALIZABLE', 'AUTOCOMMIT'])
def test_isolation_accepts_supported_values_and_keeps_mysql_pool_resilience(level):
    result = config_for(level)
    assert result.returncode == 0
    assert json.loads(result.stdout) == {
        'pool_pre_ping': True,
        'pool_recycle': MYSQL_POOL_RECYCLE_SECONDS,
        'isolation_level': level,
    }


def test_sqlite_explicit_isolation_level_omits_mysql_pool_options(monkeypatch):
    monkeypatch.setenv('DB_ISOLATION_LEVEL', 'SERIALIZABLE')
    options = db_engine_options('sqlite:///tmp/example.sqlite3')
    assert options == {'isolation_level': 'SERIALIZABLE'}


@pytest.mark.parametrize('database_url', [
    'mysql+pymysql://user:pass@localhost/example',
    'mariadb+pymysql://user:pass@localhost/example',
])
def test_mysql_and_mariadb_engine_options_configure_pool_resilience(monkeypatch, database_url):
    monkeypatch.delenv('DB_ISOLATION_LEVEL', raising=False)
    options = db_engine_options(database_url)
    assert options == {
        'pool_pre_ping': True,
        'pool_recycle': MYSQL_POOL_RECYCLE_SECONDS,
        'isolation_level': 'READ COMMITTED',
    }
    engine = sa.create_engine(database_url, **options)
    try:
        assert engine.pool._pre_ping is True
        assert engine.pool._recycle == MYSQL_POOL_RECYCLE_SECONDS
    finally:
        engine.dispose()


def test_sqlite_engine_options_create_valid_engine(monkeypatch):
    monkeypatch.delenv('DB_ISOLATION_LEVEL', raising=False)
    options = db_engine_options('sqlite://')
    assert options == {}
    engine = sa.create_engine('sqlite://', **options)
    try:
        with engine.connect() as conn:
            assert conn.scalar(sa.text('SELECT 1')) == 1
    finally:
        engine.dispose()


def test_isolation_rejects_invalid_value():
    result = config_for('INVALID')
    assert result.returncode != 0
    assert 'DB_ISOLATION_LEVEL' in result.stderr
