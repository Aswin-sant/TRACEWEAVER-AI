import csv, hashlib, io, itertools, json, os, re, secrets, sqlite3
from datetime import date, datetime, timedelta, timezone
from difflib import SequenceMatcher
from pathlib import Path
import networkx as nx
from fastapi import FastAPI, Header, HTTPException, Request, Depends
from fastapi.responses import FileResponse, Response
from html import escape
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate

ROOT = Path(__file__).resolve().parent.parent
MODE = os.getenv("TW_MODE", "demo")  # demo | live; separate database files
DB = os.getenv("TW_DB", str(ROOT / f"traceweaver_{MODE}.db"))
PASSWORD = os.getenv("TW_PASSWORD")
TOKENS = set()
PATTERNS = {"email": r"[\w.+-]+@[\w-]+\.[a-z]{2,}", "upi": r"(?<![\w.+-])[\w.-]+@[a-z]+\b(?!\.\w)",
            "domain": r"(?:https?://|www\.)([\w-]+(?:\.[\w-]+)+)", "ip": r"\b(?:\d{1,3}\.){3}\d{1,3}\b",
            "phone": r"(?<!\d)(?:\+91[- ]?)?[6-9]\d{9}(?!\d)", "social": r"(?<![\w.])@[a-z0-9_]{4,}"}
STRONG = {"domain", "upi", "email", "phone", "social"}  # IPs are never enough: hosting is shared

def now(): return datetime.now(timezone.utc).isoformat(timespec="seconds")
def sha(s): return hashlib.sha256(s.encode()).hexdigest()
def extract(text):
    t = text.lower()
    return sorted({(k, m) for k, p in PATTERNS.items() for m in re.findall(p, t)})

def db():
    c = sqlite3.connect(DB); c.row_factory = sqlite3.Row
    c.executescript("""create table if not exists complaints(ref text primary key, day text, body text, hash text, synthetic int);
    create table if not exists decisions(id integer primary key, campaign text, state text, reason text, who text, at text);
    create table if not exists shared(value text primary key, reason text, who text, at text);
    create table if not exists runs(id integer primary key, at text, who text, inputs text, output text);""")
    return c

def add(c, ref, day, body):
    date.fromisoformat(day)
    if not ref or not body: raise ValueError("ref and text are required")
    return c.execute("insert or ignore into complaints values(?,?,?,?,?)", (ref, day, body, sha(body), int(MODE == "demo"))).rowcount

def seed():
    if MODE != "demo": return
    with db() as c:
        if c.execute("select 1 from complaints").fetchone(): return
        n = 0
        for k, name in enumerate(["kyc", "parcel", "jobs", "loan"]):
            for i in range(25):
                gen = i // 9
                url = f"http://{name}-verify{gen or ''}.example"
                pay = f"{name}pay{(i + 4) // 10}@fakebank"
                body = f"Victim was sent {url} and asked to pay {pay}. Server seen at 203.0.113.{10 + k}."
                if i == 24: body = f"Victim visited http://{name}-verlfy.example and lost money."
                add(c, f"SYN-{n:03}", str(date(2026, 9, 1) + timedelta(days=i * 2 + k)), body); n += 1
        for i in range(8):  # benign decoys on the same hosting
            add(c, f"SYN-{n:03}", "2026-10-05", f"Delivery delay at http://honest-shop{i}.example, host 203.0.113.10."); n += 1

