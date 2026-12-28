import os, hmac, hashlib, json, time, base64, secrets
from datetime import date, datetime, timedelta
from fastapi import FastAPI, Depends, HTTPException, Header, Request
from fastapi.staticfiles import StaticFiles
from sqlalchemy import create_engine, String, ForeignKey, UniqueConstraint, select
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column as col, Session

URL = os.getenv("DATABASE_URL", "sqlite:///ems.db")
engine = create_engine(URL)
SECRET = os.getenv("SECRET_KEY", "").encode()
if len(SECRET) < 32: raise RuntimeError("Set SECRET_KEY to at least 32 random characters")
FAILS: dict[str, list[float]] = {}  # per process; use Redis if you run several workers

class Base(DeclarativeBase): pass
class Employee(Base):
    __tablename__ = "employees"
    id: Mapped[int] = col(primary_key=True)
    name: Mapped[str]; email: Mapped[str] = col(String(120), unique=True)
    password: Mapped[str]; role: Mapped[str]; department: Mapped[str]
    designation: Mapped[str]; salary: Mapped[float]; status: Mapped[str]; joined: Mapped[date]
class Attendance(Base):
    __tablename__ = "attendance"
    __table_args__ = (UniqueConstraint("employee_id", "day"),)
    id: Mapped[int] = col(primary_key=True)
    employee_id: Mapped[int] = col(ForeignKey("employees.id"))
    day: Mapped[date]; check_in: Mapped[datetime]; check_out: Mapped[datetime | None]
class Leave(Base):
    __tablename__ = "leaves"
    id: Mapped[int] = col(primary_key=True)
    employee_id: Mapped[int] = col(ForeignKey("employees.id"))
    kind: Mapped[str]; start: Mapped[date]; end: Mapped[date]; status: Mapped[str]
class Task(Base):
    __tablename__ = "tasks"
    id: Mapped[int] = col(primary_key=True)
    employee_id: Mapped[int] = col(ForeignKey("employees.id"))
    title: Mapped[str]; due: Mapped[date]; priority: Mapped[str]; status: Mapped[str]
class Audit(Base):
    __tablename__ = "audit"
    id: Mapped[int] = col(primary_key=True)
    user_id: Mapped[int]; action: Mapped[str]; at: Mapped[datetime]

def hashpw(p, salt=None):
    salt = salt or secrets.token_hex(16)
    return salt + "$" + hashlib.scrypt(p.encode(), salt=salt.encode(), n=16384, r=8, p=1).hex()
def sign(b): return hmac.new(SECRET, b, hashlib.sha256).hexdigest()
def db():
    with Session(engine) as s: yield s
def me(authorization: str = Header(""), s: Session = Depends(db)):
    try:
        body, sig = authorization.removeprefix("Bearer ").split(".")
        assert hmac.compare_digest(sig, sign(body.encode()))
        d = json.loads(base64.urlsafe_b64decode(body))
        assert d["exp"] > time.time()
        u = s.get(Employee, d["id"]); assert u and u.status == "Active"
        assert hmac.compare_digest(d["v"], sign(u.password.encode()))  # password change ends old sessions
        return u
    except Exception: raise HTTPException(401, "Please sign in again")
def need(ok):
    if not ok: raise HTTPException(403, "You don't have permission")
def log(s, u, a): s.add(Audit(user_id=u.id, action=a, at=datetime.now()))
def row(o): return {c.name: getattr(o, c.name) for c in o.__table__.columns if c.name != "password"}
def visible(s, u):
    q = select(Employee)
    if u.role == "manager": q = q.where(Employee.department == u.department)
    if u.role == "employee": q = q.where(Employee.id == u.id)
    return {e.id: e for e in s.scalars(q)}

