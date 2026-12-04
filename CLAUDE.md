# GenHealth Order Intake

## Goal
REST API in Python for DME order intake. Users upload faxed order PDFs; we extract
patient first name, last name, DOB, ordering provider name and NPI, validate them,
and save an Order. Wrong values cause denied claims: never guess.

## Validation policy
- Missing, unreadable, or malformed value: null + error issue.
- Clearly written but suspicious value (NPI checksum fails, age over 120): keep the
  value + warning issue.
- Any error or warning sets status "needs_review"; otherwise "complete".

## Layout
backend/: FastAPI, SQLAlchemy 2.x, SQLite, PyJWT, bcrypt, PyMuPDF, anthropic SDK, pytest.
Python 3.12, venv at backend/.venv.
frontend/: React + TypeScript + Vite + Tailwind. API URL from VITE_API_URL.
samples/: real sample order + expected values. assignment/: instructions (gitignored).

## Rules
- ANTHROPIC_API_KEY is in .env at the repo root. Never read, print, or echo .env.
- Every order query filters by owner_id. Another user's order returns 404, not 403.
- Never log PHI (names, DOB, NPI). Log order ids and field status only.
- The LLM client sits behind an interface; tests use a fake and never need a key.
- Config via env vars; keep .env.example current.
- Small steps: implement, run tests, summarize the diff, then commit with the exact
  message I give. Ask before adding dependencies not listed above.