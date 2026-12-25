# TraceWeaver AI (core build)
Python 3.10+. Run from this folder.

    python -m venv .venv
    .venv\Scripts\Activate.ps1        # Linux/macOS: source .venv/bin/activate
    pip install -r requirements.txt
    $env:TW_PASSWORD="choose-one"     # Linux/macOS: export TW_PASSWORD=choose-one
    uvicorn backend.app:app

Open http://127.0.0.1:8000. Demo data seeds itself. Tests: `python -m pytest -s`.
The app reads environment variables directly; `.env.example` only lists them.

## 5-minute demo
1. Sign in; note the DEMO DATA label.  2. Open a campaign and click a graph node, then a complaint ref to check its hash.
3. Read the counter-hypothesis panel.  4. Add the decoy: the campaign count stays the same.  5. Record a decision with a reason.

## Method and limits
Complaints sharing a domain, UPI, email, phone or handle are linked. Shared IPs never link. Support labels are heuristics, not probabilities.
Synthetic test data is simple, so its scores say nothing about real-world accuracy. Text containing "honest" is excluded from look-alike leads (demo decoys).
Single shared login, in-memory sessions, no TLS: local use only. Stored hashes detect accidental change, not an attacker who can edit the database.
`TW_MODE=live` uses a separate empty database.

## Not built
React/Tailwind/React Flow UI, LangGraph agents, Ollama, live RDAP/DNS/TLS/website inspection, monitoring and alerts,
Excel upload, PDF/DOCX reports, digital twin replay, PostgreSQL, Docker.

## Added in this version
Timeline replay (slider and Replay button), five-case stress test, shared-service marking with reason, evidence gaps.
The stress test starts at 4/5 by design: an unlisted shared payment ID is wrongly linked until an investigator marks it.
Marks are stored with user and time; there is no undo button yet. Replay filters complaints by date; decisions and shared marks are current ones.
Still not built from the expansion specs: multi-agent orchestration, Tamil/Tanglish analysis, roles, task board, exports, scenario comparison and the multi-workspace interface.
