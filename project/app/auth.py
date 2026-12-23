import re
from . import access
import hashlib
import secrets
from datetime import timedelta

from flask import (Blueprint, current_app, flash, redirect, render_template,
                   request, session, url_for)
from flask_login import current_user, login_required, login_user, logout_user
from flask_wtf import FlaskForm
from wtforms import PasswordField, StringField
from wtforms.validators import DataRequired, Email, EqualTo, Length

from .audit import audit
from .crypto import validate_password
from .extensions import bcrypt, db
from .models import User, UserSession, utcnow

bp = Blueprint("auth", __name__)
GENERIC_ERROR = "Неверный e-mail или пароль, либо учётная запись временно заблокирована."
_dummy_hash = None


class LoginForm(FlaskForm):
    email = StringField("E-mail", validators=[DataRequired(), Length(max=254)])
    password = PasswordField("Пароль", validators=[DataRequired(), Length(max=128)])


class RegisterForm(FlaskForm):
    email = StringField("E-mail", validators=[DataRequired(message="Заполните это поле."), Email(message="Введите корректный адрес электронной почты."), Length(max=254)])
    full_name = StringField("ФИО", validators=[DataRequired(message="Заполните это поле."), Length(min=3, max=120, message="Укажите фамилию и имя.")])
    phone = StringField("Телефон", validators=[DataRequired(message="Заполните это поле."), Length(min=10, max=20, message="Проверьте номер телефона.")])
    address = StringField("Адрес", validators=[Length(max=200)])
    password = PasswordField("Пароль", validators=[DataRequired(message="Заполните это поле."), Length(max=72)])
    confirm = PasswordField("Повтор пароля", validators=[EqualTo("password", "Пароли не совпадают")])


