import re
from flask import abort, flash, redirect, render_template, request, url_for
from sqlalchemy import func, or_
from .admin import bp
from .audit import audit
from .extensions import db
from .models import User, UserSession, Order, Service
from .movement import STAGES
from .security import roles_required

ROLES = dict(admin='Администратор', staff='Сотрудник', courier='Курьер', client='Клиент')
FINAL = ('delivered', 'cancelled')


@bp.get('/', strict_slashes=False)
@roles_required('admin')
def dashboard():
    counts = dict(db.session.query(Order.status, func.count(Order.id)).group_by(Order.status).all())
    return render_template('dashboard.html', counts=counts, stages=STAGES,
        pending=sum(v for k,v in counts.items() if k not in FINAL),
        users=User.query.filter_by(active=True).count(),
        services=Service.query.filter_by(active=True).count(),
        latest=Order.query.order_by(Order.id.desc()).limit(7).all())


@bp.get('/users')
@roles_required('admin')
def users():
    q = request.args.get('q', '').strip()[:120]
    role = request.args.get('role', '')
    query = User.query
    if role in ROLES:
        query = query.filter_by(role=role)
    if q:
        if db.engine.dialect.name == 'sqlite':
            db.session.connection().connection.driver_connection.create_function(
                'dc_fold', 1, lambda s: s.casefold() if s else '')
            match = func.dc_fold(User.full_name).contains(q.casefold(), autoescape=True)
        else:
            match = User.full_name.icontains(q, autoescape=True)
        query = query.filter(or_(match, User.email.icontains(q, autoescape=True)))
    page = query.order_by(User.id).paginate(per_page=15, error_out=False)
    return render_template('manage_users.html', page=page, roles=ROLES, q=q, role=role)


@bp.post('/users/<int:uid>')
@roles_required('admin')
def update_user(uid):
    u = db.get_or_404(User, uid)
    if u.role == 'admin':
        abort(403)
    action = request.form.get('action')
    new_role = request.form.get('new_role')
    if action not in ('role','disable','enable','unlock','revoke'):
        abort(400)
    if action == 'role' and new_role not in ('client','courier','staff'):
        abort(400)
    back = url_for('admin.users', q=request.form.get('q','')[:120],
                   role=request.form.get('role','')[:16], page=request.form.get('page',1,type=int))
    if u.role == 'courier' and (action == 'disable' or (action == 'role' and new_role != u.role)):
        if Order.query.filter(Order.courier_id == uid, Order.status.notin_(FINAL)).first():
            flash('У курьера есть незавершённые заказы. Сначала завершите их.')
            return redirect(back)
    old = u.role
    if action == 'role':
        if new_role == old:
            flash('Роль не изменилась.')
            return redirect(back)
        u.role = new_role
    elif action in ('enable','disable'):
        u.active = action == 'enable'
    if action in ('unlock','enable'):
        u.failed_attempts, u.locked_until = 0, None
    if action in ('role','disable','revoke'):
        UserSession.query.filter_by(user_id=uid, revoked=False).update({'revoked':True})
    audit('admin_user_'+action, details=f'uid={uid};role={old}->{u.role}')
    flash({'role':'Роль изменена. Для продолжения потребуется новый вход.',
           'enable':'Доступ восстановлен.', 'disable':'Доступ закрыт, сеансы завершены.',
           'unlock':'Временная блокировка снята.', 'revoke':'Сеансы завершены.'}[action])
    return redirect(back)


@bp.get('/services')
@roles_required('admin')
def services():
    return render_template('manage_services.html',
        items=Service.query.order_by(Service.active.desc(),Service.category,Service.name).all())


@bp.route('/services/new', methods=['GET','POST'])
@bp.route('/services/<int:sid>', methods=['GET','POST'])
@roles_required('admin')
def service_form(sid=None):
    item = db.get_or_404(Service, sid) if sid is not None else None
    if request.method == 'POST':
        name, category, desc, price, days = (request.form.get(k,'').strip()
            for k in ('name','category','description','price','days'))
        if not (1 <= len(name) <= 120 and 1 <= len(category) <= 40 and len(desc) <= 300):
            flash('Укажите название и категорию. Описание — до 300 символов.')
        elif not re.fullmatch('[1-9][0-9]{0,7}',price):
            flash('Укажите цену в целых рублях от 1 до 99 999 999.')
        elif not re.fullmatch('[0-9]{1,3}',days) or not 1 <= int(days) <= 365:
            flash('Срок должен быть от 1 до 365 дней.')
        elif Service.query.filter(Service.category==category, Service.name==name,
                                  Service.id != sid).first():
            flash('В этой категории уже есть услуга с таким названием.')
        else:
            item = item or Service()
            item.name, item.category, item.description = name, category, desc
            item.price, item.days = int(price), int(days)
            db.session.add(item)
            db.session.flush()
            audit('service_updated' if sid else 'service_created', details=f'id={item.id};price={price};days={days}')
            flash('Услуга сохранена.')
            return redirect(url_for('admin.services'))
    return render_template('service_form.html', item=item)


@bp.post('/services/<int:sid>/visibility')
@roles_required('admin')
def visibility(sid):
    item = db.get_or_404(Service, sid)
    value = request.form.get('active')
    if value not in ('0','1'):
        abort(400)
    item.active = value == '1'
    audit('service_visibility', details=f'id={sid};active={value}')
    flash('Услуга возвращена в каталог.' if item.active else 'Услуга скрыта из каталога.')
    return redirect(url_for('admin.services'))

