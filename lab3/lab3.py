import json
import os
import re
import secrets
import string
from datetime import datetime
from functools import wraps
from threading import Lock

from flask import Flask, flash, redirect, render_template, session, url_for
from flask_wtf import FlaskForm
from wtforms import BooleanField, PasswordField, StringField, SubmitField
from wtforms.validators import DataRequired, EqualTo, Length, Regexp
from werkzeug.security import check_password_hash, generate_password_hash


app = Flask(__name__)
app.config["SECRET_KEY"] = "veeery-secret-key" #вообще по хорошему выносится в отдельный .env
app.config["WTF_CSRF_ENABLED"] = True

DATA_FILE = "users.json"
file_lock = Lock()


def now_str() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def load_data() -> dict:
    with file_lock:
        if not os.path.exists(DATA_FILE):
            return {"users": []}

        with open(DATA_FILE, "r", encoding="utf-8") as f:
            try:
                data = json.load(f)
            except json.JSONDecodeError:
                data = {"users": []}

        if "users" not in data or not isinstance(data["users"], list):
            return {"users": []}

        return data


def save_data(data: dict) -> None:
    with file_lock:
        with open(DATA_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=4)


def normalize_username(username: str) -> str:
    return username.strip().lower()


def get_user_by_username(username: str):
    username = normalize_username(username)
    data = load_data()
    for user in data["users"]:
        if normalize_username(user["username"]) == username:
            return user
    return None


def password_strength_errors(password: str, username: str = "") -> list[str]:
    errors = []

    if len(password) < 8:
        errors.append("Пароль должен содержать минимум 8 символов.")
    if not re.search(r"[A-ZА-Я]", password):
        errors.append("Пароль должен содержать хотя бы одну заглавную букву.")
    if not re.search(r"[a-zа-я]", password):
        errors.append("Пароль должен содержать хотя бы одну строчную букву.")
    if not re.search(r"\d", password):
        errors.append("Пароль должен содержать хотя бы одну цифру.")
    if not re.search(r"[^\w\s]", password):
        errors.append("Пароль должен содержать хотя бы один спецсимвол.")
    if re.search(r"\s", password):
        errors.append("Пароль не должен содержать пробелы.")
    if username and normalize_username(username) in password.lower():
        errors.append("Пароль не должен содержать username.")

    return errors


def generate_initial_admin_password() -> str:
    alphabet = string.ascii_letters + string.digits
    random_part = "".join(secrets.choice(alphabet) for _ in range(10))
    return f"Aa1!{random_part}"


def ensure_storage_and_admin():
    data = load_data()

    if not data["users"]:
        temp_password = generate_initial_admin_password()
        admin_user = {
            "username": "admin",
            "password_hash": generate_password_hash(temp_password),
            "is_admin": True,
            "registered_at": now_str(),
            "last_login_at": None,
        }
        data["users"].append(admin_user)
        save_data(data)

        print("=" * 60)
        print("Создан стартовый администратор:")
        print("username: admin")
        print(f"password: {temp_password}")
        print("Сохрани этот пароль и затем войди в систему.")
        print("=" * 60)


def update_last_login(username: str) -> None:
    data = load_data()
    normalized = normalize_username(username)

    for user in data["users"]:
        if normalize_username(user["username"]) == normalized:
            user["last_login_at"] = now_str()
            break

    save_data(data)


def current_user():
    username = session.get("username")
    if not username:
        return None
    return get_user_by_username(username)


def admin_required(view_func):
    @wraps(view_func)
    def wrapper(*args, **kwargs):
        user = current_user()
        if not user:
            flash("Сначала авторизуйтесь.", "warning")
            return redirect(url_for("login"))
        if not user.get("is_admin", False):
            flash("Доступ запрещён. Нужны права администратора.", "danger")
            return redirect(url_for("login"))
        return view_func(*args, **kwargs)
    return wrapper


class LoginForm(FlaskForm):
    username = StringField(
        "Логин",
        validators=[
            DataRequired(message="Введите логин."),
            Length(min=3, max=32, message="Логин должен быть длиной от 3 до 32 символов."),
        ],
    )
    password = PasswordField(
        "Пароль",
        validators=[DataRequired(message="Введите пароль.")],
    )
    submit = SubmitField("Войти")


class CreateUserForm(FlaskForm):
    username = StringField(
        "Логин нового пользователя",
        validators=[
            DataRequired(message="Введите username."),
            Length(min=3, max=32, message="Логин должен быть длиной от 3 до 32 символов."),
            Regexp(
                r"^[A-Za-z0-9_.-]+$",
                message="Логин может содержать только буквы, цифры, _, . и -",
            ),
        ],
    )
    password = PasswordField(
        "Пароль",
        validators=[DataRequired(message="Введите пароль.")],
    )
    confirm_password = PasswordField(
        "Подтверждение пароля",
        validators=[
            DataRequired(message="Подтвердите пароль."),
            EqualTo("password", message="Пароли не совпадают."),
        ],
    )
    is_admin = BooleanField("Выдать права администратора")
    submit = SubmitField("Создать пользователя")


@app.route("/")
def index():
    user = current_user()
    if user and user.get("is_admin"):
        return redirect(url_for("create_user"))
    return redirect(url_for("login"))


@app.route("/login", methods=["GET", "POST"])
def login():
    form = LoginForm()

    if form.validate_on_submit():
        username = form.username.data.strip()
        password = form.password.data

        user = get_user_by_username(username)

        if not user or not check_password_hash(user["password_hash"], password):
            flash("Неверный логин или пароль.", "danger")
        else:
            session.clear()
            session["username"] = user["username"]
            update_last_login(user["username"])
            flash("Вы успешно вошли в систему.", "success")
            return redirect(url_for("create_user"))

    return render_template("login.html", form=form)


@app.route("/logout")
def logout():
    session.clear()
    flash("Вы вышли из системы.", "success")
    return redirect(url_for("login"))


@app.route("/users/create", methods=["GET", "POST"])
@admin_required
def create_user():
    form = CreateUserForm()

    if form.validate_on_submit():
        username = form.username.data.strip()
        password = form.password.data
        is_admin = form.is_admin.data

        if get_user_by_username(username):
            flash("Пользователь с таким username уже существует.", "danger")
        else:
            errors = password_strength_errors(password, username)
            if errors:
                for err in errors:
                    flash(err, "danger")
            else:
                data = load_data()
                data["users"].append({
                    "username": username,
                    "password_hash": generate_password_hash(password),
                    "is_admin": bool(is_admin),
                    "registered_at": now_str(),
                    "last_login_at": None,
                })
                save_data(data)
                flash(f"Пользователь '{username}' успешно создан.", "success")
                return redirect(url_for("create_user"))

    data = load_data()
    users = sorted(data["users"], key=lambda u: u["username"].lower())

    return render_template(
        "create_user.html",
        form=form,
        users=users,
        current_user=current_user(),
    )


if __name__ == "__main__":
    ensure_storage_and_admin()
    app.run(debug=True)