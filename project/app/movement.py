"""Конечный автомат статусов заказа и защищённый журнал перемещения вещей."""
from flask import current_app
from sqlalchemy import text

from .crypto import GENESIS_HASH, entry_hash, iso, verify_chain
from .extensions import db
from .models import MovementLog, utcnow

STAGES = {
    "new": "Заказ оформлен",
    "courier_assigned": "Курьер назначен",
    "picked_up": "Вещи забраны курьером",
    "received": "Принято в приёмный пункт",
    "sorting": "Сортировка и осмотр",
    "spot_removal": "Пятновыведение",
    "cleaning": "Чистка",
    "drying_ironing": "Сушка и глажка",
    "quality_check": "Контроль качества",
    "ready": "Готово к выдаче",
    "out_for_delivery": "Передано курьеру для доставки",
    "delivered": "Выдано клиенту",
    "cancelled": "Заказ отменён",
}

LOCATIONS = {
    "new": "Онлайн", "courier_assigned": "Диспетчерская", "picked_up": "У клиента",
    "received": "Приёмный пункт", "sorting": "Цех: сортировка",
    "spot_removal": "Цех: пятновыведение", "cleaning": "Цех: чистка",
    "drying_ironing": "Цех: сушка и глажка", "quality_check": "Цех: ОТК",
    "ready": "Склад готовых заказов", "out_for_delivery": "В пути к клиенту",
    "delivered": "У клиента", "cancelled": "-",
}

STAFF = {"staff", "admin"}
TRANSITIONS = {
    ("new", "courier_assigned"): STAFF,
    ("new", "received"): STAFF,
    ("new", "cancelled"): {"client"} | STAFF,
    ("courier_assigned", "picked_up"): {"courier"},
    ("courier_assigned", "cancelled"): STAFF,
    ("picked_up", "received"): STAFF,
    ("received", "sorting"): STAFF,
    ("sorting", "spot_removal"): STAFF,
    ("sorting", "cleaning"): STAFF,
    ("spot_removal", "cleaning"): STAFF,
    ("cleaning", "drying_ironing"): STAFF,
    ("drying_ironing", "quality_check"): STAFF,
    ("quality_check", "ready"): STAFF,
    ("quality_check", "cleaning"): STAFF,
    ("ready", "out_for_delivery"): {"courier"},
    ("ready", "delivered"): STAFF,
    ("out_for_delivery", "delivered"): {"courier"},
}


class TransitionError(Exception):
    pass


def _method_ok(order, to):
    if to == "courier_assigned" and not order.courier_id:
        return False
    if to in ("courier_assigned", "out_for_delivery"):
        return order.delivery_method == "courier"
    if (order.status, to) in (("new", "received"), ("ready", "delivered")):
        return order.delivery_method == "self"
    return True


def available_transitions(order, user):
    return [(to, STAGES[to]) for (frm, to), roles in TRANSITIONS.items()
            if frm == order.status and user.role in roles and _method_ok(order, to)]


def fields_of(rec):
    return dict(order_id=rec.order_id, item_id=rec.item_id, from_stage=rec.from_stage,
                to_stage=rec.to_stage, actor_id=rec.actor_id, location=rec.location,
                note=rec.note, created_at=iso(rec.created_at))


def append_movement(order, from_stage, to_stage, actor, location, note=""):
    """Добавляет запись в журнал, продолжая глобальную хеш-цепочку."""
    if db.engine.dialect.name == "postgresql":
        db.session.execute(text("SELECT pg_advisory_xact_lock(7001)"))
    last = db.session.query(MovementLog).order_by(MovementLog.id.desc()).first()
    prev = last.entry_hash if last else GENESIS_HASH
    now = utcnow()
    fields = dict(order_id=order.id, item_id=None, from_stage=from_stage,
                  to_stage=to_stage, actor_id=actor.id if actor else None,
                  location=location, note=note, created_at=iso(now))
    digest = entry_hash(current_app.config["LOG_HMAC_KEY"], prev, fields)
    db.session.add(MovementLog(created_at=now, prev_hash=prev, entry_hash=digest,
                               **{k: v for k, v in fields.items() if k != "created_at"}))


def change_status(order, to, actor, note=""):
    roles = TRANSITIONS.get((order.status, to))
    if roles is None:
        raise TransitionError("Недопустимый переход статуса")
    if actor.role not in roles or not _method_ok(order, to):
        raise TransitionError("Действие не разрешено для вашей роли")
    append_movement(order, order.status, to, actor, LOCATIONS[to], note)
    order.status = to
    order.updated_at = utcnow()


def verify_log():
    """Полная проверка цепочки. Возвращает (ok, проверено, id_нарушения, причина)."""
    query = db.session.query(MovementLog).order_by(MovementLog.id).yield_per(2000)
    rows = ({"id": r.id, "prev_hash": r.prev_hash, "entry_hash": r.entry_hash,
             "fields": fields_of(r)} for r in query)
    return verify_chain(rows, current_app.config["LOG_HMAC_KEY"])


def chain_head():
    last = db.session.query(MovementLog).order_by(MovementLog.id.desc()).first()
    return (last.id, last.entry_hash) if last else (0, GENESIS_HASH)
