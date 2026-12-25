import os
import re
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from dotenv import load_dotenv
from sqlalchemy.engine import make_url


basedir = Path(__file__).resolve().parent
load_dotenv(dotenv_path=basedir / '.env', override=False)


def resolve_project_path(value):
    """Resolve a relative path against the project root."""
    path = Path(value)
    return str(path if path.is_absolute() else basedir / path)


def env_list(name):
    return [value.strip() for value in os.environ.get(name, '').split(',')
            if value.strip()]


def analytics_id(name, pattern):
    """An optional analytics ID; anything that is not well formed is ignored."""
    value = os.environ.get(name, '').strip()
    return value if re.fullmatch(pattern, value) else None


def analytics_script_url(name):
    """An optional https address of a self-hosted tracker script."""
    value = os.environ.get(name, '').strip()
    return value if re.fullmatch(r'https://[A-Za-z0-9.-]+(:\d+)?/[A-Za-z0-9._/-]+', value) else None


def display_timezone():
    """Zone used to show dates; the site is Chinese, so China time by default."""
    name = os.environ.get('DISPLAY_TIMEZONE', '').strip() or 'Asia/Shanghai'
    try:
        ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        return 'Asia/Shanghai'
    return name


def trusted_proxy_hops():
    """How many reverse proxies sit in front of the app (Caddy: 1).

    Only that many X-Forwarded-For entries, counted from the right, are trusted,
    so a visitor cannot make up their own address. 0 means no proxy.
    """
    value = os.environ.get('TRUSTED_PROXY_HOPS', '').strip()
    return int(value) if value.isdigit() and int(value) <= 5 else 1


SUPPORTED_ISOLATION_LEVELS = frozenset({
    'READ COMMITTED', 'READ UNCOMMITTED', 'REPEATABLE READ',
    'SERIALIZABLE', 'AUTOCOMMIT',
})
# Recycle idle MySQL/MariaDB connections well before default wait_timeout (28800s)
# and common 1-hour overrides so long-lived gunicorn workers do not hold stale sessions.
MYSQL_POOL_RECYCLE_SECONDS = 1800


def db_engine_options(database_url: str) -> dict[str, bool | int | str]:
    """Engine options for SQLAlchemy, tuned for MySQL/MariaDB resilience and isolation.

    MySQL/MariaDB enables ``pool_pre_ping`` and ``pool_recycle`` so long-lived
    gunicorn workers transparently replace pooled connections dropped by a
    database restart or idle timeout instead of failing the next request.
    MySQL/MariaDB also defaults to ``READ COMMITTED`` because MariaDB 11.4+
    enables ``innodb_snapshot_isolation`` under ``REPEATABLE READ``, which
    raises error 1020 on concurrent read-then-update paths (post views,
    last_seen, draft saves). SQLite keeps its own defaults.
    """
    level = os.environ.get('DB_ISOLATION_LEVEL', '').strip()
    if level and level not in SUPPORTED_ISOLATION_LEVELS:
        raise ValueError('Invalid DB_ISOLATION_LEVEL')

    options: dict[str, bool | int | str] = {}
    if make_url(database_url).get_backend_name() in ('mysql', 'mariadb'):
        options['pool_pre_ping'] = True
        options['pool_recycle'] = MYSQL_POOL_RECYCLE_SECONDS
        options['isolation_level'] = level or 'READ COMMITTED'
    elif level:
        options['isolation_level'] = level
    return options


