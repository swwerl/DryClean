import os
from datetime import timedelta

from dotenv import load_dotenv

load_dotenv()


def _required(name):
    value = os.environ.get(name)
    if not value:
        raise RuntimeError(f"Не задана переменная окружения {name}")
    return value


class Config:
    SECRET_KEY = _required("SECRET_KEY")
    SQLALCHEMY_DATABASE_URI = _required("DATABASE_URL")
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    FERNET_KEY = _required("FERNET_KEY")            # шифрование ПДн
    BLIND_INDEX_KEY = _required("BLIND_INDEX_KEY")  # поиск по телефону
    LOG_HMAC_KEY = _required("LOG_HMAC_KEY")        # цепочка журнала

    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SECURE = os.environ.get("COOKIE_SECURE", "1") == "1"
    SESSION_COOKIE_SAMESITE = "Lax"
    PERMANENT_SESSION_LIFETIME = timedelta(minutes=30)
    SESSION_ABSOLUTE_LIFETIME = timedelta(hours=8)

    WTF_CSRF_TIME_LIMIT = 3600
    BCRYPT_LOG_ROUNDS = 12
    MAX_FAILED_LOGINS = 5
    LOCKOUT_MINUTES = 15
    MAX_CONTENT_LENGTH = 64 * 1024
