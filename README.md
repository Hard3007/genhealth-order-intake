# GenHealth Order Intake

A small order-intake service for durable medical equipment (DME). Users upload a faxed
order PDF (scanned or digital, one page or many). The service extracts the patient's
first name, last name and date of birth, plus the ordering provider's name and NPI. It
validates those values before saving them as an **Order**, and it never guesses. Each
user can see only their own orders.

- **Backend:** Python 3.12, FastAPI, SQLAlchemy 2 + SQLite, PyJWT + bcrypt, PyMuPDF,
  and Claude (`claude-sonnet-5-5`) for extraction.
- **Frontend:** React + TypeScript + Vite + Tailwind v4. It covers login, the order
  list, drag-and-drop upload, and review and editing of an order.

## Prerequisites (macOS)

```bash
brew install python@3.12 node
```

On other systems you need Python 3.12 and Node 20.19+ (or 22.12+).

## Manual setup (recommended)

Run commands from the repo root unless noted. The backend reads `.env` from the repo root.

### Backend: macOS / Linux

```bash
git clone https://github.com/Hard3007/genhealth-order-intake.git
cd genhealth-order-intake
cp .env.example .env              # then set ANTHROPIC_API_KEY and JWT_SECRET
cd backend
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:create_app --factory --reload --port 8000
```

To generate a `JWT_SECRET`, run `python3 -c "import secrets; print(secrets.token_urlsafe(48))"`.

### Backend: Windows PowerShell

```powershell
git clone https://github.com/Hard3007/genhealth-order-intake.git
cd genhealth-order-intake
Copy-Item .env.example .env       # then set ANTHROPIC_API_KEY and JWT_SECRET
cd backend
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:create_app --factory --reload --port 8000
```

`create_app` is an app factory, so the `--factory` flag is required.

The API runs at <http://localhost:8000>, with interactive docs at <http://localhost:8000/docs>.
The SQLite database is always `backend/orders.db`, whichever directory you start
uvicorn from. A relative SQLite path in `DATABASE_URL` is resolved against the repo root.

> **After pulling schema changes, delete the old database.** There are no migrations
> yet, and tables are created on startup. Run `rm backend/orders.db` (macOS/Linux) or
> `Remove-Item backend\orders.db` (PowerShell), then restart.

### Frontend

In a second terminal:

```bash
cd frontend
npm install
npm run dev          # http://localhost:5173
```

The browser calls the API at `VITE_API_URL`, which defaults to `http://localhost:8000`.
To change it, set the variable in your shell or in `frontend/.env`. `npm run build`
produces a static build in `frontend/dist`.

## Docker (optional)

> The compose file has not been tested on a clean machine. Manual setup above is the
> tested path.

```bash
cp .env.example .env              # set ANTHROPIC_API_KEY and JWT_SECRET
docker compose up --build
```

- Frontend: <http://localhost:5173>
- API: <http://localhost:8000>

Compose reads `.env` from the repo root. The SQLite database lives in the `backend-data`
volume, and `docker compose down -v` wipes it. Compose v2.24+ is required.

## Configuration

All settings come from environment variables. `.env.example` lists every one with its
default; an empty value means "use the default".

| Variable | Default | Purpose |
|---|---|---|
| `ANTHROPIC_API_KEY` | (empty) | **Required for extraction.** Without it, `POST /orders/upload` returns 503 with a clear message, and every other endpoint still works. |
| `ANTHROPIC_MODEL` | `claude-sonnet-5-5` | Extraction model. |
| `ANTHROPIC_TIMEOUT_SECONDS` | `120` | Timeout per model request (at most one retry). |
| `JWT_SECRET` | insecure dev value | JWT signing secret. **Set it.** Startup logs a warning if it is missing. |
| `JWT_EXPIRE_MINUTES` | `60` | Token lifetime. |
| `BCRYPT_ROUNDS` | `12` | Password hashing cost. |
| `DATABASE_URL` | `sqlite:///backend/orders.db` | SQLAlchemy URL. Docker uses `sqlite:////data/orders.db`. |
| `CORS_ORIGINS` | `http://localhost:5173` | Comma-separated browser origins. |
| `MAX_UPLOAD_MB` / `MAX_PAGES` | `20` / `50` | Upload limits. Larger files get 413; more pages get 422. |
| `LOG_LEVEL` | `INFO` | Log level. |
| `VITE_API_URL` | `http://localhost:8000` | API URL used by the frontend, applied at build time. |

## Using a different model or provider

- **Any Claude model:** set `ANTHROPIC_MODEL` in `.env` (e.g. `ANTHROPIC_MODEL=claude-opus-5-5`)
  and restart. Run `scripts/eval_extraction.py --model <id>` to compare models on the
  labeled PDFs first.