def analyse(asof=None, rows=None, shared=None):
    with db() as c:
        if rows is None: rows = c.execute("select * from complaints order by day, ref").fetchall()
        rows = [dict(r) for r in rows if not asof or r["day"] <= asof]
        if shared is None: shared = {r["value"] for r in c.execute("select value from shared")}
        hist = [dict(r) for r in c.execute("select * from decisions order by id")]
    g, seen = nx.Graph(), {}
    for r in rows:
        g.add_node(r["ref"]); r["indicators"] = extract(r["body"])
        for kind, val in r["indicators"]:
            seen.setdefault((kind, val), []).append(r)
    for (kind, _), rs in seen.items():
        if kind in STRONG and _ not in shared:
            for a, b in zip(rs, rs[1:]): g.add_edge(a["ref"], b["ref"])
    groups = [s for s in nx.connected_components(g) if len(s) > 1]
    camps = []
    for s in sorted(groups, key=min):
        mine = [r for r in rows if r["ref"] in s]
        cid = "C-" + sha(min(s))[:6]  # stable while the earliest ref stays
        links, against, leads = [], [], []
        for (kind, val), rs in seen.items():
            inside = [r["ref"] for r in rs if r["ref"] in s]
            if not inside: continue
            outside = [r["ref"] for r in rs if r["ref"] not in s]
            item = {"type": kind, "value": val, "refs": inside, "first": rs[0]["day"], "last": rs[-1]["day"]}
            if val in shared: against.append({"text": f"{val} is marked as a shared service, so it links nothing.", "refs": inside})
            if kind in STRONG and val not in shared and len(inside) > 1: links.append(item)
            if kind == "ip" and outside:
                against.append({"text": f"IP {val} also appears in {len(outside)} unlinked complaints. Shared hosting does not show a connection.", "refs": outside})
        domains = {v for r in mine for k, v in r["indicators"] if k == "domain"}
        for (kind, val), rs in seen.items():
            if kind == "domain" and val not in domains:
                near = [d for d in domains if SequenceMatcher(None, d, val).ratio() > .9 and not val.startswith("honest")]
                if near: leads.append({"value": val, "why": f"Spelling resembles {near[0]}; similarity only, unverified", "refs": [r["ref"] for r in rs]})
        if len(links) < 2: against.append({"text": "Rests on a single repeated indicator.", "refs": sorted(s)})
        if not any(l["type"] == "upi" for l in links): against.append({"text": "No repeated payment identifier.", "refs": sorted(s)})
        types = {l["type"] for l in links}
        support = "Strong support" if len(types) > 1 and len(links) > 2 else "Moderate support" if len(links) > 1 else "Low support"
        ask = {"upi": "Confirm the payment ID holder through authorised channels", "domain": "Get registration and DNS history"}
        gaps = [f"{ask[l['type']]}: {l['value']}" for l in links if l["type"] in ask]
        gaps.append("All links come from complaint text. Seek an independent source.")
        own = [d for d in hist if d["campaign"] == cid]
        camps.append({"id": cid, "refs": sorted(s), "links": sorted(links, key=lambda x: x["first"]), "against": against,
                      "leads": leads, "gaps": gaps, "support": support, "state": own[-1]["state"] if own else "Proposed", "history": own})
    return rows, camps

app = FastAPI(title="TraceWeaver AI")
def user(authorization: str = Header("")):
    if authorization.removeprefix("Bearer ") not in TOKENS: raise HTTPException(401, "Sign in first")
    return "investigator"

@app.get("/")
def home(): return FileResponse(ROOT / "frontend" / "index.html")

@app.post("/api/login")
def login(d: dict):
    if not PASSWORD or not secrets.compare_digest(str(d.get("password", "")).encode(), PASSWORD.encode()):
        raise HTTPException(401, "Wrong password, or TW_PASSWORD is not set")
    t = secrets.token_urlsafe(24); TOKENS.add(t); return {"token": t}

@app.get("/api/state", dependencies=[Depends(user)])
def state(asof: str | None = None):
    rows, camps = analyse(asof); return {"mode": MODE, "complaints": rows, "campaigns": camps}

@app.post("/api/upload", dependencies=[Depends(user)])
async def upload(req: Request):
    raw = await req.body()
    if len(raw) > 2_000_000: raise HTTPException(413, "File exceeds 2 MB")
    try:
        rows = list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))
        with db() as c: n = sum(add(c, r["ref"], r["date"], r["text"]) for r in rows)
    except Exception as e: raise HTTPException(400, f"CSV needs ref,date(YYYY-MM-DD),text. {e}")
    return {"added": n, "duplicates": len(rows) - n}

@app.post("/api/decoy", dependencies=[Depends(user)])
def decoy():
    if MODE != "demo": raise HTTPException(403, "Simulation is demo only")
    with db() as c: add(c, "SIM-" + secrets.token_hex(3), str(date.today()), "Simulated: http://honest-bakery.example, host 203.0.113.11.")
    return state()

@app.get("/api/verify/{ref}", dependencies=[Depends(user)])
def verify(ref: str):
    with db() as c: r = c.execute("select * from complaints where ref=?", (ref,)).fetchone()
    if not r: raise HTTPException(404, "No such complaint")
    return {"ref": ref, "stored": r["hash"], "match": sha(r["body"]) == r["hash"]}

@app.post("/api/decide")
def decide(d: dict, who: str = Depends(user)):
    states = ["Proposed", "Pending review", "Requires further evidence", "Accepted for further investigation", "Rejected", "Unresolved", "Closed"]
    reason = str(d.get("reason", "")).strip()
    if d.get("state") not in states or not reason or d.get("campaign") not in [x["id"] for x in analyse()[1]]:
        raise HTTPException(400, "Choose a campaign and state, and give a reason")
    with db() as c: c.execute("insert into decisions(campaign,state,reason,who,at) values(?,?,?,?,?)", (d["campaign"], d["state"], reason, who, now()))
    return {"ok": True}

