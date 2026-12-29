# Stage 4 of 5: the order spine and the print file

`AGENTS.md` and `docs/contracts-en.md` are in force and already read. This file adds only what stage 4 needs. If it appears to contradict either, stop and ask (AGENTS.md §11).

Numbering: `phase: 1`, `stage: 4 of 5` in your PLAN block.

Scope note, so you are not surprised: the five delivery stages are the owner's, not the architecture's. This stage is the data spine and the print file, proved by an integration test that walks one order from `draft` to a print-ready PDF. The operator screens and the invoice come in stage 5 with the deploy. Do not build screens here.

## Dependency approved for this stage

`PyMuPDF` (`import fitz`). It is approved for `shop/adapters/` only. It must never appear in `shop/domain/` or `shop/application/`, and the import-graph test already forbids it in the domain.

## What you are building

### 1. Models, in `shop/adapters/db/models.py`

All inherit `BaseModel`. Fields are yours to complete, but these must exist with these names, because the contracts reference them:

- `SheetSize(width_mm, height_mm, is_active)`
- `CardSize(card_type, width_mm, height_mm, is_active)` — `card_type` is one of the seven in C0.
- `PaperType(name, price_per_sheet_piasters, is_active)`
- `PriceRule(margin_percent, rounding_step_piasters, minimum_price_piasters, deposit_percent, is_active)`
- `Customer(name, phone)`
- `Template(card_type, name, design_file, is_active)`
- `Design(order, template, file, width_mm, height_mm, bleed_mm, rotation_allowed)`
- `Order(customer, card_type, quantity_cards, paper_type, status, total_piasters, deposit_required_piasters, sheet_count, paper_price_snapshot, margin_snapshot, price_rule, priced_at, reprint_count)`
- `PreviewVersion(order, version_no, design, created_at, note)`
- `Approval(order, preview_version, approved_by, approved_at, channel)`
- `ImpositionRun(order, request_json, result_json, sheet_count, is_current, algorithm_version, created_at)`
- `Payment(order, kind, amount_piasters, paid_at, recorded_by)`
- `StatusEvent(order, from_status, to_status, at, by, reason)`
- `ExceptionEvent(order, kind, payload_json, created_at, resolved_at)`
- `OutboxMessage(channel, payload_json, created_at, sent_at, attempts)`
- `ShopSettings(gap_mm, margins, default_price_rule, ...)` — a singleton.

`Order.status` is a `TextChoices` with exactly the eight values in S-1, and a module-level `TRANSITIONS` table that matches S-2 row for row: `(from, to) -> (who, condition)`.

### 2. The state machine, in `shop/domain/order_status.py`

Pure. No Django. `can_transition(from_status, to_status, actor) -> bool`, and `next_statuses(from_status) -> set`. The model's `set_status()` method in adapters calls it and refuses an illegal move by raising. Every accepted change writes exactly one `StatusEvent` (S-3).

### 3. Use cases, in `shop/application/`

One function each, each taking its dependencies as arguments so it stays testable:

`create_order`, `attach_design`, `run_imposition`, `price_order_now`, `create_preview`, `record_approval`, `start_production`, `mark_ready`, `mark_delivered`, `cancel_order`, `reprint`.

Rules these must honour: B-2 (the fixed order of operations), B-4 (an old `ImpositionRun` is never deleted, `is_current` moves), P-7 (the snapshot fields are written once and never recomputed), P-8 (the balance is computed from payments, never stored), S-5 (a post-approval change that moves the total needs a new preview version), S-6 (a reprint touches `reprint_count` only), and I-4 (no production without an approval on the same `PreviewVersion` the current imposition came from).

### 4. The print file, in `shop/adapters/render/print_pdf.py`

`render_print_file(result: ImpositionResult, out_path) -> Path`. One page per sheet, page size exactly 480 x 330 mm, every card drawn at its `Placement` from the design file, within 0.1 mm (G-11). No `now()` anywhere: the PDF creation date is fixed from the run, so the same run produces a byte-identical file (G-7, I-2).

### 5. The integration test, `tests/integration/test_order_to_pdf.py`

One test, one order, no mocks of the parts that matter:

1. Create a customer, a paper type, a price rule, a card size and a design.
2. Create an order for 13 cards of a 90 x 200 card at gap 3 and margin 6.
3. Run the imposition. Assert 6 per sheet and 3 sheets, matching G-10.
4. Price it. Assert the snapshot fields are written and the total is integer piasters.
5. Create a preview, record an approval on that version.
6. Try `start_production` before the print file exists and assert it raises (I-4).
7. Render the print file. Assert 3 pages and the page size.
8. `start_production` now succeeds, and one `StatusEvent` was written.
9. Re-render from the same run and assert the two files are byte-identical.
10. Attempt an illegal transition (for example `ready` to `draft`) and assert it is refused.

## Acceptance

```
python -m pytest -q
python -m pytest tests/integration -q
python -m pytest tests/test_import_graph.py -q
ruff check .
mypy .
python manage.py makemigrations --check --dry-run
python manage.py check
rg -n "requests\.|win32print|win32com" shop
```

The last one must hit nothing outside `shop/adapters/`. There is no outward call in this stage at all, so ideally it hits nothing.

## You are done when

1. Every model above exists with a migration, and `makemigrations --check` reports no pending changes.
2. `TRANSITIONS` matches S-2 exactly, and an illegal move raises.
3. Every status change writes exactly one `StatusEvent`.
4. The integration test passes all ten steps.
5. The two rendered PDFs are byte-identical.
6. The domain still imports the standard library only, and the import-graph test is green.
7. `git status --short` lists only the files this stage was meant to touch.

## Stop and ask if

- A contract rule and the schema seem to disagree, for example whether `deposit_required_piasters` belongs on the order or only in the quote. Say which reading you took and why, in the report.
- `fitz` cannot set a fixed creation date on the output PDF. That would break G-7 and it is worth knowing now rather than in stage 5.
- A use case needs to write a `StatusEvent` and also call outward. Nothing outward exists yet; if you feel the need, stop.

## Report shape

`STAGE 4 DONE | models <n> | migrations <n> | integration 10/10 | pdf identical yes | not verified: <none or what>`

Then: the reading you took on any ambiguous field, and anything you noticed and did not fix.
