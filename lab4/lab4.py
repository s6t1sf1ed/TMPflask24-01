from datetime import datetime
from functools import wraps
import secrets
import string

from flask import Flask, flash, redirect, render_template, session, url_for, abort
from flask_sqlalchemy import SQLAlchemy
from flask_wtf import FlaskForm
from werkzeug.security import check_password_hash, generate_password_hash
from wtforms import (
    BooleanField,
    PasswordField,
    StringField,
    SubmitField,
    TextAreaField,
)
from wtforms.validators import DataRequired, EqualTo, Length, Regexp


app = Flask(__name__)
app.config["SECRET_KEY"] = "veeery-secret-key"
app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///blog.db"
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
app.config["WTF_CSRF_ENABLED"] = True

db = SQLAlchemy(app)


class User(db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(50), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    is_admin = db.Column(db.Boolean, default=False, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    posts = db.relationship("Post", backref="author", lazy=True)


class Post(db.Model):
    __tablename__ = "posts"

    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=False)
    content = db.Column(db.Text, nullable=False)
    is_private = db.Column(db.Boolean, default=False, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    updated_at = db.Column(
        db.DateTime,
        default=datetime.utcnow,
        onupdate=datetime.utcnow,
        nullable=False,
    )
    author_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)


class LoginForm(FlaskForm):
    username = StringField(
        "Логин",
        validators=[
            DataRequired(message="Введите логин."),
            Length(min=3, max=50, message="Логин должен быть длиной от 3 до 50 символов."),
        ],
    )
    password = PasswordField(
        "Пароль",
        validators=[DataRequired(message="Введите пароль.")],
    )
    submit = SubmitField("Войти")


class PostForm(FlaskForm):
    title = StringField(
        "Заголовок",
        validators=[
            DataRequired(message="Введите заголовок поста."),
            Length(min=3, max=200, message="Заголовок должен быть длиной от 3 до 200 символов."),
        ],
    )
    content = TextAreaField(
        "Текст поста",
        validators=[
            DataRequired(message="Введите текст поста."),
            Length(min=5, message="Текст поста должен содержать минимум 5 символов."),
        ],
    )
    is_private = BooleanField("Приватный пост (скрыт от анонимных пользователей)")
    submit = SubmitField("Сохранить")


class CreateUserForm(FlaskForm):
    username = StringField(
        "Логин нового пользователя",
        validators=[
            DataRequired(message="Введите username."),
            Length(min=3, max=50, message="Логин должен быть длиной от 3 до 50 символов."),
            Regexp(
                r"^[A-Za-z0-9_.-]+$",
                message="Логин может содержать только буквы, цифры, _, . и -",
            ),
        ],
    )
    password = PasswordField(
        "Пароль",
        validators=[
            DataRequired(message="Введите пароль."),
            Length(min=6, message="Пароль должен содержать минимум 6 символов."),
        ],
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


def current_user():
    user_id = session.get("user_id")
    if not user_id:
        return None
    return db.session.get(User, user_id)


def login_required(view_func):
    @wraps(view_func)
    def wrapper(*args, **kwargs):
        user = current_user()
        if not user:
            flash("Сначала авторизуйтесь.", "warning")
            return redirect(url_for("login"))
        return view_func(*args, **kwargs)

    return wrapper


def admin_required(view_func):
    @wraps(view_func)
    def wrapper(*args, **kwargs):
        user = current_user()
        if not user:
            flash("Сначала авторизуйтесь.", "warning")
            return redirect(url_for("login"))
        if not user.is_admin:
            flash("Доступ запрещён. Нужны права администратора.", "danger")
            return redirect(url_for("posts"))
        return view_func(*args, **kwargs)

    return wrapper


def generate_initial_admin_password() -> str:
    alphabet = string.ascii_letters + string.digits
    random_part = "".join(secrets.choice(alphabet) for _ in range(8))
    return f"Aa1!{random_part}"


def ensure_admin():
    admin = User.query.filter_by(username="admin").first()
    if admin:
        return

    temp_password = generate_initial_admin_password()
    admin_user = User(
        username="admin",
        password_hash=generate_password_hash(temp_password),
        is_admin=True,
    )
    db.session.add(admin_user)
    db.session.commit()

    print("=" * 60)
    print("Создан стартовый администратор:")
    print("username: admin")
    print(f"password: {temp_password}")
    print("Сохрани этот пароль и затем войди в систему.")
    print("=" * 60)


@app.route("/")
def index():
    return redirect(url_for("posts"))


@app.route("/login", methods=["GET", "POST"])
def login():
    if current_user():
        return redirect(url_for("posts"))

    form = LoginForm()

    if form.validate_on_submit():
        username = form.username.data.strip()
        password = form.password.data

        user = User.query.filter_by(username=username).first()

        if not user or not check_password_hash(user.password_hash, password):
            flash("Неверный логин или пароль.", "danger")
        else:
            session.clear()
            session["user_id"] = user.id
            flash("Вы успешно вошли в систему.", "success")
            return redirect(url_for("posts"))

    return render_template("login.html", form=form, current_user=current_user())


@app.route("/logout")
def logout():
    session.clear()
    flash("Вы вышли из системы.", "success")
    return redirect(url_for("posts"))


@app.route("/posts")
def posts():
    user = current_user()

    if user:
        posts_list = Post.query.order_by(Post.created_at.desc()).all()
    else:
        posts_list = (
            Post.query
            .filter_by(is_private=False)
            .order_by(Post.created_at.desc())
            .all()
        )

    return render_template(
        "posts.html",
        posts=posts_list,
        current_user=user,
    )


@app.route("/posts/create", methods=["GET", "POST"])
@login_required
def create_post():
    form = PostForm()
    user = current_user()

    if form.validate_on_submit():
        post = Post(
            title=form.title.data.strip(),
            content=form.content.data.strip(),
            is_private=bool(form.is_private.data),
            author_id=user.id,
        )
        db.session.add(post)
        db.session.commit()
        flash("Пост успешно создан.", "success")
        return redirect(url_for("posts"))

    return render_template(
        "post_form.html",
        form=form,
        form_title="Создание поста",
        current_user=user,
    )


@app.route("/posts/<int:post_id>/edit", methods=["GET", "POST"])
@login_required
def edit_post(post_id):
    user = current_user()
    post = db.session.get(Post, post_id)

    if not post:
        abort(404)

    if post.author_id != user.id:
        flash("Вы можете редактировать только свои записи.", "danger")
        return redirect(url_for("posts"))

    form = PostForm(obj=post)

    if form.validate_on_submit():
        post.title = form.title.data.strip()
        post.content = form.content.data.strip()
        post.is_private = bool(form.is_private.data)
        db.session.commit()
        flash("Пост успешно обновлён.", "success")
        return redirect(url_for("posts"))

    return render_template(
        "post_form.html",
        form=form,
        form_title="Редактирование поста",
        current_user=user,
    )


@app.route("/users/create", methods=["GET", "POST"])
@admin_required
def create_user():
    form = CreateUserForm()

    if form.validate_on_submit():
        username = form.username.data.strip()
        password = form.password.data
        is_admin = bool(form.is_admin.data)

        existing_user = User.query.filter_by(username=username).first()
        if existing_user:
            flash("Пользователь с таким username уже существует.", "danger")
        else:
            user = User(
                username=username,
                password_hash=generate_password_hash(password),
                is_admin=is_admin,
            )
            db.session.add(user)
            db.session.commit()
            flash(f"Пользователь '{username}' успешно создан.", "success")
            return redirect(url_for("create_user"))

    users = User.query.order_by(User.username.asc()).all()

    return render_template(
        "create_user.html",
        form=form,
        users=users,
        current_user=current_user(),
    )


if __name__ == "__main__":
    with app.app_context():
        db.create_all()
        ensure_admin()

    app.run(debug=True)