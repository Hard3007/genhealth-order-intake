# Plan

## Extractor pitfalls in the sample order
The sample PDF is image-only (a scanned fax with no text layer). Pitfalls:
1. Two physicians: prescriber "Arjun Raj D.P.M" (p1, has NPI) vs "Referring Physician:
   Gregory House MD" (p2, also "Completed and Reviewed by"). Ordering provider = the
   prescriber who signed the order.
2. Credential suffix "D.P.M" must be stripped from the provider name.
3. NPI 9182734556 fails the Luhn/80840 checksum: copy it exactly, keep it, warn.
4. Other 10-digit numbers: prescriber phone/fax (912-219-2310/2311), plus Person Number
   and Encounter Nbr nearby.
5. DOB 12/05/1900 (US MM/DD) is over 120 years old: keep + warn, never "fix" to 2000.
6. Printed "AGE: 124" is inconsistent with the DOB: ignore it.
7. Competing dates: fax header 2/1/2024, invalid signature date 2/30/24, visit dates
   02/24/24 vs 02/12/24, delivery 3/1/2024.
8. Supplier letterhead (Boston Orthotics & Prosthetics) is not the provider.
9. Signature scribble over text; blank 4th page although the header says 3 pages.
10. Name order varies across documents ("Marie Curie" vs "Curie, Marie").

## Order model
- User: id, email (unique), password_hash (bcrypt), created_at.
- Order: id, owner_id, status (complete | needs_review), patient_first_name,
  patient_last_name, patient_dob, provider_name, provider_npi (all nullable),
  issues (JSON list of {field, level: error|warning, code, message}), source_filename,
  page_count, created_at, updated_at.

## Endpoints
- POST /auth/register, POST /auth/login (JWT), GET /auth/me
- POST /orders, GET /orders, GET/PATCH/DELETE /orders/{id}: owner-scoped, another
  user's order is 404.
- POST /orders/upload: PDF upload -> extract -> validate -> save.
- GET /health

## Extraction
- PyMuPDF preflight only: reject encrypted/corrupt (422), enforce page limit.
- Send the PDF to Claude as a base64 `document` block (handles scanned + digital).
- Model from ANTHROPIC_MODEL (default claude-sonnet-5-5), structured output, 120s timeout.
- The LLM client is behind an interface; tests use a fake.
- The model returns values as written; code normalizes and validates.

## Validation
- Missing/unreadable/malformed -> null + error. Suspicious but clear -> keep + warning.
- Names: Unicode letters plus space, hyphen, apostrophe, period.
- NPI: 10 digits (else error), Luhn with 80840 prefix (else warning checksum_failed).
- DOB: parseable real date, no 2-digit years, not in the future (else error);
  age > 120 -> warning age_over_120.
- Any issue -> needs_review, else complete. PATCH re-validates.

## Build order (one commit each)
1. docs: conventions, plan, sample
2. scaffold + Order model + CRUD
3. JWT auth + owner scoping
4. validators
5. PDF extraction with Claude
6. synthetic fixtures + eval script
7. React frontend
8. hardening, logging, Docker
9. README
