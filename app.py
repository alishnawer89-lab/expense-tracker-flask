from flask import (Flask, render_template, request, redirect,
                   url_for, session, flash)
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import date, datetime
from functools import wraps
import calendar
import os

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "change-this-to-a-long-random-secret-key")
app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///expenses.db"

db = SQLAlchemy(app)

CATEGORIES = ["Food", "Travel", "Bills", "Shopping", "General"]


# ---------------- Database tables ----------------
class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(50), unique=True, nullable=False)
    password_hash = db.Column(db.String(200), nullable=False)


class Expense(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(100), nullable=False)
    amount = db.Column(db.Float, nullable=False)
    category = db.Column(db.String(50), default="General")
    date = db.Column(db.Date, default=date.today)
    notes = db.Column(db.String(200), nullable=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)


with app.app_context():
    db.create_all()


# ---------------- Helpers ----------------
def login_required(func):
    """Decorator: login ke baghair page nahi khulega"""
    @wraps(func)
    def wrapper(*args, **kwargs):
        if "user_id" not in session:
            flash("Please log in first", "error")
            return redirect(url_for("login"))
        return func(*args, **kwargs)
    return wrapper


def month_range(month_str):
    """'2026-12' se (1 Dec, 31 Dec) wapis karta hai"""
    year, month = map(int, month_str.split("-"))
    last_day = calendar.monthrange(year, month)[1]
    return date(year, month, 1), date(year, month, last_day)


def my_expenses():
    """Sirf login user ke expenses ki query"""
    return Expense.query.filter_by(user_id=session["user_id"])


# ---------------- Register / Login / Logout ----------------
@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username = request.form["username"].strip()
        password = request.form["password"]

        if len(username) < 3 or len(password) < 4:
            flash("Username must be at least 3 characters and password at least 4", "error")
        elif User.query.filter_by(username=username).first():
            flash("This username already exists", "error")
        else:
            user = User(username=username,
                        password_hash=generate_password_hash(password))
            db.session.add(user)
            db.session.commit()
            flash("Account created. Please log in.", "success")
            return redirect(url_for("login"))
    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        user = User.query.filter_by(username=request.form["username"].strip()).first()
        if user and check_password_hash(user.password_hash, request.form["password"]):
            session["user_id"] = user.id
            session["username"] = user.username
            return redirect(url_for("index"))
        flash("Invalid username or password", "error")
    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


# ---------------- Home: list + filter ----------------
@app.route("/")
@login_required
def index():
    category = request.args.get("category", "")
    month = request.args.get("month", "")

    query = my_expenses()
    if category:
        query = query.filter_by(category=category)
    if month:
        start, end = month_range(month)
        query = query.filter(Expense.date >= start, Expense.date <= end)

    expenses = query.order_by(Expense.date.desc(), Expense.id.desc()).all()
    total = sum(e.amount for e in expenses)

    # ----- is mahine ke stats (cards aur chart ke liye) -----
    start, end = month_range(date.today().strftime("%Y-%m"))
    month_list = my_expenses().filter(Expense.date >= start,
                                      Expense.date <= end).all()
    month_total = sum(e.amount for e in month_list)

    cat_totals = {}
    week_totals = [0, 0, 0, 0]
    for e in month_list:
        cat_totals[e.category] = cat_totals.get(e.category, 0) + e.amount
        week_totals[min((e.date.day - 1) // 7, 3)] += e.amount

    top_category = max(cat_totals, key=cat_totals.get) if cat_totals else "-"

    biggest = max(week_totals) or 1
    weeks = []
    for i, t in enumerate(week_totals):
        step = 0 if t == 0 else max(10, int(round(t / biggest * 10)) * 10)
        weeks.append({"label": "W" + str(i + 1), "step": step,
                      "peak": t == biggest and t > 0})

    return render_template("index.html", expenses=expenses, total=total,
                           categories=CATEGORIES, selected_category=category,
                           selected_month=month, today=date.today(),
                           month_total=month_total, month_count=len(month_list),
                           top_category=top_category, weeks=weeks)


# ---------------- Add ----------------
@app.route("/add", methods=["POST"])
@login_required
def add():
    title = request.form.get("title", "").strip()
    raw_amount = request.form.get("amount", "").strip()
    category = request.form.get("category", "General")
    raw_date = request.form.get("date", "").strip()
    notes = request.form.get("notes", "").strip() or None

    if not title or not raw_amount:
        flash("Title and amount are required", "error")
        return redirect(url_for("index"))

    try:
        amount = float(raw_amount)
        expense_date = datetime.strptime(raw_date, "%Y-%m-%d").date() if raw_date else date.today()
    except ValueError:
        flash("Invalid amount or date format", "error")
        return redirect(url_for("index"))

    expense = Expense(
        title=title,
        amount=amount,
        category=category,
        date=expense_date,
        notes=notes,
        user_id=session["user_id"],
    )
    db.session.add(expense)
    db.session.commit()
    flash("Expense added", "success")
    return redirect(url_for("index"))


# ---------------- Edit ----------------
@app.route("/edit/<int:id>", methods=["GET", "POST"])
@login_required
def edit(id):
    expense = my_expenses().filter_by(id=id).first_or_404()
    if request.method == "POST":
        title = request.form.get("title", "").strip()
        raw_amount = request.form.get("amount", "").strip()
        raw_date = request.form.get("date", "").strip()

        if not title or not raw_amount:
            flash("Title and amount are required", "error")
            return redirect(url_for("edit", id=id))

        try:
            amount = float(raw_amount)
            expense_date = datetime.strptime(raw_date, "%Y-%m-%d").date() if raw_date else expense.date
        except ValueError:
            flash("Invalid amount or date format", "error")
            return redirect(url_for("edit", id=id))

        expense.title = title
        expense.amount = amount
        expense.category = request.form.get("category", expense.category)
        expense.date = expense_date
        expense.notes = request.form.get("notes", "").strip() or None
        db.session.commit()
        flash("Expense updated", "success")
        return redirect(url_for("index"))
    return render_template("edit.html", expense=expense, categories=CATEGORIES)


# ---------------- Delete ----------------
@app.route("/delete/<int:id>", methods=["POST"])
@login_required
def delete(id):
    expense = my_expenses().filter_by(id=id).first_or_404()
    db.session.delete(expense)
    db.session.commit()
    flash("Expense deleted", "success")
    return redirect(url_for("index"))


# ---------------- Monthly summary ----------------
@app.route("/summary")
@login_required
def summary():
    month = request.args.get("month") or date.today().strftime("%Y-%m")
    start, end = month_range(month)

    expenses = my_expenses().filter(Expense.date >= start,
                                    Expense.date <= end).all()

    by_category = {}
    for e in expenses:
        by_category[e.category] = by_category.get(e.category, 0) + e.amount

    total = sum(by_category.values())
    by_category = sorted(by_category.items(), key=lambda x: x[1], reverse=True)

    return render_template("summary.html", month=month, total=total,
                           by_category=by_category, count=len(expenses))


if __name__ == "__main__":
    app.run(debug=True)