@app.post("/api/shared")
def mark(d: dict, who: str = Depends(user)):
    value, reason = str(d.get("value", "")).strip().lower(), str(d.get("reason", "")).strip()
    if not value or not reason: raise HTTPException(400, "Give the identifier and a reason")
    with db() as c: c.execute("insert or replace into shared values(?,?,?,?)", (value, reason, who, now()))
    return {"ok": True}

CASES = [("Same hosting IP, different sites", "http://a.example 203.0.113.9", "http://b.example 203.0.113.9", False),
    ("Look-alike domains only", "http://my-bank.example", "http://my-bamk.example", False),
    ("Same day, nothing in common", "lost money online", "parcel never came", False),
    ("Two shops, one payment gateway ID", "http://c.example pay gateway@fakebank", "http://d.example pay gateway@fakebank", False),
    ("One payment ID, changed website", "http://e.example pay mule@fakebank", "http://f.example pay mule@fakebank", True)]

@app.get("/api/stress", dependencies=[Depends(user)])
def stress():
    out = []
    for name, a, b, expected in CASES:  # in memory only; never stored as evidence
        linked = bool(analyse(rows=[{"ref": r, "day": "2026-01-01", "body": t} for r, t in (("T1", a), ("T2", b))])[1])
        out.append({"name": name, "expected": expected, "linked": linked, "passed": linked == expected})
    return out

VERSION = "rules-1"  # change whenever linking or counter-rules change
def digest(camps):
    keep = [{k: x[k] for k in ("id", "refs", "links", "against", "leads", "support", "gaps")} for x in camps]
    return sha(json.dumps(keep, sort_keys=True))

def record(who):
    with db() as c:
        inputs = {"version": VERSION, "records": {r["ref"]: r["hash"] for r in c.execute("select ref,hash from complaints")},
                  "shared": sorted(r["value"] for r in c.execute("select value from shared"))}
    rows, camps = replay(inputs)
    with db() as c:
        rid = c.execute("insert into runs(at,who,inputs,output) values(?,?,?,?)", (now(), who, json.dumps(inputs), digest(camps))).lastrowid
    return rid, rows, camps

def replay(inputs):
    with db() as c: rows = c.execute("select * from complaints order by day, ref").fetchall()
    rows = [r for r in rows if r["ref"] in inputs["records"]]
    if len(rows) != len(inputs["records"]) or any(sha(r["body"]) != inputs["records"][r["ref"]] for r in rows):
        raise HTTPException(409, "Recorded inputs are missing or changed")
    return analyse(rows=rows, shared=set(inputs["shared"]))

@app.get("/api/runs/{rid}/reproduce", dependencies=[Depends(user)])
def reproduce(rid: int):
    with db() as c: r = c.execute("select * from runs where id=?", (rid,)).fetchone()
    if not r: raise HTTPException(404, "No such run")
    inputs = json.loads(r["inputs"])
    if inputs["version"] != VERSION: raise HTTPException(409, "Run used a different algorithm version")
    return {"run": rid, "match": digest(replay(inputs)[1]) == r["output"]}

@app.get("/api/report/{cid}")
def report(cid: str, who: str = Depends(user)):
    rid, rows, camps = record(who)
    k = next((x for x in camps if x["id"] == cid), None)
    if not k: raise HTTPException(404, "No such campaign")
    st, buf = getSampleStyleSheet(), io.BytesIO()
    story = []
    def add_lines(title, lines):
        story.append(Paragraph(title, st["Heading2"]))
        story.extend(Paragraph(escape(x), st["BodyText"]) for x in lines or ["None recorded."])
    add_lines(f"TraceWeaver report {cid}", [f"{'SYNTHETIC DEMO DATA. ' if MODE == 'demo' else ''}Run {rid}, {VERSION}, {now()}.", f"Support label: {k['support']}. This is a hypothesis, not proof of wrongdoing."])
    add_lines("Rule-based analysis: supporting links", [f"{l['type']} {l['value']}, {l['first']} to {l['last']}: {', '.join(l['refs'])}" for l in k["links"]])
    add_lines("Rule-based analysis: counter-points", [a["text"] for a in k["against"]])
    add_lines("Evidence still needed", k["gaps"])
    add_lines("Investigator decisions", [f"{d['at']} {d['who']}: {d['state']}. {d['reason']}" for d in k["history"]])
    add_lines("Complaint SHA-256 (integrity only, not authenticity)", [f"{r['ref']} {'match' if sha(r['body']) == r['hash'] else 'MISMATCH'} {r['hash']}" for r in rows if r["ref"] in k["refs"]])
    SimpleDocTemplate(buf, title=cid).build(story)
    return Response(buf.getvalue(), media_type="application/pdf", headers={"X-Run-Id": str(rid)})

seed()
