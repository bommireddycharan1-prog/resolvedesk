"""Application configuration classes driven by environment variables."""

import os
from urllib.parse import quote_plus
from datetime import timedelta
from dotenv import load_dotenv

load_dotenv(override=True)


def _build_mysql_uri() -> str:
    """Build a PyMySQL SQLAlchemy URI from DATABASE_URL, TIDB_*, or MYSQL_* vars."""
    explicit_url = (os.getenv("DATABASE_URL") or "").strip()
    if explicit_url:
        if explicit_url.startswith("mysql://"):
            explicit_url = "mysql+pymysql://" + explicit_url[len("mysql://"):]
        return explicit_url

    tidb_host = (os.getenv("TIDB_HOST") or "").strip()
    if tidb_host:
        user = quote_plus((os.getenv("TIDB_USER") or "").strip())
        password = quote_plus((os.getenv("TIDB_PASSWORD") or "").strip())
        port = (os.getenv("TIDB_PORT") or "4000").strip()
        database = (os.getenv("TIDB_DATABASE") or "resolvedesk").strip()
        return f"mysql+pymysql://{user}:{password}@{tidb_host}:{port}/{database}?charset=utf8mb4"

    user = os.getenv("MYSQL_USER", "root")
    password = quote_plus(os.getenv("MYSQL_PASSWORD", ""))
    host = os.getenv("MYSQL_HOST", "127.0.0.1")
    port = os.getenv("MYSQL_PORT", "3306")
    database = os.getenv("MYSQL_DATABASE", "complaint_management")
    return f"mysql+pymysql://{user}:{password}@{host}:{port}/{database}?charset=utf8mb4"


def _build_engine_options() -> dict:
    """Build SQLAlchemy engine options with automatic TLS for TiDB Cloud MySQL."""
    opts: dict = {"pool_pre_ping": True, "pool_recycle": 280}
    uri = (os.getenv("DATABASE_URL") or "").strip().lower()
    tidb_host = (os.getenv("TIDB_HOST") or "").strip()
    tidb_ssl = (os.getenv("TIDB_ENABLE_SSL") or "").strip().lower() in ("1", "true", "yes")
    ssl_flag = (os.getenv("MYSQL_SSL") or "").strip().lower() in ("1", "true", "yes")
    if tidb_ssl or ssl_flag or tidb_host or "tidbcloud.com" in uri or "ssl=true" in uri:
        try:
            import certifi
            opts["connect_args"] = {"ssl": {"ca": certifi.where()}}
        except ImportError:
            opts["connect_args"] = {"ssl": {}}
    return opts


