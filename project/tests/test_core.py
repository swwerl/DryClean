"""Автономные тесты криптографического ядра: pytest tests/test_core.py"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from datetime import datetime, timezone

from cryptography.fernet import Fernet

from app.crypto import (GENESIS_HASH, blind_index, decrypt_value, encrypt_value,
                        entry_hash, iso, normalize_phone, validate_password, verify_chain)

KEY = Fernet.generate_key()
HKEY = "log-hmac-key"


def test_encrypt_roundtrip_and_not_plain():
    token = encrypt_value("79001234567", KEY)
    assert "79001234567" not in token
    assert decrypt_value(token, KEY) == "79001234567"


def test_encrypt_is_randomized_and_tamper_detected():
    a, b = encrypt_value("x", KEY), encrypt_value("x", KEY)
    assert a != b
    assert decrypt_value(a[:-2] + "AA", KEY) == "[данные недоступны]"


def test_phone_normalization_and_blind_index():
    assert normalize_phone("8 (900) 123-45-67") == "79001234567"
    assert blind_index("79001234567", KEY) == blind_index(normalize_phone("+7 900 123 45 67"), KEY)


def test_password_policy():
    assert validate_password("Abcdefgh12") == []
    assert validate_password("short1A")
    assert validate_password("alllowercase12")
    assert validate_password("A" * 80 + "a1")


def _chain(n):
    rows, prev = [], GENESIS_HASH
    for i in range(1, n + 1):
        f = dict(order_id=i, item_id=None, from_stage=None, to_stage="new", actor_id=1,
                 location="Онлайн", note="", created_at=iso(datetime.now(timezone.utc)))
        h = entry_hash(HKEY, prev, f)
        rows.append(dict(id=i, prev_hash=prev, entry_hash=h, fields=f))
        prev = h
    return rows


def test_chain_ok():
    assert verify_chain(_chain(50), HKEY)[0] is True


def test_chain_detects_modification():
    rows = _chain(50)
    rows[20]["fields"]["location"] = "Подменено"
    ok, _, bad, _ = verify_chain(rows, HKEY)
    assert not ok and bad == 21


def test_chain_detects_deletion_and_wrong_key():
    rows = _chain(50)
    del rows[10]
    assert verify_chain(rows, HKEY)[0] is False
    assert verify_chain(_chain(5), "other-key")[0] is False
