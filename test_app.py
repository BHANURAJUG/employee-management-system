import os
os.environ.update(DATABASE_URL="sqlite:///test.db", SECRET_KEY="t" * 40, DEMO_PASSWORD="Test-only-pass-123")
if os.path.exists("test.db"): os.remove("test.db")
from fastapi.testclient import TestClient
from app import app
c = TestClient(app)
def login(n, p="Test-only-pass-123"): return c.post("/api/login", json={"email": n + "@demo.com", "password": p})
def auth(n): return {"Authorization": "Bearer " + login(n).json()["token"]}
def test_permissions():
    m, e, hr = auth("meera"), auth("john"), auth("ravi")
    assert c.get("/api/employees").status_code == 401
    assert c.post("/api/employees", json={}, headers=e).status_code == 403
    assert all("salary" not in x for x in c.get("/api/employees", headers=m).json() if x["email"] != "meera@demo.com")
    assert c.put("/api/employees/2", json={"salary": 999999}, headers=hr).status_code == 403
    assert c.put("/api/employees/1", json={"password": "Another-pass-123"}, headers=hr).status_code == 403
def test_password_change_ends_session():
    e, a = auth("sana"), auth("asha")
    assert c.put("/api/employees/5", json={"password": "Another-pass-123"}, headers=a).status_code == 200
    assert c.get("/api/dashboard", headers=e).status_code == 401
def test_lockout():
    for _ in range(5): assert login("vikram", "wrong").status_code == 401
    assert login("vikram").status_code == 429
