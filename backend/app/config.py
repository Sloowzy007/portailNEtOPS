import os

DEFAULT_TIMEZONE = "America/Cayenne"
DEFAULT_CHECK_INTERVAL = 300  # secondes entre deux passes de controles automatiques
DEFAULT_ALERT_AFTER_FAILURES = 2  # echecs consecutifs avant d'ouvrir une alerte
DEFAULT_CHECK_RETENTION_DAYS = 90  # duree de conservation de l'historique des controles (0 : illimitee)
MAX_UPLOAD_BYTES = 2 * 1024 * 1024
MIN_SECRET_KEY_LENGTH = 32
EXAMPLE_VALUE_MARKER = "CHANGE_ME"  # valeurs a remplacer dans .env.example


def env_flag(name):
    """Vrai si la variable d'environnement vaut 1, true, yes ou oui."""
    return os.environ.get(name, "").strip().lower() in {"1", "true", "yes", "oui"}


def secret_key_problem(key, testing=False):
    """Explique pourquoi la SECRET_KEY ne convient pas, ou renvoie None."""
    if not key:
        return "SECRET_KEY manquante : renseigner le fichier .env"
    if EXAMPLE_VALUE_MARKER in key:
        return "SECRET_KEY d'exemple : la remplacer dans .env (openssl rand -hex 32)"
    if not testing and len(key) < MIN_SECRET_KEY_LENGTH:
        return f"SECRET_KEY trop courte : {MIN_SECRET_KEY_LENGTH} caractères minimum (openssl rand -hex 32)"
    return None


class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY")
    SQLALCHEMY_DATABASE_URI = os.environ.get("DATABASE_URL")
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = env_flag("SESSION_COOKIE_SECURE")  # a activer derriere un acces HTTPS
    MAX_CONTENT_LENGTH = MAX_UPLOAD_BYTES
    TIMEZONE = os.environ.get("APP_TIMEZONE") or DEFAULT_TIMEZONE
    CHECK_INTERVAL_SECONDS = int(os.environ.get("CHECK_INTERVAL_SECONDS") or DEFAULT_CHECK_INTERVAL)
    ALERT_AFTER_FAILURES = int(os.environ.get("ALERT_AFTER_FAILURES") or DEFAULT_ALERT_AFTER_FAILURES)
    CHECK_RETENTION_DAYS = int(os.environ.get("CHECK_RETENTION_DAYS") or DEFAULT_CHECK_RETENTION_DAYS)


class TestConfig:
    TESTING = True
    SECRET_KEY = "test"
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    WTF_CSRF_ENABLED = False
    MAX_CONTENT_LENGTH = MAX_UPLOAD_BYTES
    TIMEZONE = DEFAULT_TIMEZONE
    CHECK_INTERVAL_SECONDS = DEFAULT_CHECK_INTERVAL
    ALERT_AFTER_FAILURES = DEFAULT_ALERT_AFTER_FAILURES
    CHECK_RETENTION_DAYS = DEFAULT_CHECK_RETENTION_DAYS
