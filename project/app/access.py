"""Проверка домена и одноразовые резервные коды."""
import hashlib
import hmac
import re
import secrets

from email_validator import validate_email, EmailNotValidError
from flask import current_app
from .extensions import db
from .models import utcnow, UTCDateTime


class Recovery(db.Model):
    __tablename__ = "recovery_codes"
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), primary_key=True)
    digest = db.Column(db.String(64), nullable=False)
    created = db.Column(UTCDateTime(), default=utcnow, nullable=False)


def digest(context, value):
    key = current_app.secret_key.encode()
    return hmac.new(key, (context + "|" + value).encode(), hashlib.sha256).hexdigest()


def issue(user):
    value = secrets.token_hex(16).upper()
    db.session.merge(Recovery(user_id=user.id, digest=digest(f"backup:{user.id}", value),
                              created=utcnow()))
    return "-".join(value[i:i+4] for i in range(0, 32, 4))


def consume(user, raw):
    value = re.sub(r"[-\s]", "", raw).upper()
    if not re.fullmatch("[0-9A-F]{32}", value):
        return False
    return Recovery.query.filter_by(user_id=user.id, digest=digest(
        f"backup:{user.id}", value)).delete(synchronize_session=False) == 1


def address(raw):
    try:
        return validate_email(raw.strip(), check_deliverability=False,
                              allow_smtputf8=False).ascii_email.lower()
    except EmailNotValidError:
        return None


def has_mx(email):
    """True for an explicit non-null MX, False for a negative answer, None on failure."""
    import json
    import http.client
    from urllib.parse import urlencode
    from urllib.request import urlopen
    domain = email.rsplit("@", 1)[1]
    query = urlencode({"name": domain, "type": "MX", "edns_client_subnet": "0.0.0.0/0"})
    try:
        with urlopen("https://dns.google/resolve?" + query, timeout=5) as reply:
            data = json.loads(reply.read(65536))
        if data.get("TC"):
            return None
        if data.get("Status") == 3:
            return False
        if data.get("Status") != 0:
            return None
        for record in data.get("Answer", []):
            if record.get("type") == 15:
                priority, exchange = record["data"].split()
                if priority.isdigit() and exchange.rstrip("."):
                    return True
        return False
    except (OSError, ValueError, KeyError, TypeError, AttributeError, http.client.HTTPException):
        return None
