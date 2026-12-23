from decimal import Decimal

from flask import (Blueprint, abort, flash, redirect, render_template,
                   request, url_for)
from flask_login import current_user
from flask_wtf import FlaskForm
from wtforms import SelectField, StringField, TextAreaField
from wtforms.validators import DataRequired, Length

from .audit import audit
from .extensions import db
from .models import Order, OrderItem, Service, User, UserSession, new_tag, utcnow
from .movement import (STAGES, TransitionError, append_movement,
                       available_transitions, change_status)
from .security import roles_required

bp = Blueprint("main", __name__)
ALL_ROLES = ("client", "staff", "courier", "admin")


class OrderForm(FlaskForm):
    pickup_address = StringField("Адрес забора", validators=[Length(max=200)])
    delivery_method = SelectField("Способ получения",
                                  choices=[("courier", "Курьер (забор и доставка)"),
                                           ("self", "Сдам и заберу сам")])
    comment = TextAreaField("Комментарий", validators=[Length(max=500)])


@bp.route("/")
def index():
    return redirect(url_for("main.catalog"))


@bp.route("/catalog")
def catalog():
    category = request.args.get("category", "")
    query = Service.query.filter_by(active=True)
    if category:
        query = query.filter_by(category=category)
    services = query.order_by(Service.category, Service.name).all()
    categories = [c for (c,) in db.session.query(Service.category).filter(Service.active.is_(True))
                  .distinct().order_by(Service.category)]
    return render_template("catalog.html", services=services,
                           categories=categories, current=category)


@bp.route("/cabinet")
@roles_required(*ALL_ROLES)
def cabinet():
    sessions = (UserSession.query.filter_by(user_id=current_user.id, revoked=False)
                .filter(UserSession.expires_at > utcnow())
                .order_by(UserSession.created_at.desc()).all())
    return render_template("cabinet.html", sessions=sessions)


def load_order_for_user(order_id):
    """Объектная авторизация: защита от подмены идентификатора в URL (IDOR)."""
    order = db.get_or_404(Order, order_id)
    u = current_user
    allowed = (u.role in ("staff", "admin")
               or (u.role == "client" and order.client_id == u.id)
               or (u.role == "courier" and order.courier_id == u.id))
    if not allowed:
        audit("idor_attempt", details=f"order_id={order_id}")
        abort(404)
    return order


@bp.route("/orders")
@roles_required(*ALL_ROLES)
def orders():
    page = request.args.get("page", 1, type=int)
    status = request.args.get("status", "")
    query = Order.query
    if current_user.role == "client":
        query = query.filter_by(client_id=current_user.id)
    elif current_user.role == "courier":
        query = query.filter_by(courier_id=current_user.id)
    if status in STAGES:
        query = query.filter_by(status=status)
    pagination = query.order_by(Order.id.desc()).paginate(page=page, per_page=20,
                                                          error_out=False)
    return render_template("orders.html", pagination=pagination, stages=STAGES,
                           status=status)


@bp.route("/orders/new", methods=["GET", "POST"])
@roles_required("client")
def order_new():
    form = OrderForm()
    services = Service.query.filter_by(active=True).order_by(Service.category, Service.name).all()
    if form.validate_on_submit():
        ids, names = request.form.getlist("service_id"), request.form.getlist("item_name")
        pairs = [(i, n.strip()[:120]) for i, n in zip(ids, names) if n.strip()][:10]
        try:
            wanted = {int(i) for i, _ in pairs}
        except ValueError:
            abort(400)
        found = {s.id: s for s in Service.query.filter(
            Service.id.in_(wanted), Service.active.is_(True))}
        courier = form.delivery_method.data == "courier"
        if not pairs or any(int(i) not in found for i, _ in pairs):
            flash("Добавьте хотя бы одну вещь и выберите услугу из каталога.")
        elif courier and not (form.pickup_address.data or "").strip():
            flash("Для вызова курьера укажите адрес.")
        else:
            order = Order(client_id=current_user.id, status="new",
                          delivery_method=form.delivery_method.data,
                          comment=form.comment.data.strip(), total=Decimal("0"))
            order.set_pickup_address((form.pickup_address.data or "").strip())
            db.session.add(order)
            db.session.flush()
            for i, name in pairs:               # цена берётся из БД, а не из формы
                svc = found[int(i)]
                db.session.add(OrderItem(order_id=order.id, service_id=svc.id,
                                         item_name=name, price=svc.price,
                                         tag_code=new_tag()))
                order.total += svc.price
            append_movement(order, None, "new", current_user, "Онлайн",
                            "Оформление заказа клиентом")
            db.session.commit()
            audit("order_created", details=f"order_id={order.id}")
            return redirect(url_for("main.order_detail", order_id=order.id))
    elif request.method == "GET":
        form.pickup_address.data = current_user.address or ""
    return render_template("order_new.html", form=form, services=services)


@bp.route("/orders/<int:order_id>")
@roles_required(*ALL_ROLES)
def order_detail(order_id):
    order = load_order_for_user(order_id)
    couriers = []
    if (current_user.role in ("staff", "admin") and order.status not in ("delivered", "cancelled")
            and order.delivery_method == "courier"):
        couriers = User.query.filter_by(role="courier", active=True).filter(User.id != order.courier_id).order_by(User.full_name).all()
    return render_template("order_detail.html", order=order, stages=STAGES,
                           transitions=available_transitions(order, current_user),
                           couriers=couriers)


@bp.post("/orders/<int:order_id>/status")
@roles_required(*ALL_ROLES)
def order_status(order_id):
    order = load_order_for_user(order_id)
    to = request.form.get("to_stage", "")
    note = request.form.get("note", "").strip()[:255]
    try:
        change_status(order, to, current_user, note)
        db.session.commit()
        flash("Статус обновлён.")
    except TransitionError as exc:
        db.session.rollback()
        audit("transition_denied", details=f"order_id={order_id};to={to[:24]}")
        flash(str(exc))
    return redirect(url_for("main.order_detail", order_id=order_id))


@bp.post("/orders/<int:order_id>/assign")
@roles_required("staff", "admin")
def order_assign(order_id):
    order = load_order_for_user(order_id)
    courier = User.query.filter_by(id=request.form.get("courier_id", type=int),
                                   role="courier", active=True).first()
    if courier is None:
        abort(400)
    if order.delivery_method != "courier" or order.status in ("cancelled", "delivered"):
        abort(400)
    if order.courier_id == courier.id:
        abort(400)
    if order.status != "new":
        old = order.courier
        note = f"Смена курьера — {old.full_name if old else 'не назначен'} → {courier.full_name}"
        append_movement(order, order.status, order.status, current_user, "Диспетчерская", note[:255])
        order.courier = courier
        order.updated_at = utcnow()
        audit("courier_changed", details=f"order={order.id} old={old.id if old else 0} new={courier.id}")
        flash("Курьер изменён. Этап заказа сохранён.")
        return redirect(url_for("main.order_detail", order_id=order_id))
    try:
        order.courier_id = courier.id
        change_status(order, "courier_assigned", current_user, f"Курьер: {courier.full_name}")
        db.session.commit()
        flash("Курьер назначен.")
    except TransitionError as exc:
        db.session.rollback()
        flash(str(exc))
    return redirect(url_for("main.order_detail", order_id=order_id))


