from functools import wraps

from flask import abort, current_app
from flask_login import current_user

from .crypto import blind_index, decrypt_value, encrypt_value


def enc(value):
    return encrypt_value(value, current_app.config["FERNET_KEY"])


def dec(token):
    return decrypt_value(token, current_app.config["FERNET_KEY"])


def bidx(value):
    return blind_index(value, current_app.config["BLIND_INDEX_KEY"])


def roles_required(*roles):
    """Разрешает доступ только перечисленным ролям; отказ фиксируется в аудите."""
    def decorator(view):
        @wraps(view)
        def wrapper(*args, **kwargs):
            if not current_user.is_authenticated:
                return current_app.login_manager.unauthorized()
            if current_user.role not in roles:
                from .audit import audit
                audit("access_denied", details=f"role={current_user.role}")
                abort(403)
            return view(*args, **kwargs)
        return wrapper
    return decorator
