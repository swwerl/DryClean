"""Наполнение БД тестовыми данными: 5000 заказов с корректной хеш-цепочкой журнала.
Запуск: python seed.py"""
import random
import secrets
from datetime import timedelta
from decimal import Decimal

from sqlalchemy import text

from app import create_app
from app.crypto import GENESIS_HASH, entry_hash, iso
from app.extensions import db
from app.models import MovementLog, Order, OrderItem, Service, User, new_tag, utcnow
from app.movement import LOCATIONS

random.seed(2026)
N_ORDERS, N_CLIENTS = 5000, 300

SERVICES = [
    ("Верхняя одежда", "Пальто шерстяное", 1500, 4), ("Верхняя одежда", "Куртка пуховая", 1800, 5),
    ("Верхняя одежда", "Дублёнка", 3500, 7), ("Верхняя одежда", "Плащ", 1300, 4),
    ("Костюмы и платья", "Костюм мужской (двойка)", 1400, 3), ("Костюмы и платья", "Платье вечернее", 1600, 4),
    ("Костюмы и платья", "Платье повседневное", 900, 3), ("Костюмы и платья", "Юбка", 600, 3),
    ("Костюмы и платья", "Брюки", 550, 2), ("Костюмы и платья", "Пиджак", 800, 3),
    ("Трикотаж", "Свитер", 650, 3), ("Трикотаж", "Кардиган", 700, 3),
    ("Трикотаж", "Джемпер", 600, 3), ("Домашний текстиль", "Штора (за м²)", 350, 5),
    ("Домашний текстиль", "Покрывало", 1100, 4), ("Домашний текстиль", "Одеяло", 1500, 5),
    ("Домашний текстиль", "Подушка", 700, 4), ("Домашний текстиль", "Ковёр (за м²)", 450, 7),
    ("Кожа и мех", "Куртка кожаная", 3000, 7), ("Кожа и мех", "Шуба", 6500, 10),
    ("Кожа и мех", "Жилет меховой", 3200, 8), ("Обувь и аксессуары", "Ботинки", 900, 3),
    ("Обувь и аксессуары", "Сумка кожаная", 1200, 4), ("Обувь и аксессуары", "Шарф", 400, 2),
]
ITEMS = ["пальто", "куртка", "платье", "костюм", "свитер", "брюки", "штора", "одеяло", "ботинки", "плащ"]
STREETS = ["Ленина", "Мира", "Победы", "Гагарина", "Советская", "Садовая", "Парковая", "Кирова"]
PATH_COURIER = ["new", "courier_assigned", "picked_up", "received", "sorting", "spot_removal",
                "cleaning", "drying_ironing", "quality_check", "ready", "out_for_delivery", "delivered"]
PATH_SELF = ["new", "received", "sorting", "spot_removal", "cleaning", "drying_ironing",
             "quality_check", "ready", "delivered"]
COURIER_STAGES = {"picked_up", "out_for_delivery", "delivered"}


def main(demo_password=None):
    app = create_app()
    with app.app_context():
        db.create_all()
        demo_password = demo_password or "Demo" + secrets.token_urlsafe(8) + "1"
        pw = User(email="x@x", full_name="x", role="client")
        pw.set_password(demo_password)
        shared_hash = pw.password_hash       # один хеш для всех демо-клиентов (ускорение)

        def mk(email, name, role, phone):
            u = User(email=email, full_name=name, role=role, password_hash=shared_hash)
            u.set_phone(phone)
            u.set_address(f"г. Курск, ул. {random.choice(STREETS)}, д. {random.randint(1, 90)}")
            return u

        staff = [mk(f"staff{i}@demo.local", f"Сотрудник {i}", "staff", f"7900100{i:04d}") for i in range(1, 4)]
        couriers = [mk(f"courier{i}@demo.local", f"Курьер {i}", "courier", f"7900200{i:04d}") for i in range(1, 6)]
        admin = mk("admin@demo.local", "Администратор", "admin", "79003000001")
        clients = [mk(f"client{i}@demo.local", f"Клиент {i}", "client", f"79{random.randint(10**8, 10**9 - 1)}")
                   for i in range(1, N_CLIENTS + 1)]
        services = [Service(category=c, name=n, price=Decimal(p), days=d,
                            description=f"{n}: профессиональная чистка") for c, n, p, d in SERVICES]
        db.session.add_all(staff + couriers + [admin] + clients + services)
        db.session.flush()

        now, events, orders = utcnow(), [], []
        for _ in range(N_ORDERS):
            created = now - timedelta(minutes=random.randint(60, 60 * 24 * 365))
            client, method = random.choice(clients), random.choice(["courier", "courier", "self"])
            path = PATH_COURIER if method == "courier" else PATH_SELF
            age_days = (now - created).days
            if random.random() < 0.04:
                steps = ["new", "cancelled"]
            elif age_days > 20:
                steps = path
            else:
                steps = path[:random.randint(1, len(path))]
            o = Order(client_id=client.id, delivery_method=method, status=steps[-1],
                      courier_id=random.choice(couriers).id if "courier_assigned" in steps else None,
                      comment="", total=Decimal(0), created_at=created, updated_at=created)
            o.set_pickup_address(client.address)
            orders.append((o, steps, client))
        db.session.add_all([o for o, _, _ in orders])
        db.session.flush()

        for o, steps, client in orders:
            for _ in range(random.randint(1, 4)):
                s = random.choice(services)
                db.session.add(OrderItem(order_id=o.id, service_id=s.id, item_name=s.name,
                                         price=s.price, tag_code=new_tag()))
                o.total += s.price
            t, prev_stage = o.created_at, None
            for stage in steps:
                t = min(t + timedelta(minutes=random.randint(30, 60 * 18)), now)
                if stage in COURIER_STAGES and o.delivery_method == "courier":
                    actor = db.session.get(User, o.courier_id)
                elif stage in ("new", "cancelled"):
                    actor = client
                else:
                    actor = random.choice(staff)
                events.append(dict(order_id=o.id, item_id=None, from_stage=prev_stage, to_stage=stage,
                                   actor_id=actor.id, location=LOCATIONS[stage], note="", created_at=t))
                prev_stage = stage
            o.updated_at = t
        db.session.flush()

        events.sort(key=lambda e: (e["created_at"], e["order_id"]))
        key, prev, rows = app.config["LOG_HMAC_KEY"], GENESIS_HASH, []
        for n, e in enumerate(events, start=1):
            fields = {**e, "created_at": iso(e["created_at"])}
            digest = entry_hash(key, prev, fields)
            rows.append({**e, "id": n, "prev_hash": prev, "entry_hash": digest})
            prev = digest
        db.session.bulk_insert_mappings(MovementLog, rows)
        if db.engine.dialect.name == "postgresql":
            db.session.execute(text("SELECT setval(pg_get_serial_sequence('movement_log','id'), "
                                "(SELECT max(id) FROM movement_log))"))
        db.session.commit()
        print(f"Заказов: {N_ORDERS}, записей журнала: {len(rows)}")
        print(f"Демо-пароль всех учётных записей @demo.local: {demo_password}")


if __name__ == "__main__":
    main()
