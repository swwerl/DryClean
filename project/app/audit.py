from flask import request
from flask_login import current_user

from .extensions import db
from .models import AuditLog


def audit(event, user_id=None, details=""):
    """Запись события безопасности. В details нельзя передавать пароли и ПДн."""
    if user_id is None and current_user and current_user.is_authenticated:
        user_id = current_user.id
    db.session.add(AuditLog(event=event, user_id=user_id,
                            ip=request.remote_addr, details=details[:255]))
    db.session.commit()
