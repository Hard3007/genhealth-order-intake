"""Run the real extractor on labeled PDFs and compare with their answer keys.

Not part of pytest: it calls the Anthropic API (needs ANTHROPIC_API_KEY, costs money).

Each `<prefix>_expected.json` labels the PDF in the same folder whose stem is `<prefix>`
or starts with `<prefix>_` (so samples/sample_expected.json labels
samples/sample_order_fax.pdf). Answer keys use the format of samples/sample_expected.json;
API issues are mapped to "field: code" strings and compared with
expected_warnings + expected_errors (expected_errors is optional).

It runs exactly what POST /orders/upload runs (extract_document + apply_fields), minus
HTTP and the database.

Usage (from backend/):
    .venv/bin/python scripts/eval_extraction.py              # fixtures + samples
    .venv/bin/python scripts/eval_extraction.py no_dob       # only names containing "no_dob"
    .venv/bin/python scripts/eval_extraction.py --model claude-opus-5-5 --verbose
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

from app.config import Settings  # noqa: E402
from app.extraction.client import AnthropicExtractionClient  # noqa: E402
from app.extraction.service import extract_document  # noqa: E402
from app.extraction.validators import ORDER_FIELDS  # noqa: E402
from app.models import Order  # noqa: E402
from app.orders_service import apply_fields  # noqa: E402

DEFAULT_DIRS = [BACKEND_DIR / "tests" / "fixtures", BACKEND_DIR.parent / "samples"]


@dataclass
class Case:
    name: str
    pdf: Path
    expected: dict


@dataclass
class Result:
    case: Case
    rows: list[tuple[str, object, object, bool]] = field(default_factory=list)
    error: str | None = None
    seconds: float = 0.0
    pages: int = 0
    scanned: bool = False
    notes: str | None = None

    @property
    def passed(self) -> bool:
        return self.error is None and all(ok for *_, ok in self.rows)


def discover(dirs: list[Path]) -> list[Case]:
    cases = []
    for d in dirs:
        for key in sorted(d.glob("*_expected.json")):
            prefix = key.name.removesuffix("_expected.json")
            pdfs = sorted(p for p in d.glob("*.pdf") if p.stem == prefix or p.stem.startswith(prefix + "_"))
            if len(pdfs) != 1:
                print(f"skip {key}: expected exactly one matching PDF, found {len(pdfs)}", file=sys.stderr)
                continue
            cases.append(Case(name=pdfs[0].name, pdf=pdfs[0], expected=json.loads(key.read_text())))
    return cases


def compare(order: Order, expected: dict) -> list[tuple[str, object, object, bool]]:
    """Per-field, status and issue comparison ("field: code" strings, order-insensitive)."""
    rows = []
    for f in ORDER_FIELDS:
        got = getattr(order, f)
        got = got.isoformat() if hasattr(got, "isoformat") else got
        rows.append((f, expected.get(f), got, expected.get(f) == got))
    rows.append(("status", expected["expected_status"], order.status, expected["expected_status"] == order.status))
    want = sorted(expected.get("expected_warnings", []) + expected.get("expected_errors", []))
    got_issues = sorted(f"{i['field']}: {i['code']}" for i in order.issues)
    rows.append(("issues", want, got_issues, want == got_issues))
    return rows


def run_case(case: Case, client: AnthropicExtractionClient, settings: Settings) -> Result:
    result = Result(case=case)
    started = time.monotonic()
    try:
        outcome = extract_document(case.pdf.read_bytes(), client, max_pages=settings.max_pages)
        order = Order(issues=[], confirmed_warnings=[])
        apply_fields(order, outcome.values, source="extraction", extra_issues=outcome.issues)
        result.rows = compare(order, case.expected)
        result.pages = outcome.pdf.page_count
        result.scanned = not outcome.pdf.has_text_layer
        result.notes = outcome.raw.notes
    except Exception as exc:  # report and continue with the other cases
        result.error = f"{type(exc).__name__}: {exc}"
    result.seconds = time.monotonic() - started
    return result


def print_result(r: Result, verbose: bool) -> None:
    kind = "scanned" if r.scanned else "text layer"
    head = "PASS" if r.passed else "FAIL"
    print(f"\n[{head}] {r.case.name}  ({r.pages} pages, {kind}, {r.seconds:.1f}s)")
    if r.error:
        print(f"    ERROR {r.error}")
        return
    for name, want, got, ok in r.rows:
        mark = "pass" if ok else "FAIL"
        detail = f"{got!r}" if ok else f"expected {want!r}, got {got!r}"
        print(f"    {mark}  {name:<19} {detail}")
    if r.notes and (verbose or not r.passed):
        print(f"    notes: {r.notes}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("filter", nargs="?", help="only run cases whose file name contains this text")
    parser.add_argument("--model", help="override ANTHROPIC_MODEL")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--verbose", action="store_true", help="always print the model's notes")
    parser.add_argument("--dir", action="append", type=Path, help="folder(s) with PDFs and answer keys")
    args = parser.parse_args()

    settings = Settings()
    if not settings.anthropic_api_key:
        print("ANTHROPIC_API_KEY is not set (env or repo-root .env).", file=sys.stderr)
        return 2
    model = args.model or settings.anthropic_model
    client = AnthropicExtractionClient(
        api_key=settings.anthropic_api_key, model=model, timeout_seconds=settings.anthropic_timeout_seconds
    )

    cases = discover(args.dir or DEFAULT_DIRS)
    if args.filter:
        cases = [c for c in cases if args.filter in c.name]
    if not cases:
        print("no cases found", file=sys.stderr)
        return 2

    print(f"model={model}  cases={len(cases)}")
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        results = list(pool.map(lambda c: run_case(c, client, settings), cases))

    for r in results:
        print_result(r, args.verbose)

    field_total = sum(len(ORDER_FIELDS) for r in results)
    field_ok = sum(sum(ok for name, *_, ok in r.rows if name in ORDER_FIELDS) for r in results)
    status_ok = sum(any(name == "status" and ok for name, *_, ok in r.rows) for r in results)
    issues_ok = sum(any(name == "issues" and ok for name, *_, ok in r.rows) for r in results)
    print("\nSUMMARY")
    print(f"  fields  {field_ok}/{field_total}")
    print(f"  status  {status_ok}/{len(results)}")
    print(f"  issues  {issues_ok}/{len(results)}")
    print(f"  cases   {sum(r.passed for r in results)}/{len(results)} fully correct")
    return 0 if all(r.passed for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