- **Another provider:** the extraction pipeline depends only on the `ExtractionClient`
  interface in `backend/app/extraction/client.py`, which has one method:
  `extract(pdf_bytes) -> dict`. The returned dict must match `RawExtraction` in
  `backend/app/extraction/schema.py`. `AnthropicExtractionClient` is the only
  implementation today. Adding OpenAI or Gemini means writing one new class that
  returns the same structured result. You would then choose between the classes with
  a new env var (for example `EXTRACTION_PROVIDER`) in `get_extraction_client` in
  `backend/app/routers/orders.py`. Validation, the text-layer check, storage and the
  eval all stay the same.
- **No API key:** everything except upload works: auth, manual order CRUD, review and
  confirmation. `POST /orders/upload` returns 503 with a message saying
  `ANTHROPIC_API_KEY` is not configured.

## API walkthrough (curl)

Run these from the repo root with the backend on port 8000. You can also try every
endpoint at `/docs`.

```bash
API=http://localhost:8000

# 1. Register
curl -s -X POST $API/auth/register -H 'Content-Type: application/json' \
  -d '{"email":"demo@example.com","password":"demo-password"}'

# 2. Get a token (OAuth2 password form; username is the email)
TOKEN=$(curl -s -X POST $API/auth/login -d 'username=demo@example.com&password=demo-password' \
  | python3 -c 'import sys,json; print(json.load(sys.stdin)["access_token"])')

# 3. Upload the sample fax (takes about 5 seconds)
curl -s -X POST $API/orders/upload -H "Authorization: Bearer $TOKEN" \
  -F "file=@samples/sample_order_fax.pdf;type=application/pdf"

# 4. List your orders
curl -s $API/orders -H "Authorization: Bearer $TOKEN"

# 5. Edit a field. A malformed value is rejected with 422 and the field issues:
curl -s -X PATCH $API/orders/1 -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"provider_npi": "12345"}'
# {"detail":{"message":"Some fields are invalid","issues":[{"field":"provider_npi","level":"error","code":"malformed",...}]}}

# 6. A reviewer checked the fax and accepts both warned values
curl -s -X PATCH $API/orders/1 -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"confirm_warnings": ["provider_npi", "patient_dob"]}'
# status becomes "complete"; the warnings move to "confirmed_warnings" with a timestamp
```

The upload in step 3 returns this (trimmed):

```json
{
  "id": 1,
  "status": "needs_review",
  "patient_first_name": "Marie",
  "patient_last_name": "Curie",
  "patient_dob": "1900-12-05",
  "provider_name": "Arjun Raj",
  "provider_npi": "9182734556",
  "issues": [
    {"field": "patient_dob", "level": "warning", "code": "age_over_120", "message": "..."},
    {"field": "provider_npi", "level": "warning", "code": "checksum_failed", "message": "..."}
  ],
  "confirmed_warnings": [],
  "extraction_notes": "Ordering provider taken from the Prescriber block ... Gregory House MD appears as Referring Physician ... and was not used. ...",
  "source_filename": "sample_order_fax.pdf",
  "page_count": 4
}
```

Endpoints:

| Method | Path | Notes |
|---|---|---|
| `POST` | `/auth/register`, `/auth/login` | `GET /auth/me` returns the current user. |
| `POST` | `/orders/upload` | Multipart PDF upload: extract, validate, save. Returns 201. |
| `POST` / `GET` | `/orders` | Manual create; list (`limit`, `offset`), newest first. |
| `GET` / `PATCH` / `DELETE` | `/orders/{id}` | PATCH changes only the fields sent; `confirm_warnings` accepts warnings. |
| `GET` | `/health` | Liveness check. |

## Tests and evaluation

```bash
cd backend
.venv/bin/pytest            # 169 tests, offline; extraction uses a fake client, no API key needed
```

The tests cover:
- auth, including expired, forged and `alg=none` tokens;
- owner scoping: another user's order is 404 on GET, PATCH and DELETE;
- every validator, including the NPI checksum, impossible dates, 2-digit years, the
  120-year boundary, Unicode names and credential stripping;
- upload edge cases: non-PDF, encrypted, corrupt, size and page limits, garbage model
  output, and timeouts;
- the text-layer check, error handling, and the sample mapped to its answer key.

**Extraction eval (real API, kept out of pytest).** It needs `ANTHROPIC_API_KEY`, in
the environment or the repo-root `.env`, and makes one API call per labeled PDF:

```bash
cd backend
.venv/bin/python scripts/make_test_pdfs.py      # regenerate synthetic fixtures (deterministic)
.venv/bin/python scripts/eval_extraction.py     # runs the real extractor on all labeled PDFs
```

The eval runs the same code path as the upload endpoint. It compares each field, the
status, and the issues (as `"field: code"` strings) with the answer keys in
`tests/fixtures/*_expected.json` and `samples/sample_expected.json`. Current result
with `claude-sonnet-5-5` is **5/5 documents fully correct (25/25 fields)**:

