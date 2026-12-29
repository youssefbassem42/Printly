# Stage 3 of 5: the core, imposition and pricing

`AGENTS.md` and `docs/contracts-en.md` are in force and already read. This file adds only what stage 3 needs. It repeats no rule and relaxes none. If it appears to contradict either, stop and ask (AGENTS.md §11).

Numbering: this is the first half of architecture phase 1. Print `phase: 1` and `stage: 3 of 5` in your PLAN block.

Outcome: `shop/domain/imposition.py` and `shop/domain/pricing.py` exist, both pure, both tested against the contract's own numbers. No database, no files, no network, no Django anywhere in `shop/domain/`. Stage 4 is what connects them to the order.

## Read these before you write a line

- `docs/contracts-en.md` §D, §G, §P, §B-1 to §B-3, §I-1 to §I-5, and §F.
- The seven regression numbers in §G-10. You will test against them, not against numbers you derive.

## What you are building

`shop/domain/imposition.py`:

- The eight frozen dataclasses from G-2, exactly as written there: field names, order, types and defaults. Copy them, do not improve them.
- `class ImpossibleLayout(Exception)`.
- `class UnsupportedRequest(Exception)` — see the deferral below.
- `def impose(request: ImpositionRequest) -> ImpositionResult`.

`shop/domain/pricing.py`:

- `@dataclass(frozen=True) class PriceQuote` with the four integer fields from P-1.
- `def price_order(order_facts, rule, paper_price_piasters, sheet_count) -> PriceQuote`, pure, following P-2 and P-3 exactly.
- `def ceil_to(value: int, step: int) -> int` in the same module, used by both the total and the deposit, integer only.

## The deferral you are approved to make

The shop never puts two designs on one sheet (C0, D-6), so `len(request.items)` is always 1. Implement the single-item path fully. If `len(items) != 1`, raise `UnsupportedRequest` with a message naming G-5.4 as unimplemented. Add one test that asserts that raise.

Do not implement the shelf layout in G-5.4. Do not delete the rule from the contract. Note the deferral in your report so the owner can confirm it.

## Rules that must show up in the code, not just in a comment

- G-5.2: capacity per axis is `floor((usable + gap) / (size + gap))`. Integer arithmetic only.
- G-5.3: with one item, choose the orientation that needs fewer sheets for the quantity, not the one that fits more cards. Tie goes to upright. This is the rule most likely to be got wrong; the regression table is what catches it.
- G-4.1 to G-4.5: every result satisfies all five. Verify before returning; raise if any fails.
- G-4.2: the space between cards is at least `max(gap_mm, 2 * bleed_mm)`.
- G-8: every card edge lies on a cut line that spans the sheet. Build `cut_lines` from the grid, and make the test prove it.
- G-9: `gap_mm < 2` raises. 2 is valid. 3 is the default on `Constraints`.
- G-6: impossible input raises `ImpossibleLayout`. Never zero sheets, never partial, never best-effort.
- G-7: no `now()`, no `random`, no dependence on dict or set ordering. Same request, same result.
- P-3: the margin is on cost, not on price.
- P-5, P-6: round up to the step, then apply the minimum price after rounding.
- P-9: no `float` anywhere. `utilization_percent` in G-2 is the one field typed `float` in the contract; compute it from integers and convert once, at the end, and nowhere else.

## Tests, in `tests/domain/`

1. **The seven regression numbers** from G-10, one parametrised case each, at margin 6 and gap 3. Assert `per_sheet_capacity` and `sheet_count`.
2. **The gap-2 rule**: for the same inputs at gap 2, the sheet count is less than or equal to the gap-3 count. Parametrise over the same seven.
3. **Orientation choice**: a case where the orientation that fits more cards needs more sheets, and the engine must pick the other one.
4. **Constraints**, one test each for G-4.1 to G-4.5, run over a generated set of requests.
5. **Cuttability (G-8)**: for every placement, each of its four edges has a cut line covering its span.
6. **Determinism (G-7)**: call `impose` twice on the same request and assert the two results are equal field by field.
7. **Raises (G-6, G-9)**: a card larger than the usable area, a margin larger than the sheet, a gap that leaves no room, and `gap_mm = 1`.
8. **Pricing (P-2 to P-6)**: the worked example, the minimum-price case, the margin-on-cost case, and a zero deposit.
9. **Property tests** with `hypothesis`, which is approved: for any valid request, the placed count equals the quantity, no two placements overlap, every placement is inside the usable area, and the gap holds. Cap the examples so the suite stays under about 20 seconds.

## Acceptance

Run and paste each:

```
python -m pytest -q
python -m pytest tests/domain -q
python -m pytest tests/test_import_graph.py -q
ruff check .
mypy .
rg -n "float\(|round\(" shop
rg -n "import django|win32com|fitz|requests" shop/domain
```

Both `rg` commands must return nothing.

## You are done when

1. Both modules exist and are pure: no import outside the standard library.
2. The seven regression numbers pass exactly as tabulated.
3. The gap-2 rule holds for all seven.
4. Determinism and cuttability tests pass.
5. The import-graph test still passes, proving the domain stayed clean.
6. `pytest -q` green, `ruff check .` and `mypy .` clean.
7. `git status --short` lists only the files this stage was meant to touch.

## Stop and ask if

- A regression number does not come out as tabulated. Do not adjust the test to match your code; that is the one thing this stage exists to prevent.
- You need a rule the contract does not state, for example what happens when `bleed_mm` exceeds `gap_mm` on a case G-4.2 does not settle.
- You are tempted to add a dependency, including a geometry library. Do not.
- The single-item deferral turns out to be impossible to isolate cleanly.

## Report shape

`STAGE 3 DONE | regressions 7/7 | gap2 ok | tests <n> | hypothesis <n> examples | not verified: <none or what>`

Then: the deferral note, and anything you noticed and did not fix.
