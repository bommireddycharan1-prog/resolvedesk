"""Application configuration classes driven by environment variables."""

import os
from urllib.parse import quote_plus
from datetime import timedelta
from dotenv import load_dotenv

load_dotenv(override=True)


def _build_mysql_uri() -> str:
    """Build a PyMySQL SQLAlchemy URI from DATABASE_URL or individual env vars."""
    explicit_url = (os.getenv("DATABASE_URL") or "").strip()
    if explicit_url:
        if explicit_url.startswith("mysql://"):
            explicit_url = "mysql+pymysql://" + explicit_url[len("mysql://"):]
        return explicit_url

    user = os.getenv("MYSQL_USER", "root")
    password = quote_plus(os.getenv("MYSQL_PASSWORD", ""))
    host = os.getenv("MYSQL_HOST", "127.0.0.1")
    port = os.getenv("MYSQL_PORT", "3306")
    database = os.getenv("MYSQL_DATABASE", "complaint_management")
    return f"mysql+pymysql://{user}:{password}@{host}:{port}/{database}?charset=utf8mb4"


class BaseConfig:
    SECRET_KEY = os.getenv("SECRET_KEY", "dev-insecure-fallback-change-in-env")
    SQLALCHEMY_DATABASE_URI = _build_mysql_uri()
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {
        "pool_pre_ping": True,
        "pool_recycle": 280,
    }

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
    OTP_MAX_REQUESTS_PER_IP = int(os.getenv("OTP_MAX_REQUESTS_PER_IP", "15"))
    PENDING_REGISTRATION_HOURS = int(os.getenv("PENDING_REGISTRATION_HOURS", "24"))
    RESET_TOKEN_EXPIRY_MINUTES = int(os.getenv("RESET_TOKEN_EXPIRY_MINUTES", "10"))

    # Transactional Email Delivery (Resend API)
    RESEND_API_KEY = os.getenv("RESEND_API_KEY", "").strip()
    RESEND_API_URL = os.getenv("RESEND_API_URL", "https://api.resend.com/emails").strip()
    MAIL_FROM = os.getenv("MAIL_FROM", "").strip()
    SUPPORT_EMAIL = os.getenv("SUPPORT_EMAIL", "").strip()
    MAIL_TIMEOUT_SECONDS = int(os.getenv("MAIL_TIMEOUT_SECONDS", "15"))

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
    SQLALCHEMY_DATABASE_URI = os.getenv("TEST_DATABASE_URL", "sqlite:///:memory:")
    SQLALCHEMY_ENGINE_OPTIONS = {}


CONFIG_MAP = {
    "development": DevelopmentConfig,
    "production": ProductionConfig,
    "testing": TestingConfig,
}