| Fixture | What it tests |
|---|---|
| `sample_order_fax.pdf` | The real sample: a 4-page scan, a referring vs. ordering provider, a bad NPI checksum, and age over 120. |
| `scanned_fax.pdf` | An image-only scan: 200 DPI grayscale, rotated 1.5°, with speckle and streaks. |
| `multipage_packet.pdf` | Fax cover, clinic notes with a referring physician's NPI, the order on page 3, and a signature page. Uses "LAST, FIRST" in caps and a month-name DOB. |
| `supplier_npi.pdf` | The supplier's NPI on the letterhead, with a different ordering-provider NPI in the body. |
| `no_dob.pdf` | No DOB anywhere. The DOB must be null with a `patient_dob: missing` error, not a guess. |

## Design decisions

- **Native PDF input.** The original PDF goes to Claude as a base64 `document` block, so
  one path handles scans, digital PDFs and multi-page packets. PyMuPDF only runs a
  preflight: it rejects encrypted or corrupt files and enforces the page limit. The
  model returns a fixed structured output: for each field a value, verbatim evidence
  and a page number, plus free-text notes. Structured output guarantees schema-valid JSON.
- **The model reads; code decides.** The prompt asks for values exactly as written,
  including values that look wrong. Deterministic code then normalizes and validates
  them:
  - It fixes ALL CAPS names.
  - It strips credentials such as `D.P.M`.
  - It parses US date formats and resolves 2-digit years into the past.
- **Null vs. keep-and-flag.** A wrong value means a denied claim, so the policy is:
  - **Missing, unreadable or malformed:** stored as `null` with an `error` issue.
    Examples: a 9-digit NPI, Feb 30, or a future DOB.
  - **Clearly written but suspicious:** the value is kept with a `warning` issue.
    Examples: an NPI that fails the CMS Luhn check, or an age over 120. Throwing away
    a value that really is on the fax would be worse than flagging it.
  - **Any issue at all** sets the status to `needs_review`; otherwise the status is
    `complete`.
  - **Hallucination guard:** if a value's page has a real text layer and the value is
    not in that text, it becomes `null` with a `not_found_in_text` error. Scanned
    pages, including scans with a digital fax header or an OCR layer, are not checked,
    because their text layer can't be trusted.
- **Typed input is rejected, not nulled.** A human who types a malformed value on
  create or PATCH gets a 422 listing the field issues, so a typo is never silently
  erased.
- **`confirm_warnings`.** A reviewer who has checked the fax can accept a warned value
  with `PATCH {"confirm_warnings": ["provider_npi"]}`. The warning moves to
  `confirmed_warnings` with a timestamp and the status is recomputed. Errors can't be
  confirmed, and editing a field later cancels its confirmation.
- **Why the sample lands in `needs_review`.** NPI `9182734556` fails its check digit
  (the computed digit is 5; the fax shows 6). The DOB `12/05/1900` makes the patient
  over 120 (the form itself says "AGE: 124"). Both values are clearly printed, so they
  are kept as warnings rather than nulled.
- **Referring vs. ordering provider.** The sample names two physicians. Arjun Raj
  D.P.M is the prescriber on the signed order and carries the NPI. Gregory House MD is
  the *referring* physician on the clinical summary. The prompt defines the ordering
  provider as whoever prescribed or signed the order, never the referring physician,
  supplier or fax sender. The model's notes explain the choice to the reviewer.
- **404, not 403.** Every order query filters on `owner_id`, so another user's order
  looks exactly like one that doesn't exist, and nobody can probe which IDs exist.
- **No PHI in logs.** Logs carry order IDs, page counts, per-field status codes and
  token usage, never names, DOBs or NPIs.
  - Issue messages never include the value itself.
  - Unhandled errors return a generic 500 with no stack trace, and are logged by
    exception type and location only, because exception messages can contain data.
  - Validation errors don't echo submitted input.
  - FastAPI's built-in OpenTelemetry is off, because its logs would include
    validation messages.
  - Secrets are hidden from the printed form of the settings object.

## Agent sessions

Transcripts of the AI agent sessions used to build this project are in `agent_sessions/`.

## What I'd do next

- **NPPES registry lookup.** Check each NPI against the CMS NPPES API: that it exists,
  is active, and that its name matches the extracted provider. This would also
  distinguish a typo from a real NPI that happens to fail the checksum.
- **Harder eval fixtures:** handwriting, heavy blur and low-DPI faxes, pages rotated
  90°, and packets with conflicting DOBs. Track accuracy per field over time and gate
  prompt or model changes on it.
- **Async queue for big files.** Return `202` and a job ID for uploads, process them
  in a worker, and let clients poll or receive a webhook. Long faxes shouldn't hold an
  HTTP request open.
- **Postgres + Alembic.** Real migrations instead of deleting the database, plus
  connection pooling and backups.
- **HIPAA audit logging.** An append-only audit trail of who viewed, edited, confirmed
  or deleted which order and when. Add encryption at rest, retention policies, and a
  BAA-covered model endpoint.
