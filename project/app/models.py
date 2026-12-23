import secrets
from datetime import datetime, timedelta, timezone

from flask_login import UserMixin

from .crypto import normalize_phone
from .extensions import bcrypt, db
from .security import bidx, dec, enc


def utcnow():
    return datetime.now(timezone.utc)


from sqlalchemy.types import TypeDecorator, DateTime

class UTCDateTime(TypeDecorator):
    impl = DateTime(timezone=True)
    cache_ok = True
    def process_result_value(self, value, dialect):
        if value is not None and value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value

class User(UserMixin, db.Model):
    __tablename__ = "users"
    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(254), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(128), nullable=False)
    full_name = db.Column(db.String(120), nullable=False)
    phone_enc = db.Column(db.Text)
    phone_idx = db.Column(db.String(64), index=True)
    address_enc = db.Column(db.Text)
    role = db.Column(db.String(16), nullable=False, default="client")
    active = db.Column(db.Boolean, nullable=False, default=True)
    failed_attempts = db.Column(db.Integer, nullable=False, default=0)
    locked_until = db.Column(UTCDateTime())
    created_at = db.Column(UTCDateTime(), nullable=False, default=utcnow)

    @property
    def is_active(self):
        return self.active

    def set_password(self, password):
        self.password_hash = bcrypt.generate_password_hash(password).decode("utf-8")

    def check_password(self, password):
        try:
            return bcrypt.check_password_hash(self.password_hash, password)
        except ValueError:
            return False

    def set_phone(self, raw):
        norm = normalize_phone(raw)
        self.phone_enc, self.phone_idx = enc(norm), bidx(norm)

    @property
    def phone(self):
        return dec(self.phone_enc)

    @property
    def phone_masked(self):
        p = self.phone or ""
        return f"+{p[:1]} *** ***-**-{p[-2:]}" if len(p) >= 11 else "***"

    def set_address(self, value):
        self.address_enc = enc(value) if value else None

    @property
    def address(self):
        return dec(self.address_enc)

    def is_locked(self):
        return bool(self.locked_until and self.locked_until > utcnow())

    def register_failure(self, limit, minutes):
        self.failed_attempts += 1
        if self.failed_attempts >= limit:
            self.locked_until = utcnow() + timedelta(minutes=minutes)
            self.failed_attempts = 0


class UserSession(db.Model):
    __tablename__ = "user_sessions"
    id = db.Column(db.Integer, primary_key=True)
    sid_hash = db.Column(db.String(64), unique=True, nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    ip = db.Column(db.String(45))
    user_agent = db.Column(db.String(200))
    created_at = db.Column(UTCDateTime(), nullable=False, default=utcnow)
    expires_at = db.Column(UTCDateTime(), nullable=False)
    revoked = db.Column(db.Boolean, nullable=False, default=False)


class Service(db.Model):
    __tablename__ = "services"
    id = db.Column(db.Integer, primary_key=True)
    category = db.Column(db.String(40), nullable=False, index=True)
    name = db.Column(db.String(120), nullable=False)
    description = db.Column(db.String(300))
    price = db.Column(db.Numeric(10, 2), nullable=False)
    days = db.Column(db.Integer, nullable=False, default=3)
    active = db.Column(db.Boolean, nullable=False, default=True)


class Order(db.Model):
    __tablename__ = "orders"
    id = db.Column(db.Integer, primary_key=True)
    client_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    courier_id = db.Column(db.Integer, db.ForeignKey("users.id"), index=True)
    status = db.Column(db.String(24), nullable=False, default="new", index=True)
    delivery_method = db.Column(db.String(10), nullable=False, default="courier")
    pickup_address_enc = db.Column(db.Text)
    comment = db.Column(db.String(500))
    total = db.Column(db.Numeric(10, 2), nullable=False, default=0)
    created_at = db.Column(UTCDateTime(), nullable=False, default=utcnow, index=True)
    updated_at = db.Column(UTCDateTime(), nullable=False, default=utcnow)

    client = db.relationship("User", foreign_keys=[client_id])
    courier = db.relationship("User", foreign_keys=[courier_id])
    items = db.relationship("OrderItem", backref="order", lazy="select")
    movements = db.relationship("MovementLog", backref="order", order_by="MovementLog.id")

    def set_pickup_address(self, value):
        self.pickup_address_enc = enc(value) if value else None

    @property
    def pickup_address(self):
        return dec(self.pickup_address_enc)


class OrderItem(db.Model):
    __tablename__ = "order_items"
    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey("orders.id"), nullable=False, index=True)
    service_id = db.Column(db.Integer, db.ForeignKey("services.id"), nullable=False)
    item_name = db.Column(db.String(120), nullable=False)
    tag_code = db.Column(db.String(16), unique=True, nullable=False)
    price = db.Column(db.Numeric(10, 2), nullable=False)
    service = db.relationship("Service")


def new_tag():
    return "DC-" + secrets.token_hex(4).upper()


class MovementLog(db.Model):
    """Журнал перемещения вещей: только добавление, хеш-цепочка."""
    __tablename__ = "movement_log"
    id = db.Column(db.BigInteger().with_variant(db.Integer, "sqlite"), primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey("orders.id"), nullable=False, index=True)
    item_id = db.Column(db.Integer, db.ForeignKey("order_items.id"))
    from_stage = db.Column(db.String(24))
    to_stage = db.Column(db.String(24), nullable=False)
    actor_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    location = db.Column(db.String(60), nullable=False)
    note = db.Column(db.String(255), nullable=False, default="")
    created_at = db.Column(UTCDateTime(), nullable=False)
    prev_hash = db.Column(db.String(64), nullable=False)
    entry_hash = db.Column(db.String(64), nullable=False, unique=True)
    actor = db.relationship("User", foreign_keys=[actor_id])


class AuditLog(db.Model):
    """Журнал событий безопасности."""
    __tablename__ = "audit_log"
    id = db.Column(db.BigInteger().with_variant(db.Integer, "sqlite"), primary_key=True)
    created_at = db.Column(UTCDateTime(), nullable=False, default=utcnow, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    event = db.Column(db.String(40), nullable=False, index=True)
    ip = db.Column(db.String(45))
    details = db.Column(db.String(255), default="")