app = FastAPI(title="Workforce", docs_url=None, redoc_url=None, openapi_url=None)
@app.middleware("http")
async def headers(request: Request, call_next):
    r = await call_next(request)
    r.headers.update({"Content-Security-Policy": "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
        "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "Strict-Transport-Security": "max-age=31536000"})
    if request.url.path.startswith("/api/"): r.headers["Cache-Control"] = "no-store"
    return r
HR = ("admin", "hr"); LEADS = ("admin", "hr", "manager")
QUOTA = {"sick": 10, "casual": 10, "annual": 20, "unpaid": 365}

@app.post("/api/login")
def login(d: dict, request: Request, s: Session = Depends(db)):
    email, password = str(d.get("email", "")).strip().lower()[:120], str(d.get("password", ""))[:128]
    keys = ["e:" + email, "ip:" + (request.client.host if request.client else "?")]
    now = time.time()
    for k in keys: FAILS[k] = [t for t in FAILS.get(k, []) if now - t < 900]
    if len(FAILS[keys[0]]) >= 5 or len(FAILS[keys[1]]) >= 30: raise HTTPException(429, "Too many attempts. Try again in 15 minutes")
    u = s.scalar(select(Employee).where(Employee.email == email))
    good = hmac.compare_digest(u.password if u else DUMMY, hashpw(password, (u.password if u else DUMMY).split("$")[0]))
    if not (u and good and u.status == "Active"):
        for k in keys: FAILS[k].append(now)
        log(s, u or Employee(id=0), "failed login"); s.commit()
        raise HTTPException(401, "Wrong email or password")
    FAILS.pop(keys[0], None)
    body = base64.urlsafe_b64encode(json.dumps({"id": u.id, "v": sign(u.password.encode()), "exp": now + 3600}).encode())
    log(s, u, "login"); s.commit()
    return {"token": body.decode() + "." + sign(body), "user": row(u)}

DUMMY = hashpw(secrets.token_hex(16))
def clean_employee(d, u, old=None):
    keys = ["name", "email", "role", "department", "designation", "salary", "status", "joined"]
    v = {k: d[k] for k in keys if d.get(k) not in (None, "")}
    if not old and len(v) < len(keys): raise HTTPException(422, "All fields are required")
    try:
        if "salary" in v: v["salary"] = float(v["salary"]); assert v["salary"] >= 0
        if "joined" in v: v["joined"] = date.fromisoformat(v["joined"])
        assert v.get("role", "employee") in ("admin", "hr", "manager", "employee")
        assert v.get("status", "Active") in ("Active", "Inactive", "Resigned")
    except Exception: raise HTTPException(422, "Check salary, date, role and status")
    if "email" in v: v["email"] = str(v["email"]).strip().lower()
    mine = bool(old) and old.id == u.id
    if mine: need(all(v.get(k, getattr(old, k)) == getattr(old, k) for k in ("role", "status", "salary")))
    elif u.role != "admin":  # HR manages only employees and team managers
        need(v.get("role", "employee") in ("employee", "manager") and (not old or old.role in ("employee", "manager")))
    if d.get("password"):
        if len(d["password"]) < 12 or len(d["password"]) > 128: raise HTTPException(422, "Password needs 12 to 128 characters")
        v["password"] = hashpw(d["password"])
    elif not old: raise HTTPException(422, "Password is required")
    return v

@app.get("/api/employees")
def employees(u=Depends(me), s=Depends(db)):
    out = [row(e) for e in visible(s, u).values()]
    if u.role == "manager":
        for e in out:
            if e["id"] != u.id: del e["salary"]
    return out
@app.post("/api/employees")
def add_employee(d: dict, u=Depends(me), s=Depends(db)):
    need(u.role in HR); v = clean_employee(d, u)
    if s.scalar(select(Employee).where(Employee.email == v["email"])): raise HTTPException(409, "Email already used")
    e = Employee(**v); s.add(e); log(s, u, "add employee " + e.email); s.commit(); return row(e)
@app.put("/api/employees/{i}")
def edit_employee(i: int, d: dict, u=Depends(me), s=Depends(db)):
    need(u.role in HR); e = s.get(Employee, i)
    if not e: raise HTTPException(404, "Not found")
    v = clean_employee(d, u, e)
    if s.scalar(select(Employee).where(Employee.email == v.get("email"), Employee.id != i)): raise HTTPException(409, "Email already used")
    for k, x in v.items(): setattr(e, k, x)
    log(s, u, f"edit employee {i}"); s.commit(); return row(e)
# "Delete" deactivates, so payroll and attendance history survive.
@app.delete("/api/employees/{i}")
def remove_employee(i: int, u=Depends(me), s=Depends(db)):
    need(u.role == "admin" and i != u.id); e = s.get(Employee, i)
    if not e: raise HTTPException(404, "Not found")
    e.status = "Inactive"; log(s, u, f"deactivate {i}"); s.commit(); return {"ok": True}

def listing(model, u, s):
    people = visible(s, u)
    return [row(x) | {"employee": people[x.employee_id].name}
            for x in s.scalars(select(model).order_by(model.id.desc())) if x.employee_id in people]
@app.get("/api/attendance")
def attendance(u=Depends(me), s=Depends(db)):
    out = listing(Attendance, u, s)
    for a in out: a["hours"] = round((a["check_out"] - a["check_in"]).total_seconds() / 3600, 2) if a["check_out"] else None
    return out
@app.post("/api/clock")
def clock(u=Depends(me), s=Depends(db)):
    now = datetime.now()
    a = s.scalar(select(Attendance).where(Attendance.employee_id == u.id, Attendance.day == now.date()))
    if not a: s.add(Attendance(employee_id=u.id, day=now.date(), check_in=now)); msg = "Checked in"
    elif not a.check_out: a.check_out = now; msg = "Checked out"
    else: raise HTTPException(409, "Already checked out today")
    log(s, u, msg); s.commit(); return {"message": msg}

@app.get("/api/leaves")
def leaves(u=Depends(me), s=Depends(db)): return listing(Leave, u, s)
def used(s, emp, kind, year):
    q = select(Leave).where(Leave.employee_id == emp, Leave.kind == kind, Leave.status != "Rejected")
    return sum((l.end - l.start).days + 1 for l in s.scalars(q) if l.start.year == year)
@app.post("/api/leaves")
def apply_leave(d: dict, u=Depends(me), s=Depends(db)):
    try:
        kind, a, b = d["kind"], date.fromisoformat(d["start"]), date.fromisoformat(d["end"])
        assert kind in QUOTA and a <= b and a.year == b.year
    except Exception: raise HTTPException(422, "Choose valid dates within one year")
    if used(s, u.id, kind, a.year) + (b - a).days + 1 > QUOTA[kind]: raise HTTPException(409, "Not enough leave balance")
    q = select(Leave).where(Leave.employee_id == u.id, Leave.status != "Rejected", Leave.start <= b, Leave.end >= a)
    if s.scalar(q): raise HTTPException(409, "Overlaps an existing request")
    s.add(Leave(employee_id=u.id, kind=kind, start=a, end=b, status="Pending")); log(s, u, "apply leave"); s.commit()
    return {"ok": True}
@app.put("/api/leaves/{i}/{status}")
def decide(i: int, status: str, u=Depends(me), s=Depends(db)):
    l = s.get(Leave, i)
    need(u.role in LEADS and l and l.employee_id in visible(s, u) and l.employee_id != u.id)
    if status not in ("Approved", "Rejected") or l.status != "Pending": raise HTTPException(409, "Already decided")
    l.status = status; log(s, u, f"{status} leave {i}"); s.commit(); return {"ok": True}

@app.get("/api/tasks")
def tasks(u=Depends(me), s=Depends(db)):
    out = listing(Task, u, s)
    for t in out:
        if t["status"] != "Completed" and t["due"] < date.today(): t["status"] = "Overdue"
    return out
@app.post("/api/tasks")
def add_task(d: dict, u=Depends(me), s=Depends(db)):
    need(u.role in ("admin", "manager"))
    try:
        t = Task(employee_id=int(d["employee_id"]), title=d["title"].strip(), due=date.fromisoformat(d["due"]),
                 priority=d.get("priority") or "Medium", status="Pending"); assert t.title
    except Exception: raise HTTPException(422, "Employee, title and due date are required")
    need(t.employee_id in visible(s, u)); s.add(t); log(s, u, "assign task"); s.commit(); return {"ok": True}
@app.put("/api/tasks/{i}/{status}")
def move_task(i: int, status: str, u=Depends(me), s=Depends(db)):
    t = s.get(Task, i); need(t and t.employee_id in visible(s, u))
    if status not in ("Pending", "In Progress", "Completed"): raise HTTPException(422, "Bad status")
    t.status = status; log(s, u, f"task {i} {status}"); s.commit(); return {"ok": True}

@app.get("/api/payroll/{month}")
def payroll(month: str, u=Depends(me), s=Depends(db)):
    try: first = date.fromisoformat(month + "-01")
    except ValueError: raise HTTPException(422, "Month must be YYYY-MM")
    last = (first + timedelta(32)).replace(day=1) - timedelta(1)
    people = visible(s, u) if u.role in HR else {u.id: u}
    att = list(s.scalars(select(Attendance).where(Attendance.day.between(first, last))))
    lv = list(s.scalars(select(Leave).where(Leave.kind == "unpaid", Leave.status == "Approved", Leave.start <= last, Leave.end >= first)))
    out = []
    for e in people.values():
        if e.status != "Active" or e.joined > last: continue
        ot = sum(max((a.check_out - a.check_in).total_seconds() / 3600 - 8, 0) for a in att if a.employee_id == e.id and a.check_out)
        days = sum((min(l.end, last) - max(l.start, first)).days + 1 for l in lv if l.employee_id == e.id)
        pay, cut = round(ot * e.salary / 176 * 1.5, 2), round(min(days * e.salary / 30, e.salary), 2)
        out.append({"employee_id": e.id, "employee": e.name, "basic": e.salary, "overtime": pay, "deduction": cut, "net": round(e.salary + pay - cut, 2)})
    return out

@app.get("/api/dashboard")
def dashboard(u=Depends(me), s=Depends(db)):
    people = visible(s, u); active = [e for e in people.values() if e.status == "Active"]
    ts = tasks(u, s); ids = {e.id for e in active}
    present = sum(1 for a in s.scalars(select(Attendance).where(Attendance.day == date.today())) if a.employee_id in ids)
    depts, rank = {}, []
    for e in active:
        depts[e.department] = depts.get(e.department, 0) + 1
        mine = [t for t in ts if t["employee_id"] == e.id]
        if mine: rank.append({"name": e.name, "rate": round(100 * sum(t["status"] == "Completed" for t in mine) / len(mine))})
    return {"total": len(people), "active": len(active), "attendance": round(100 * present / max(len(active), 1)),
            "completion": round(100 * sum(t["status"] == "Completed" for t in ts) / max(len(ts), 1)),
            "overdue": sum(t["status"] == "Overdue" for t in ts), "departments": depts,
            "ranking": sorted(rank, key=lambda r: -r["rate"])}

def seed():
    Base.metadata.create_all(engine)
    with Session(engine) as s:
        if s.scalar(select(Employee)): return
        demo, email, pw = os.getenv("DEMO_PASSWORD"), os.getenv("ADMIN_EMAIL"), os.getenv("ADMIN_PASSWORD")
        if demo:  # local testing only
            people = [("Asha Rao","admin","HR"),("Ravi Kumar","hr","HR"),("Meera Iyer","manager","Engineering"),
                      ("John Paul","employee","Engineering"),("Sana Ali","employee","Engineering"),("Vikram Das","employee","Sales")]
            for n, r, dep in people:
                s.add(Employee(name=n, email=n.split()[0].lower()+"@demo.com", password=hashpw(demo), role=r,
                      department=dep, designation=r.title(), salary=60000, status="Active", joined=date(2025, 6, 1)))
            s.flush()
            for i, (title, off, st) in enumerate([("Fix login bug",-2,"Pending"),("Write API docs",5,"In Progress"),("Release notes",-1,"Completed")]):
                s.add(Task(employee_id=4 + i % 2, title=title, due=date.today()+timedelta(off), priority="Medium", status=st))
            s.commit()
        elif email and pw and len(pw) >= 12:
            s.add(Employee(name="Administrator", email=email.lower(), password=hashpw(pw), role="admin", department="HR",
                  designation="Admin", salary=0, status="Active", joined=date.today())); s.commit()
        else: raise RuntimeError("First run: set ADMIN_EMAIL and ADMIN_PASSWORD (12+ characters)")
seed()
app.mount("/", StaticFiles(directory=os.path.join(os.path.dirname(__file__), "static"), html=True))