class Config:
    SECRET_KEY = os.environ.get('SECRET_KEY')
    SQLALCHEMY_DATABASE_URI = os.environ.get(
        'DATABASE_URL', f'sqlite:///{basedir / "instance" / "flog.sqlite3"}')
    SQLALCHEMY_ENGINE_OPTIONS = db_engine_options(SQLALCHEMY_DATABASE_URI)
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    MAIL_SERVER = os.environ.get('MAIL_SERVER')
    MAIL_PORT = int(os.environ.get('MAIL_PORT', '465'))
    MAIL_USE_SSL = os.environ.get('MAIL_USE_SSL', 'true').lower() == 'true'
    MAIL_USERNAME = os.environ.get('MAIL_USERNAME')
    MAIL_PASSWORD = os.environ.get('MAIL_PASSWORD')
    MAIL_FROM = os.environ.get('MAIL_FROM', '').strip()
    # Extra addresses the admin mail page may send from (comma separated).
    MAIL_SENDERS = env_list('MAIL_SENDERS')
    # Full-access Resend key: only the admin mail page reads with it (GET requests).
    RESEND_API_KEY = os.environ.get('RESEND_API_KEY', '').strip()
    ADMINS = env_list('ADMIN_EMAILS')
    ADMIN_EMAILS = ADMINS
    LANGUAGES = ['zh']
    POSTS_PER_PAGE = 10
    SEARCH_QUERY_MAX_LENGTH = 200
    POST_VIEW_WINDOW_SECONDS = 24 * 60 * 60
    TRUSTED_PROXY_HOPS = trusted_proxy_hops()
    # Likes one network address (hashed) may leave on a single post.
    LIKES_PER_IP_PER_POST = 3
    # Comments one network address (hashed) may leave, and the quickest a
    # reader could plausibly fill the form in.
    COMMENTS_PER_MINUTE_PER_IP = 3
    COMMENTS_PER_HOUR_PER_IP = 20
    COMMENTS_MIN_FILL_SECONDS = 3
    DISPLAY_TIMEZONE = display_timezone()
    BABEL_DEFAULT_TIMEZONE = DISPLAY_TIMEZONE
    GTM_ID = analytics_id('GTM_ID', r'GTM-[A-Z0-9]{4,20}')
    GA_MEASUREMENT_ID = analytics_id('GA_MEASUREMENT_ID', r'G-[A-Z0-9]{4,20}')
    UMAMI_SCRIPT_URL = analytics_script_url('UMAMI_SCRIPT_URL')
    UMAMI_WEBSITE_ID = analytics_id(
        'UMAMI_WEBSITE_ID', r'[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}')
    UPLOAD_FOLDER = resolve_project_path(os.environ.get(
        'UPLOAD_FOLDER', str(basedir / 'instance' / 'uploads')))
    # The public address of this site, used where a link must leave the
    # current host (the redirect from the old podcast domain).
    SITE_URL = os.environ.get('SITE_URL', '').strip().rstrip('/')
    # A site served over HTTPS keeps its sign-in cookies off plain HTTP.
    SESSION_COOKIE_SECURE = SITE_URL.startswith('https://')
    REMEMBER_COOKIE_SECURE = SESSION_COOKIE_SECURE
    SESSION_COOKIE_SAMESITE = 'Lax'
    REMEMBER_COOKIE_SAMESITE = 'Lax'
    # Hostnames that used to be the podcast's own site; requests to them are
    # redirected to the podcast pages under SITE_URL.
    PODCAST_REDIRECT_HOSTS = frozenset(
        host.lower() for host in env_list('PODCAST_REDIRECT_HOSTS'))
    # Largest episode audio file the admin may upload, in megabytes.
    PODCAST_AUDIO_MAX_MB = int(os.environ.get('PODCAST_AUDIO_MAX_MB', '300'))
    # Live Photo clips are transcoded with ffmpeg; empty means look on PATH.
    FFMPEG = os.environ.get('FFMPEG_PATH')
    # Optional HTTP(S) webhook URL notified when scripts/backup_r2.sh fails.
    BACKUP_ALERT_WEBHOOK = os.environ.get('BACKUP_ALERT_WEBHOOK', '').strip() or None
    # Keep the request guard high enough for camera exports and article
    # screenshots while still bounding multipart requests.
    MAX_CONTENT_LENGTH = 20 * 1024 * 1024