def _sha(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _equalize_timing(password):
    """Фиктивная проверка хеша, чтобы время ответа не выдавало существование e-mail."""
    global _dummy_hash
    if _dummy_hash is None:
        _dummy_hash = bcrypt.generate_password_hash("dummy-password-value")
    try:
        bcrypt.check_password_hash(_dummy_hash, password)
    except ValueError:
        pass


def _safe_next(target):
    if (target and target.startswith("/") and not target.startswith("//")
            and "\\" not in target):
        return target
    return url_for("main.orders")


def start_session(user):
    session.clear()                      # защита от фиксации сессии
    login_user(user)
    token = secrets.token_urlsafe(32)
    session["sid"] = token
    session.permanent = True
    db.session.add(UserSession(
        sid_hash=_sha(token), user_id=user.id, ip=request.remote_addr,
        user_agent=(request.user_agent.string or "")[:200],
        expires_at=utcnow() + current_app.config["PERMANENT_SESSION_LIFETIME"]))
    db.session.commit()


def _current_record():
    sid = session.get("sid")
    return UserSession.query.filter_by(sid_hash=_sha(sid)).first() if sid else None


@bp.before_app_request
def validate_session():
    """Серверная проверка: сессия существует, не отозвана и не просрочена."""
    if request.endpoint == "static" or not current_user.is_authenticated:
        return None
    rec = _current_record()
    now = utcnow()
    absolute = current_app.config["SESSION_ABSOLUTE_LIFETIME"]
    if (rec is None or rec.revoked or rec.user_id != current_user.id
            or rec.expires_at < now or now - rec.created_at > absolute):
        logout_user()
        session.clear()
        flash("Сессия завершена. Войдите снова.")
        return redirect(url_for("auth.login"))
    rec.expires_at = now + current_app.config["PERMANENT_SESSION_LIFETIME"]
    db.session.commit()
    return None


@bp.route("/register", methods=["GET", "POST"])
def register():
    form = RegisterForm()
    form.email.data = (form.email.data or "").strip()
    if form.validate_on_submit():
        email = access.address(form.email.data)
        if not email:
            flash("Введите корректный адрес электронной почты.")
            return render_template("register.html", form=form)
        name = " ".join(form.full_name.data.split())
        phone = form.phone.data.strip()
        errors = validate_password(form.password.data)
        if not re.fullmatch(r"[A-Za-zА-Яа-яЁё]+(?:[- ’'][A-Za-zА-Яа-яЁё]+)+", name):
            errors.append("Укажите фамилию и имя буквами, например Иванов Иван.")
        if not (re.fullmatch(r"\+?[0-9 ()-]+", phone) and
                re.fullmatch(r"(?:[78])?[0-9]{10}", re.sub(r"[^0-9]", "", phone)) and
                phone.count("(") == phone.count(")") <= 1 and
                ("(" not in phone or re.search(r"\([0-9]{3}\)", phone)) and
                (not phone.startswith("+") or re.sub(r"[^0-9]", "", phone).startswith("7")
                 and len(re.sub(r"[^0-9]", "", phone)) == 11)):
            errors.append("Проверьте телефон. Пример — +7 (900) 123-45-67.")
        if errors:
            for error in errors:
                flash(error)
        elif User.query.filter_by(email=email).first():
            flash("Этот адрес уже зарегистрирован. Войдите или восстановите пароль.")
        else:
            mx = access.has_mx(email)
            if mx is not True:
                domain = email.rsplit("@", 1)[1]
                if mx is None:
                    flash("Сейчас не удалось проверить почту. Попробуйте ещё раз через минуту.")
                elif domain == "gmail.ru":
                    flash("Проверьте адрес. Возможно, вы имели в виду @gmail.com вместо @gmail.ru?")
                else:
                    flash("Для этого домена не найден почтовый сервер. Проверьте часть адреса после @.")
                return render_template("register.html", form=form)
            user = User(email=email, full_name=name, role="client")
            user.set_password(form.password.data)
            digits = re.sub(r"[^0-9]", "", phone)
            user.set_phone("7" + digits[-10:])
            user.set_address(form.address.data.strip())
            db.session.add(user)
            db.session.flush()
            return show_backup(user, "Аккаунт создан", "register")
    return render_template("register.html", form=form)


def show_backup(user, title, event):
    code = access.issue(user)
    audit(event, user_id=user.id)
    return render_template("backup.html", code=code, heading=title), 200, {"Cache-Control": "no-store"}


@bp.post("/backup")
@login_required
def backup():
    user = current_user._get_current_object()
    if user.is_locked() or not user.check_password(request.form.get("password", "")):
        if not user.is_locked():
            user.register_failure(current_app.config["MAX_FAILED_LOGINS"],
                                  current_app.config["LOCKOUT_MINUTES"])
            db.session.commit()
        flash("Проверьте пароль или повторите попытку позже.")
        return redirect(url_for("main.cabinet"))
    user.failed_attempts = 0
    return show_backup(user, "Новый резервный код", "backup_issued")


@bp.route("/reset", methods=["GET", "POST"])
def reset():
    if request.method == "POST":
        raw = request.form.get("email", "").strip()
        email = access.address(raw) or raw.lower()
        pw = request.form.get("password", "")
        errors = validate_password(pw)
        if pw != request.form.get("confirm"):
            errors.append("Пароли не совпадают.")
        user = User.query.filter_by(email=email, active=True).first()
        if errors:
            for error in errors:
                flash(error)
        elif not user or not access.consume(user, request.form.get("backup", "")):
            flash("Проверьте почту и резервный код. Использованный код больше не действует.")
        else:
            user.set_password(pw)
            user.failed_attempts, user.locked_until = 0, None
            UserSession.query.filter_by(user_id=user.id).update({"revoked": True})
            logout_user()
            session.clear()
            return show_backup(user, "Пароль изменён", "password_reset")
    return render_template("reset.html")


@bp.route("/login", methods=["GET", "POST"])
def login():
    form = LoginForm()
    if form.validate_on_submit():
        cfg = current_app.config
        email = access.address(form.email.data) or form.email.data.strip().lower()
        password = form.password.data
        tag = "email_hash=" + _sha(email)[:12]
        user = User.query.filter_by(email=email).first()
        if user and user.is_locked():
            _equalize_timing(password)
            audit("login_locked", user_id=user.id, details=tag)
        elif user and user.active and user.check_password(password):
            user.failed_attempts, user.locked_until = 0, None
            start_session(user)
            audit("login_ok", user_id=user.id)
            if user.role == "admin" and not request.args.get("next"):
                return redirect(url_for("admin.dashboard"))
            return redirect(_safe_next(request.args.get("next")))
        else:
            if user:
                user.register_failure(cfg["MAX_FAILED_LOGINS"], cfg["LOCKOUT_MINUTES"])
                db.session.commit()
            else:
                _equalize_timing(password)
            audit("login_fail", user_id=user.id if user else None, details=tag)
        flash(GENERIC_ERROR)
    return render_template("login.html", form=form)


@bp.post("/logout")
@login_required
def logout():
    rec = _current_record()
    if rec:
        rec.revoked = True
    audit("logout")
    logout_user()
    session.clear()
    return redirect(url_for("main.catalog"))


@bp.post("/sessions/revoke-others")
@login_required
def revoke_others():
    mine = _sha(session.get("sid", ""))
    UserSession.query.filter(UserSession.user_id == current_user.id,
                             UserSession.sid_hash != mine).update({"revoked": True})
    db.session.commit()
    audit("sessions_revoked")
    flash("Все остальные сессии завершены.")
    return redirect(url_for("main.cabinet"))
