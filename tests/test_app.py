import os, tempfile, itertools
os.environ.update(TW_DB=tempfile.mktemp(), TW_PASSWORD="test", TW_MODE="demo")
from fastapi.testclient import TestClient
from backend.app import app, analyse, extract
c = TestClient(app)

def test_flow():
    assert c.get("/api/state").status_code == 401
    h = {"Authorization": "Bearer " + c.post("/api/login", json={"password": "test"}).json()["token"]}
    s = c.get("/api/state", headers=h).json()
    assert len(s["complaints"]) == 108 and len(s["campaigns"]) == 4
    assert len(c.post("/api/decoy", headers=h).json()["campaigns"]) == 4
    assert c.get("/api/verify/SYN-000", headers=h).json()["match"]
    d = {"campaign": s["campaigns"][0]["id"], "state": "Rejected", "reason": ""}
    assert c.post("/api/decide", json=d, headers=h).status_code == 400
    assert c.post("/api/decide", json=d | {"reason": "weak"}, headers=h).status_code == 200
    csv = "ref,date,text\nU1,2026-10-01,call 9876543210"
    assert c.post("/api/upload", content=csv, headers=h).json()["added"] == 1
    assert c.post("/api/upload", content=csv, headers=h).json()["duplicates"] == 1

def test_extract():
    assert extract("pay a@okbank, mail b@x.com. Pay a@okbank.") == [("email", "b@x.com"), ("upi", "a@okbank")]

def test_metrics():
    pairs = lambda gs: {p for g in gs for p in itertools.combinations(sorted(g), 2)}
    truth = pairs([[f"SYN-{k*25+i:03}" for i in range(25)] for k in range(4)])
    got = pairs([x["refs"] for x in analyse()[1]])
    p, r = len(got & truth) / len(got), len(got & truth) / len(truth)
    print(f"\npairwise precision={p:.3f} recall={r:.3f} f1={2*p*r/(p+r):.3f}")

def test_replay_and_stress():
    h = {"Authorization": "Bearer " + c.post("/api/login", json={"password": "test"}).json()["token"]}
    early = c.get("/api/state?asof=2026-09-05", headers=h).json()
    assert all(x["day"] <= "2026-09-05" for x in early["complaints"])
    score = lambda: sum(x["passed"] for x in c.get("/api/stress", headers=h).json())
    assert score() == 4
    assert c.post("/api/shared", json={"value": "gateway@fakebank", "reason": ""}, headers=h).status_code == 400
    c.post("/api/shared", json={"value": "gateway@fakebank", "reason": "payment gateway"}, headers=h)
    assert score() == 5

def test_report_and_reproduce():
    h = {"Authorization": "Bearer " + c.post("/api/login", json={"password": "test"}).json()["token"]}
    cid = c.get("/api/state", headers=h).json()["campaigns"][0]["id"]
    r = c.get(f"/api/report/{cid}", headers=h)
    assert r.content.startswith(b"%PDF")
    assert c.get(f"/api/runs/{r.headers['X-Run-Id']}/reproduce", headers=h).json()["match"]
    assert c.get("/api/runs/999/reproduce", headers=h).status_code == 404
