from flask import Flask, render_template, request, redirect, session, url_for, flash
import mysql.connector
from mysql.connector import pooling
from functools import wraps

app = Flask(__name__)
app.secret_key = "change_this_to_a_random_secret_key_in_production"

# ─── DB POOL (no more global cursor!) ────────────────────────────────────────
db_config = {
    "host": "localhost",
    "user": "root",
    "password": "Mahesh@9010",
    "database": "worker_app"
}

def get_db():
    """Returns a fresh connection each time — safe for multi-threaded Flask."""
    return mysql.connector.connect(**db_config)


# ─── AUTH DECORATORS ──────────────────────────────────────────────────────────
def admin_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if session.get("user") != "admin":
            return redirect("/login")
        return f(*args, **kwargs)
    return decorated


# ─── HOME ─────────────────────────────────────────────────────────────────────
@app.route("/")
def home():
    return render_template("index.html")


# ─── REQUEST BOOKING ──────────────────────────────────────────────────────────
@app.route("/request", methods=["POST"])
def handle_request():
    service  = request.form["service"]
    location = request.form["location"]
    time     = request.form["time"]
    budget   = request.form["budget"]

    db = get_db()
    cursor = db.cursor()
    cursor.execute(
        "INSERT INTO requests (service, location, time, budget) VALUES (%s, %s, %s, %s)",
        (service, location, time, budget)
    )
    db.commit()
    cursor.close()
    db.close()

    return render_template("results.html", message="Your booking was placed!", back="/")


# ─── ADMIN LOGIN ──────────────────────────────────────────────────────────────
@app.route("/login", methods=["GET", "POST"])
def login():
    error = None
    if request.method == "POST":
        if (request.form["username"] == "Startup" and
                request.form["password"] == "Mahi@9010"):
            session["user"] = "admin"
            return redirect("/admin")
        error = "Invalid credentials. Please try again."
    return render_template("login.html", error=error)


@app.route("/logout")
def logout():
    session.pop("user", None)
    return redirect("/login")


# ─── ADMIN DASHBOARD ──────────────────────────────────────────────────────────
@app.route("/admin")
@admin_required
def admin():
    db = get_db()
    cursor = db.cursor()

    cursor.execute("""
        SELECT r.id, r.service, r.location, r.time, r.budget,
               w.name, r.status, r.rating
        FROM requests r
        LEFT JOIN workers w ON r.worker_id = w.id
        ORDER BY r.id DESC
    """)
    data = cursor.fetchall()

    cursor.execute("SELECT * FROM workers ORDER BY name")
    workers = cursor.fetchall()

    cursor.close()
    db.close()
    return render_template("admin.html", data=data, workers=workers)


# ─── ASSIGN WORKER ────────────────────────────────────────────────────────────
@app.route("/assign", methods=["POST"])
@admin_required
def assign_worker():
    request_id = request.form.get("request_id")
    worker_id  = request.form.get("worker_id")

    db = get_db()
    cursor = db.cursor()
    cursor.execute(
        "UPDATE requests SET worker_id=%s, status='assigned' WHERE id=%s",
        (worker_id, request_id)
    )
    db.commit()
    cursor.close()
    db.close()
    return redirect("/admin")


# ─── DELETE REQUEST ───────────────────────────────────────────────────────────
@app.route("/delete/<int:id>")
@admin_required
def delete(id):
    db = get_db()
    cursor = db.cursor()
    cursor.execute("DELETE FROM requests WHERE id=%s", (id,))
    db.commit()
    cursor.close()
    db.close()
    return redirect("/admin")


# ─── RATE JOB ─────────────────────────────────────────────────────────────────
@app.route("/rate/<int:id>", methods=["POST"])
@admin_required
def rate_job(id):
    rating = request.form.get("rating")
    db = get_db()
    cursor = db.cursor()
    cursor.execute("UPDATE requests SET rating=%s WHERE id=%s", (rating, id))
    db.commit()
    cursor.close()
    db.close()
    return redirect("/admin")


# ─── WORKER REGISTRATION PAGE ─────────────────────────────────────────────────
@app.route("/worker")
def worker_page():
    return render_template("worker.html")


@app.route("/add-worker", methods=["POST"])
def add_worker():
    name     = request.form["name"]
    service  = request.form["service"]
    location = request.form["location"]
    phone    = request.form["phone"]

    db = get_db()
    cursor = db.cursor()

    # prevent duplicate phone registrations
    cursor.execute("SELECT id FROM workers WHERE phone=%s", (phone,))
    if cursor.fetchone():
        cursor.close()
        db.close()
        return render_template("results.html",
                               message="Phone already registered!", back="/worker")

    cursor.execute(
        "INSERT INTO workers (name, service, location, phone) VALUES (%s, %s, %s, %s)",
        (name, service, location, phone)
    )
    db.commit()
    cursor.close()
    db.close()
    return render_template("results.html", message="Worker registered successfully!", back="/worker-login")


# ─── WORKER LOGIN ─────────────────────────────────────────────────────────────
@app.route("/worker-login", methods=["GET", "POST"])
def worker_login():
    error = None
    if request.method == "POST":
        phone = request.form["phone"].strip()
        db = get_db()
        cursor = db.cursor()
        cursor.execute("SELECT id FROM workers WHERE phone=%s", (phone,))
        worker = cursor.fetchone()
        cursor.close()
        db.close()

        if worker:
            return redirect(f"/worker-dashboard/{worker[0]}")
        error = "No worker found with that phone number."
    return render_template("worker_login.html", error=error)


# ─── WORKER DASHBOARD ─────────────────────────────────────────────────────────
@app.route("/worker-dashboard/<int:worker_id>")
def worker_dashboard(worker_id):
    db = get_db()
    cursor = db.cursor()

    cursor.execute("SELECT name FROM workers WHERE id=%s", (worker_id,))
    worker = cursor.fetchone()
    if not worker:
        cursor.close(); db.close()
        return redirect("/worker-login")

    cursor.execute("""
        SELECT r.id, r.service, r.location, r.time, r.budget, r.status
        FROM requests r
        WHERE r.worker_id = %s
        ORDER BY r.id DESC
    """, (worker_id,))
    data = cursor.fetchall()
    cursor.close()
    db.close()

    return render_template("worker_dashboard.html",
                           jobs=data,
                           worker_id=worker_id,
                           worker_name=worker[0])


# ─── JOB ACTIONS ──────────────────────────────────────────────────────────────
@app.route("/accept/<int:id>/<int:worker_id>")
def accept_job(id, worker_id):
    db = get_db()
    cursor = db.cursor()
    cursor.execute("UPDATE requests SET status='accepted' WHERE id=%s AND worker_id=%s", (id, worker_id))
    db.commit()
    cursor.close(); db.close()
    return redirect(f"/worker-dashboard/{worker_id}")


@app.route("/reject/<int:id>/<int:worker_id>")
def reject_job(id, worker_id):
    db = get_db()
    cursor = db.cursor()
    cursor.execute("UPDATE requests SET status='rejected', worker_id=NULL WHERE id=%s AND worker_id=%s", (id, worker_id))
    db.commit()
    cursor.close(); db.close()
    return redirect(f"/worker-dashboard/{worker_id}")


@app.route("/complete/<int:id>/<int:worker_id>")
def complete_job(id, worker_id):
    db = get_db()
    cursor = db.cursor()
    cursor.execute("UPDATE requests SET status='completed' WHERE id=%s AND worker_id=%s", (id, worker_id))
    db.commit()
    cursor.close(); db.close()
    return redirect(f"/worker-dashboard/{worker_id}")


if __name__ == "__main__":
    app.run(debug=True)