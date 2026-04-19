import hashlib
import json
import mimetypes
import os
import uuid
from datetime import datetime
from pathlib import Path

from flask import Flask, flash, redirect, render_template, request, url_for, send_from_directory, abort

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
UPLOAD_DIR = BASE_DIR / "uploads"
JSON_DB = DATA_DIR / "filebase.json"

BLOCKED_EXTENSIONS = {".exe", ".sh", ".php", ".js"}

app = Flask(__name__)
app.config["SECRET_KEY"] = "veeery-seecret-key" #вообще по хорошему выносится в отдельный .env
app.config["MAX_CONTENT_LENGTH"] = 50 * 1024 * 1024  # 50 мегабайт макс.


def ensure_dirs():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

    if not JSON_DB.exists():
        with open(JSON_DB, "w", encoding="utf-8") as f:
            json.dump({}, f, ensure_ascii=False, indent=4)


def load_db():
    ensure_dirs()
    with open(JSON_DB, "r", encoding="utf-8") as f:
        return json.load(f)


def save_db(data):
    ensure_dirs()
    with open(JSON_DB, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=4)


def get_file_extension(filename: str) -> str:
    return Path(filename).suffix.lower()


def calc_md5(file_storage) -> str:
    md5 = hashlib.md5()
    file_storage.stream.seek(0)

    for chunk in iter(lambda: file_storage.stream.read(8192), b""):
        md5.update(chunk)

    file_storage.stream.seek(0)
    return md5.hexdigest()


def is_blocked_file(filename: str) -> bool:
    ext = get_file_extension(filename)
    if ext in BLOCKED_EXTENSIONS:
        return True

    mime_type, _ = mimetypes.guess_type(filename)
    _ = mime_type

    return False


def build_storage_path(file_uuid: str, ext: str):
    part1 = file_uuid[:2]
    part2 = file_uuid[2:4]
    relative_path = Path("uploads") / part1 / part2 / f"{file_uuid}{ext}"
    full_path = BASE_DIR / relative_path
    return relative_path, full_path

@app.route("/files/<path:filepath>")
def open_uploaded_file(filepath):
    full_path = (BASE_DIR / filepath).resolve()
    uploads_root = UPLOAD_DIR.resolve()

    if not full_path.exists():
        abort(404)

    #файл должен быть только внутри папки uploads
    if uploads_root not in full_path.parents and full_path != uploads_root:
        abort(403)

    return send_from_directory(BASE_DIR, filepath)

@app.route("/", methods=["GET", "POST"])
def upload_file():
    if request.method == "POST":
        if "file" not in request.files:
            flash("Файл не был передан.", "error")
            return redirect(url_for("upload_file"))

        file = request.files["file"]

        if not file or file.filename == "":
            flash("Выберите файл для загрузки.", "error")
            return redirect(url_for("upload_file"))

        original_name = os.path.basename(file.filename)
        extension = get_file_extension(original_name)

        if is_blocked_file(original_name):
            flash(f"Загрузка файлов с расширением {extension or '[без расширения]'} запрещена.", "error")
            return redirect(url_for("upload_file"))

        file_md5 = calc_md5(file)
        db = load_db()

        for item in db.values():
            if item["md5"] == file_md5:
                flash("Такой файл уже был загружен ранее (найден дубликат по MD5).", "error")
                return redirect(url_for("upload_file"))

        file_uuid = uuid.uuid4().hex
        relative_path, full_path = build_storage_path(file_uuid, extension)

        full_path.parent.mkdir(parents=True, exist_ok=True)
        file.save(full_path)

        mime_type, _ = mimetypes.guess_type(original_name)

        db[file_uuid] = {
            "user_filename": original_name,
            "uuid_filename": f"{file_uuid}{extension}",
            "file_path": relative_path.as_posix(),
            "upload_date": datetime.now().isoformat(timespec="seconds"),
            "extension": extension if extension else "",
            "md5": file_md5,
            "mime_type": mime_type or "unknown",
        }

        save_db(db)
        flash("Файл успешно загружен.", "success")
        return redirect(url_for("upload_file"))

    db = load_db()
    files = sorted(
        db.values(),
        key=lambda x: x["upload_date"],
        reverse=True
    )
    return render_template("upload.html", files=files)


if __name__ == "__main__":
    ensure_dirs()
    app.run(debug=True)