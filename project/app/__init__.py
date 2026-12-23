import os

import click
from flask import Flask, render_template
from flask_login import current_user

from .config import Config
from .crypto import validate_password
from .extensions import bcrypt, csrf, db, login_manager

CSP = ("default-src 'self'; img-src 'self' data:; object-src 'none'; "
       "base-uri 'self'; form-action 'self'; frame-ancestors 'none'")


def create_app(config_object=Config):
    app = Flask(__name__)
    app.config.from_object(config_object)

    db.init_app(app)
    bcrypt.init_app(app)
    csrf.init_app(app)
    login_manager.init_app(app)

    from . import models, management
    from .admin import bp as admin_bp
    from .auth import bp as auth_bp
    from .main import bp as main_bp
    for blueprint in (auth_bp, main_bp, admin_bp):
        app.register_blueprint(blueprint)

    @login_manager.user_loader
    def load_user(user_id):
        return db.session.get(models.User, int(user_id))

    @app.after_request
    def security_headers(resp):
        resp.headers["Content-Security-Policy"] = CSP
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["Referrer-Policy"] = "same-origin"
        if current_user.is_authenticated:
            resp.headers["Cache-Control"] = "no-store"
        if app.config["SESSION_COOKIE_SECURE"]:
            resp.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        return resp

    for code, text in ((400, "Некорректный запрос"), (403, "Доступ запрещён"),
                       (404, "Страница не найдена"), (500, "Внутренняя ошибка")):
        app.register_error_handler(code, lambda e, c=code, t=text:
                                   (render_template("error.html", code=c, text=t), c))

    register_cli(app)
    return app


def register_cli(app):
    @app.cli.command("init-db")
    def init_db():
        """Создаёт таблицы, триггеры неизменяемости журналов и представления."""
        db.create_all()
        path = os.path.join(os.path.dirname(app.root_path), "sql", "init_security.sql")
        with open(path, encoding="utf-8") as fh:
            db.session.connection().exec_driver_sql(fh.read())
        db.session.commit()
        click.echo("База данных инициализирована.")

    @app.cli.command("create-user")
    @click.argument("role", type=click.Choice(["staff", "courier", "admin"]))
    @click.option("--email", prompt=True)
    @click.option("--name", prompt="ФИО")
    @click.option("--password", prompt=True, hide_input=True, confirmation_prompt=True)
    def create_user(role, email, name, password):
        """Создание служебной учётной записи (через интерфейс невозможно)."""
        errors = validate_password(password)
        if errors:
            raise click.ClickException(" ".join(errors))
        user = models_user()(email=email.lower(), full_name=name, role=role)
        user.set_password(password)
        db.session.add(user)
        db.session.commit()
        click.echo(f"Создан пользователь {email} с ролью {role}.")


def models_user():
    from .models import User
    return User
