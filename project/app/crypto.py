"""Чистые криптографические функции (без зависимости от Flask)."""
import hashlib
import hmac
import json
import re
from datetime import timezone

from cryptography.fernet import Fernet, InvalidToken

GENESIS_HASH = "0" * 64
_COMMON_PASSWORDS = {"password", "qwerty123", "1234567890", "admin12345", "password123"}


def _b(key):
    return key.encode("utf-8") if isinstance(key, str) else key


def encrypt_value(plain, key):
    """Шифрует строку (Fernet: AES-128-CBC + HMAC-SHA256)."""
    if plain is None:
        return None
    return Fernet(key).encrypt(plain.encode("utf-8")).decode("ascii")


def decrypt_value(token, key):
    if token is None:
        return None
    try:
        return Fernet(key).decrypt(token.encode("ascii")).decode("utf-8")
    except InvalidToken:
        return "[данные недоступны]"


def normalize_phone(raw):
    digits = re.sub(r"\D", "", raw or "")
    if len(digits) == 11 and digits.startswith("8"):
        digits = "7" + digits[1:]
    return digits


def blind_index(value, key):
    """Детерминированный HMAC для поиска по зашифрованному полю."""
    return hmac.new(_b(key), value.encode("utf-8"), hashlib.sha256).hexdigest()


def iso(dt):
    return dt.astimezone(timezone.utc).isoformat(timespec="microseconds")


def entry_hash(key, prev_hash, fields):
    """HMAC-SHA256 записи журнала, привязанный к хешу предыдущей записи."""
    canon = json.dumps(fields, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    msg = f"{prev_hash}|{canon}".encode("utf-8")
    return hmac.new(_b(key), msg, hashlib.sha256).hexdigest()


def verify_chain(rows, key):
    """Проверка цепочки. rows - итератор словарей id/prev_hash/entry_hash/fields.
    Возвращает (целостна, проверено, id_первой_нарушенной, причина)."""
    prev, n = GENESIS_HASH, 0
    for row in rows:
        n += 1
        if row["prev_hash"] != prev:
            return False, n, row["id"], "разрыв цепочки (prev_hash)"
        expected = entry_hash(key, prev, row["fields"])
        if not hmac.compare_digest(expected, row["entry_hash"]):
            return False, n, row["id"], "запись изменена (entry_hash)"
        prev = row["entry_hash"]
    return True, n, None, ""


def validate_password(pw):
    errors = []
    if len(pw) < 10:
        errors.append("Пароль должен содержать не менее 10 символов.")
    if len(pw.encode("utf-8")) > 72:
        errors.append("Пароль слишком длинный (не более 72 байт).")
    if not re.search(r"[a-zа-я]", pw) or not re.search(r"[A-ZА-Я]", pw):
        errors.append("Нужны строчные и заглавные буквы.")
    if not re.search(r"\d", pw):
        errors.append("Нужна хотя бы одна цифра.")
    if pw.lower() in _COMMON_PASSWORDS:
        errors.append("Пароль слишком распространён.")
    return errors
