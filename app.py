from __future__ import annotations

import io
import os
import sqlite3
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv
from flask import Flask, flash, redirect, render_template, request, url_for, send_file
from flask_login import LoginManager, UserMixin, current_user, login_required, login_user, logout_user
from werkzeug.security import check_password_hash, generate_password_hash

from bdl_data import DB_PATH, refresh_all
from services import WagesRepository, ReportService, ChartService

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent
INSTANCE_DIR = BASE_DIR / "instance"
INSTANCE_DIR.mkdir(parents=True, exist_ok=True)

app = Flask(__name__)
app.secret_key = os.getenv("FLASK_SECRET_KEY", "dev-secret-key-change-me")

login_manager = LoginManager()
login_manager.login_view = "login"
login_manager.init_app(app)


def db() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def ensure_schema() -> None:
    conn = db()
    conn.executescript(
        """
        PRAGMA foreign_keys = ON;

        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            email TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            theme TEXT NOT NULL DEFAULT 'classic',
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS wages_pl (
            year INTEGER PRIMARY KEY,
            value REAL NOT NULL
        );

        CREATE TABLE IF NOT EXISTS wages_voiv (
            year INTEGER NOT NULL,
            unit_id TEXT NOT NULL,
            unit_name TEXT NOT NULL,
            value REAL NOT NULL,
            PRIMARY KEY (year, unit_id)
        );
        """
    )
    conn.commit()
    conn.close()


# ---- services wiring ----
repo = WagesRepository(conn_factory=db)
report_service = ReportService(repo=repo, silesia_name="ŚLĄSKIE")
chart_service = ChartService(report_service=report_service)


@dataclass
class User(UserMixin):
    id: int
    email: str

    @staticmethod
    def from_row(r: sqlite3.Row) -> "User":
        return User(id=int(r["id"]), email=str(r["email"]))


@login_manager.user_loader
def load_user(user_id: str) -> Optional[User]:
    conn = db()
    row = conn.execute("SELECT id, email FROM users WHERE id = ?", (user_id,)).fetchone()
    conn.close()
    return User.from_row(row) if row else None


@app.before_request
def _ensure_db():
    ensure_schema()


@app.route("/")
def index():
    return redirect(url_for("report")) if current_user.is_authenticated else redirect(url_for("login"))


@app.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return redirect(url_for("report"))

    if request.method == "POST":
        email = (request.form.get("email") or "").strip().lower()
        password = request.form.get("password") or ""

        if not email or not password:
            flash("E-mail i hasło są wymagane.", "error")
            return render_template("register.html")

        if len(password) < 8:
            flash("Hasło musi mieć co najmniej 8 znaków.", "error")
            return render_template("register.html")

        conn = db()
        try:
            conn.execute(
                "INSERT INTO users(email, password_hash, theme, created_at) VALUES(?, ?, ?, ?)",
                (email, generate_password_hash(password), "classic", datetime.utcnow().isoformat()),
            )
            conn.commit()
        except sqlite3.IntegrityError:
            flash("Ten e-mail jest już zarejestrowany.", "error")
            return render_template("register.html")
        finally:
            conn.close()

        flash("Konto utworzone. Zaloguj się.", "success")
        return redirect(url_for("login"))

    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("report"))

    if request.method == "POST":
        email = (request.form.get("email") or "").strip().lower()
        password = request.form.get("password") or ""

        conn = db()
        row = conn.execute(
            "SELECT id, email, password_hash FROM users WHERE email = ?",
            (email,),
        ).fetchone()
        conn.close()

        if not row or not check_password_hash(row["password_hash"], password):
            flash("Nieprawidłowy e-mail lub hasło.", "error")
            return render_template("login.html")

        login_user(User.from_row(row))
        return redirect(url_for("report"))

    return render_template("login.html")


@app.route("/logout")
@login_required
def logout():
    logout_user()
    return redirect(url_for("login"))


@app.route("/refresh-data", methods=["POST"])
@login_required
def refresh_data():
    try:
        latest_year = refresh_all()
        flash(f"Dane odświeżone (najnowszy rok: {latest_year}).", "success")
    except Exception as e:
        flash(f"Odświeżanie nie powiodło się: {e}", "error")
    return redirect(url_for("report"))


@app.route("/chart/<chart_name>.svg")
@login_required
def chart(chart_name: str):
    try:
        svg_bytes = chart_service.get_chart_svg(chart_name)
    except KeyError:
        return "Nie znaleziono wykresu.", 404
    except ValueError as e:
        return str(e), 400

    return send_file(
        io.BytesIO(svg_bytes),
        mimetype="image/svg+xml",
        download_name=f"{chart_name}.svg",
    )


@app.route("/report")
@login_required
def report():
    report_data = report_service.get_report()
    return render_template("report.html", insights=report_data.insights)


if __name__ == "__main__":
    app.run(debug=True)
