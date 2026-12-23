import os
import re
import secrets
import sqlite3
import threading
import time
from functools import wraps
from pathlib import Path

from flask import Flask, jsonify, redirect, request, send_from_directory, session

# ---------- 设置 ----------
LOCKERS = {1: 17}            # 柜号: GPIO 引脚。多一个柜子就多加一项，例如 {1: 17, 2: 27}
RELAY_ACTIVE_HIGH = True     # 如果继电器的动作是反的（一启动就吸合），改成 False
UNLOCK_SECONDS = 3           # 开锁几秒后自动断电
DURATIONS = [2, 30, 60, 120] # 可以借多少分钟（2 分钟是演示用的）
REMIND_SECONDS = 5 * 60      # 剩下 5 分钟时开始提醒
CHECK_SECONDS = 5 * 60       # 后台每 5 分钟检查一次超时
PORT = 8000

BASE = Path(__file__).resolve().parent
FRONTEND = BASE.parent / "frontend"
DB = BASE / "locker.db"

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY") or secrets.token_hex(32)
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"


def t(zh, en):
    """根据网页选的语言（存在 cookie 里），返回中文或英文。"""
    return en if request.cookies.get("lang") == "en" else zh


# ---------- 继电器 ----------
relays = {}
try:
    from gpiozero import DigitalOutputDevice

    for number, pin in LOCKERS.items():
        relays[number] = DigitalOutputDevice(
            pin, active_high=RELAY_ACTIVE_HIGH, initial_value=False
        )
    SIMULATED = False
except Exception as error:
    SIMULATED = True
    print(f"[模拟模式] 没有连上 GPIO，不会真的开柜：{error}")


def open_locker(number):
    """继电器吸合几秒，然后自动断开。"""
    if SIMULATED:
        print(f"[模拟模式] {number} 号柜打开 {UNLOCK_SECONDS} 秒")
    else:
        relays[number].blink(on_time=UNLOCK_SECONDS, off_time=0, n=1)


# ---------- 数据库 ----------
def query(sql, args=()):
    """执行一句 SQL，返回查到的所有行。"""
    db = sqlite3.connect(DB, timeout=10)
    db.row_factory = sqlite3.Row
    try:
        with db:
            return db.execute(sql, args).fetchall()
    finally:
        db.close()


def init_db():
    query("""
        CREATE TABLE IF NOT EXISTS loans (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            student_id TEXT NOT NULL,
            locker INTEGER NOT NULL,
            borrowed_at INTEGER NOT NULL,
            due_at INTEGER NOT NULL,
            returned_at INTEGER,
            status TEXT NOT NULL DEFAULT 'borrowed'
        )
    """)
    # 同一个柜子同时只能有一条没归还的记录
    query("""
        CREATE UNIQUE INDEX IF NOT EXISTS one_active_loan
        ON loans (locker) WHERE returned_at IS NULL
    """)


def mark_overdue():
    query(
        "UPDATE loans SET status = 'overdue' "
        "WHERE returned_at IS NULL AND due_at < ?",
        (int(time.time()),),
    )


def check_overdue_forever():
    while True:
        try:
            mark_overdue()
        except sqlite3.Error as error:
            print(f"检查超时失败：{error}")
        time.sleep(CHECK_SECONDS)


# ---------- 登录 ----------
def login_required(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        if "student_id" not in session:
            return jsonify(error=t("请先登录", "Please log in first")), 401
        return view(*args, **kwargs)
    return wrapper


@app.get("/login")
def login_page():
    return send_from_directory(FRONTEND, "login.html")


@app.post("/login")
def login():
    student_id = request.form.get("student_id", "").strip().upper()
    if not re.fullmatch(r"[A-Z0-9]{5,12}", student_id):
        return redirect("/login?error=1")
    session["student_id"] = student_id
    return redirect("/")


@app.post("/logout")
def logout():
    session.clear()
    return redirect("/login")


# ---------- 页面 ----------
@app.get("/")
def index_page():
    if "student_id" not in session:
        return redirect("/login")
    return send_from_directory(FRONTEND, "index.html")


@app.get("/borrow")
def borrow_page():
    if "student_id" not in session:
        return redirect("/login")
    return send_from_directory(FRONTEND, "borrow.html")


@app.get("/lang.js")
def lang_js():
    return send_from_directory(FRONTEND, "lang.js")


# ---------- API ----------
@app.get("/api/status")
@login_required
def status():
    now = int(time.time())
    active = query("SELECT * FROM loans WHERE returned_at IS NULL ORDER BY due_at")
    busy = {row["locker"] for row in active}

    loans = []
    for row in active:
        if row["student_id"] != session["student_id"]:
            continue
        left = row["due_at"] - now
        if left < 0:
            state = "overdue"
        elif left <= REMIND_SECONDS:
            state = "soon"
        else:
            state = "borrowed"
        loans.append({
            "id": row["id"],
            "locker": row["locker"],
            "due_at": row["due_at"],
            "seconds_left": left,
            "state": state,
        })

    return jsonify(
        student_id=session["student_id"],
        simulated=SIMULATED,
        durations=DURATIONS,
        lockers=[{"number": n, "free": n not in busy} for n in LOCKERS],
        loans=loans,
    )


@app.post("/api/borrow")
@login_required
def borrow():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        data = {}
    locker = data.get("locker")
    minutes = data.get("minutes")
    if type(locker) is not int or locker not in LOCKERS:
        return jsonify(error=t("没有这个柜子", "This locker does not exist")), 400
    if type(minutes) is not int or minutes not in DURATIONS:
        return jsonify(error=t("借用时长不对", "Invalid duration")), 400

    now = int(time.time())
    try:
        query(
            "INSERT INTO loans (student_id, locker, borrowed_at, due_at) "
            "VALUES (?, ?, ?, ?)",
            (session["student_id"], locker, now, now + minutes * 60),
        )
    except sqlite3.IntegrityError:
        return jsonify(error=t("这个柜子已经被借走了", "This locker is already borrowed")), 409

    open_locker(locker)
    return jsonify(message=t(
        f"{locker} 号柜已打开，请在 {UNLOCK_SECONDS} 秒内拉开柜门",
        f"Locker {locker} is unlocked. Please open the door within {UNLOCK_SECONDS} seconds.",
    ))


@app.post("/api/return/<int:loan_id>")
@login_required
def return_loan(loan_id):
    # 只能归还自己的、还没归还的记录
    rows = query(
        "SELECT locker FROM loans "
        "WHERE id = ? AND student_id = ? AND returned_at IS NULL",
        (loan_id, session["student_id"]),
    )
    if not rows or rows[0]["locker"] not in LOCKERS:
        return jsonify(error=t("找不到这条借用记录", "Loan not found")), 404

    locker = rows[0]["locker"]
    open_locker(locker)
    query(
        "UPDATE loans SET returned_at = ?, status = 'returned' WHERE id = ?",
        (int(time.time()), loan_id),
    )
    return jsonify(message=t(
        f"{locker} 号柜已打开，请放回物品并关好柜门",
        f"Locker {locker} is unlocked. Please put the item back and close the door.",
    ))


if __name__ == "__main__":
    init_db()
    threading.Thread(target=check_overdue_forever, daemon=True).start()
    app.run(host="0.0.0.0", port=PORT)
