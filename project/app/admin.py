from flask import Blueprint, render_template

from .audit import audit
from .models import AuditLog, MovementLog
from .movement import chain_head, verify_log, STAGES
from .security import roles_required
from .extensions import db

bp = Blueprint("admin", __name__, url_prefix="/admin")


@bp.route("/audit")
@roles_required("admin")
def audit_view():
    events = AuditLog.query.order_by(AuditLog.id.desc()).limit(200).all()
    return render_template("admin_audit.html", events=events)


@bp.route("/movement")
@roles_required("admin")
def movement_view():
    ok, checked, bad_id, reason = verify_log()
    head_id, head_hash = chain_head()
    audit("movement_verified", details=f"ok={ok};checked={checked}")
    last = db.session.query(MovementLog).order_by(MovementLog.id.desc()).limit(50).all()
    return render_template("admin_movement.html", stages=STAGES, ok=ok, checked=checked, bad_id=bad_id,
                           reason=reason, head_id=head_id, head_hash=head_hash, last=last)
from flask import request

@bp.route('/report')
@roles_required('admin')
def report():
    from .models import Order
    from .movement import STAGES
    from sqlalchemy import func
    q = db.session.query(Order.status,func.count(Order.id),func.sum(Order.total))
    if request.args.get('sample') == '1':
        q = q.filter(Order.id <= 5000)
    rows = q.group_by(Order.status).order_by(func.count(Order.id).desc()).all()
    return render_template('report.html',rows=rows, stages=STAGES, total=sum(r[1] for r in rows))


