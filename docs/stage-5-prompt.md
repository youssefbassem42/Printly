# Stage 5 of 6: the operator screens and the invoice

`AGENTS.md` and `docs/contracts-en.md` are in force and already read. This file adds only what stage 5 needs. If it appears to contradict either, stop and ask (AGENTS.md §11).

Numbering: `phase: 1`, `stage: 5 of 6` in your PLAN block.

Outcome: the operator can run a real order from the first screen to the last, in Arabic, on the shop's PC. Everything the model does is already built and tested; this stage gives it a face and nothing else.

## The rule that shapes every screen

S-7: no screen presents a choice that needs printing judgement. The operator is not a printer. Every screen therefore has exactly one primary action, big enough to hit without reading carefully, and the only choices on offer are ones the customer makes: the card type, the paper, and whether they approve the preview.

Anything that would need the operator to judge becomes an `ExceptionEvent` with a kind and a payload, and the order stays where it is.

## Screens, in `shop/interface/`

Django views and templates. Server-rendered, no JavaScript framework. Arabic, RTL, `<html dir="rtl" lang="ar">`. One screen per step, and the step number visible so the operator knows where they are.

1. **New order** — seven big buttons, one per card type (C0).
2. **Customer** — name and phone. Two fields, one button.
3. **Card data** — the fields that print on the card. These come from the template; for now a small fixed set is enough, defined in one place so it can grow.
4. **Confirm what will print** — the card data rendered exactly as it will appear, large. One button: «العميل قرأ ووافق». This is the customer confirming their own name and date, not the operator approving anything.
5. **Quantity and paper** — quantity in cards, and the paper type the customer picks. Show the price per sheet next to each paper so the customer can see the difference.
6. **Price** — the total, the deposit figure if the shop asks for one, and a «تسجيل دفعة» action that writes a `Payment` row. No gate: this screen never blocks the next step (C0).
7. **Preview** — the design image, and two buttons: «العميل وافق» which records an `Approval` on the current `PreviewVersion`, or «تعديل» which asks for a written note and creates a new preview version (S-2, S-5).
8. **Print** — the paper type, the sheet count, the per-sheet capacity, and a link that downloads the print file. One button: «تمت الطباعة».
9. **Ready and collected** — «العميل استلم» records the balance from payments (P-8) and moves the order to `delivered`.

Every screen shows the order number and the customer name. A back action returns to the previous step without changing state.

## The invoice, in `shop/adapters/render/invoice_pdf.py`

`render_invoice(order, payments, out_path) -> Path`. Arabic, one page, the shop name, the order number, the customer, the card type, the quantity, the paper, the sheet count, the total, the payments, and the balance. Integer piasters formatted for display only, at the edge. No `now()` in the file contents beyond the invoice date that the caller passes in.

## Wiring

- One `ShopSettings` singleton row, created by a data migration, with `gap_mm = 3` and the margin defaults. The screens read the gap from it, never from a constant (G-9).
- A single operator account, created by a management command, and a plain login. No roles, no permissions, no groups in this stage.
- Every view calls a use case from `shop/application/`. No business logic in a view, and no ORM query in a template.

## Tests

`tests/interface/test_operator_flow.py`, using Django's test client:

1. Walk the whole flow for one order of 13 cards at 90 x 200 on the thick paper, and assert the order ends at `delivered`.
2. Assert the sheet count shown on the print screen is 3 and the capacity 6, matching G-10.
3. Assert the deposit screen does not block: an order with no payment still reaches `in_production`.
4. Assert an approval recorded on an older preview version does not allow `in_production` (I-4).
5. Assert a revision creates a new `PreviewVersion` and moves the state to `revision`, then back to `preview`.
6. Assert the invoice PDF is produced and its text contains the order number and the total.

`tests/interface/test_no_decisions.py`: a short test that every URL in the flow resolves and renders without requiring a field the operator would have to judge. Implement it as a check that each POST endpoint accepts only the documented fields and rejects an unknown one.

## Acceptance

```
python -m pytest -q
python -m pytest tests/interface -q
python -m pytest tests/test_import_graph.py -q
ruff check .
mypy .
python manage.py check
python manage.py makemigrations --check --dry-run
```

## You are done when

1. The nine screens exist and the flow completes in the test.
2. The UI is Arabic and RTL, and every screen has one primary action.
3. The gap comes from `ShopSettings`, not from code.
4. The invoice PDF renders and contains the order number and the total.
5. No view contains business logic, and no template touches the ORM.
6. The import-graph test is still green.
7. `git status --short` lists only the files this stage was meant to touch.

## Stop and ask if

- A screen would need a field the contract does not define.
- The card data fields cannot be a fixed set, because the templates differ enough that the field list has to come from the template row. Say so rather than inventing a schema.
- You feel the need for JavaScript. Server-rendered is enough here; if it is not, that is a contract question.

## Report shape

`STAGE 5 DONE | screens 9 | flow delivered yes | invoice yes | tests <n> | not verified: <none or what>`

Then: anything you noticed and did not fix.