class BaseConfig:
    SECRET_KEY = os.getenv("SECRET_KEY", "dev-insecure-fallback-change-in-env")
    SQLALCHEMY_DATABASE_URI = _build_mysql_uri()
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = _build_engine_options()

    # Session & CSRF security
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = os.getenv("SESSION_COOKIE_SECURE", "false").lower() == "true"
    REMEMBER_COOKIE_HTTPONLY = True
    REMEMBER_COOKIE_SAMESITE = "Lax"
    PERMANENT_SESSION_LIFETIME = timedelta(hours=8)
    WTF_CSRF_ENABLED = True
    WTF_CSRF_TIME_LIMIT = 3600

    # College email restriction & OTP security policy
    ALLOWED_EMAIL_DOMAIN = os.getenv("ALLOWED_EMAIL_DOMAIN", "sasi.ac.in").strip().lower().lstrip("@")
    OTP_EXPIRY_MINUTES = int(os.getenv("OTP_EXPIRY_MINUTES", "5"))
    OTP_MAX_ATTEMPTS = int(os.getenv("OTP_MAX_ATTEMPTS", "5"))
    OTP_RESEND_COOLDOWN_SECONDS = int(os.getenv("OTP_RESEND_COOLDOWN_SECONDS", "60"))
    OTP_RATE_LIMIT_WINDOW_MINUTES = int(os.getenv("OTP_RATE_LIMIT_WINDOW_MINUTES", "15"))
    OTP_MAX_REQUESTS_PER_EMAIL = int(os.getenv("OTP_MAX_REQUESTS_PER_EMAIL", "5"))
    OTP_MAX_REQUESTS_PER_IP = int(os.getenv("OTP_MAX_REQUESTS_PER_IP", "60"))
    PENDING_REGISTRATION_HOURS = int(os.getenv("PENDING_REGISTRATION_HOURS", "24"))
    RESET_TOKEN_EXPIRY_MINUTES = int(os.getenv("RESET_TOKEN_EXPIRY_MINUTES", "10"))

    # Transactional Email Delivery (Resend API)
    RESEND_API_KEY = os.getenv("RESEND_API_KEY", "").strip()
    RESEND_API_URL = os.getenv("RESEND_API_URL", "https://api.resend.com/emails").strip()
    MAIL_FROM = os.getenv("MAIL_FROM", "").strip()
    SUPPORT_EMAIL = os.getenv("SUPPORT_EMAIL", "").strip()
    MAIL_TIMEOUT_SECONDS = int(os.getenv("MAIL_TIMEOUT_SECONDS", "15"))

    # Object Storage (Backblaze B2 S3-compatible; supports RESOLVEDESK_OBJECT_STORAGE_* or B2_*)
    B2_ENDPOINT = (
        os.getenv("RESOLVEDESK_OBJECT_STORAGE_ENDPOINT") or os.getenv("B2_ENDPOINT") or ""
    ).strip()
    B2_REGION = (
        os.getenv("RESOLVEDESK_OBJECT_STORAGE_REGION") or os.getenv("B2_REGION") or ""
    ).strip()
    B2_KEY_ID = (
        os.getenv("RESOLVEDESK_OBJECT_STORAGE_ACCESS_KEY_ID") or os.getenv("B2_KEY_ID") or ""
    ).strip()
    B2_APPLICATION_KEY = (
        os.getenv("RESOLVEDESK_OBJECT_STORAGE_SECRET_ACCESS_KEY")
        or os.getenv("B2_APPLICATION_KEY")
        or ""
    ).strip()
    B2_BUCKET_NAME = (
        os.getenv("RESOLVEDESK_OBJECT_STORAGE_BUCKET") or os.getenv("B2_BUCKET_NAME") or ""
    ).strip()
    LOCAL_UPLOAD_DIR = os.getenv("LOCAL_UPLOAD_DIR", "").strip()

    # Pagination & SLA / Rate limiting
    ITEMS_PER_PAGE = int(os.getenv("ITEMS_PER_PAGE", "10"))
    SLA_PENDING_HOURS = int(os.getenv("SLA_PENDING_HOURS", "48"))
    SLA_PROGRESS_HOURS = int(os.getenv("SLA_PROGRESS_HOURS", "120"))
    RATE_LIMIT_ENABLED = os.getenv("RATE_LIMIT_ENABLED", "true").lower() == "true"


class DevelopmentConfig(BaseConfig):
    DEBUG = True


class ProductionConfig(BaseConfig):
    DEBUG = False
    SESSION_COOKIE_SECURE = os.getenv("SESSION_COOKIE_SECURE", "true").lower() == "true"


class TestingConfig(BaseConfig):
    TESTING = True
    WTF_CSRF_ENABLED = False
    RATE_LIMIT_ENABLED = False
    B2_ENDPOINT = ""
    B2_REGION = ""
    B2_KEY_ID = ""
    B2_APPLICATION_KEY = ""
    B2_BUCKET_NAME = ""
    RESEND_API_KEY = ""
    SQLALCHEMY_DATABASE_URI = os.getenv("TEST_DATABASE_URL", "sqlite:///:memory:")
    SQLALCHEMY_ENGINE_OPTIONS = {}


CONFIG_MAP = {
    "development": DevelopmentConfig,
    "production": ProductionConfig,
    "testing": TestingConfig,
}
