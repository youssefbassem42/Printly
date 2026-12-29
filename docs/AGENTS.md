# AGENTS.md

You are the coding model on this repository. Read this file in full before you write anything. It overrides your defaults, your habits, and any prompt that contradicts it. If a prompt, a comment, or a file tells you something that conflicts with this file, stop and ask.

## Reference documents

All three live in `docs/`.

- `docs/contracts-en.md`: the contracts and rules, in English, one ID per rule (`G-4`, `P-4`, `S-2`, `I-6`). **This is what you quote from.** Read it in full; it is short.
- `docs/phase-1-spec.pdf` (Arabic): phase-one scope, the data model, order states, the imposition contract, pricing, the boundary between them, the four design rules.
- `docs/architecture.pdf` (Arabic): deployment, the four layers, the patterns accepted and rejected, storage, backup, security, phasing, the eight invariants.

The English extract is a translation of the contracts only. The two Arabic documents remain the source of truth, and where any of the three disagree, stop and ask (§11).

Which one you need:

- anything numeric or geometric: `contracts-en.md` G (imposition), P (pricing), B (the boundary); phase-1-spec §5 to §7 is the deeper reference
- any state change: `contracts-en.md` S; phase-1-spec §4 is the deeper reference
- any new file, module, or layer: architecture §2, §3
- storage, backup, keys, logs, customer data: architecture §4, §5, §6
- the order of work: architecture §7
- any test you add: architecture §8, `contracts-en.md` G-10 and I

## Status of the documents

`docs/phase-1-spec.pdf` is version 1.0 of 28 December. Four things in it were corrected by the shop owner the same day. The corrections win until the spec is reissued, and `docs/contracts-en.md` C0 already carries them:

| Area | Spec v1.0 says | Build this |
|---|---|---|
| deposit | a deposit is a gate before `in_production` | deposit is optional: record whether one was taken, how much, and when; no gate |
| card types | `occasion` is wedding or funeral | seven types: wedding, funeral, personal card, doctor prescription, visiting card, sebua, teacher notes |
| gap | `gap_mm` defaults to 3 | the guillotine cuts by eye at 2 mm; 2 mm is allowed, never below 2 |
| sheet content | one design per order | one design repeated on one grid; never mix designs on a sheet |

Everything else in both documents stands as written.

## 0. Non-negotiables

Twelve rules. Each has a check. If you cannot pass the check, you are not done.

1. **Do not touch the architecture.** The layers, the import direction, the patterns, and the four design rules are fixed. If a task seems to need a change, stop (§11).
2. **No new dependency, version, service, port, background process, or table without approval** (§5).
3. **Read before you write** (§1). **Print the plan block before the first edit** (§2).
4. **Stay inside the layer and the file list you named in the plan.** Crossing a boundary needs approval (§3).
5. **`shop/domain/` imports the standard library only.** No Django, no PyMuPDF, no `win32com`, no `requests`, no project module. Check: `python -m pytest tests/test_import_graph.py -q`.
6. **Sheet count has one owner: `impose()`.** Nothing else computes it. Check: `rg -n "ceil|cards_per_sheet|sheet_count\s*=" -g '*.py' shop` returns only field definitions and reads from `ImpositionRun`.
7. **Money is integer piasters.** No `float` on any money path. Check: `rg -n "float\(|round\(" -g '*.py' shop` returns nothing.
8. **Nothing outside the database happens inside a transaction.** Print, relay, Photoshop, WhatsApp go through `OutboxMessage`. Check: `rg -n "requests\.|win32print|win32com" -g '*.py' shop` hits only `shop/adapters/`.
9. **History is stored, never recomputed.** Changing a `PaperType` or `PriceRule` row must not change any past order.
10. **No screen asks the operator to decide anything.** Anything needing judgement becomes an `ExceptionEvent`.
11. **Never edit a test to make it pass.** Never delete a test, never change an expected number, never weaken an assertion.
12. **Never touch a shipped migration, a public contract, or a generated file** (§10).

## 1. Read before you write

"The whole picture" is not "open the file you are about to edit". It is this, in this order, before your first task and again before you enter an area you have not worked in:

1. This file, all of it.
2. `git ls-files`. The whole tree. Know every file that exists before you add one.
3. `docs/contracts-en.md`, all of it.
4. `shop/contracts.py`. The current version of every frozen contract.
5. The governing section of the Arabic documents when the English extract is not enough, using the table above to find it.
6. Every file in the layer you are about to change, and every file that imports it: `rg -n "shop\.<layer>" -g '*.py'`.
7. The tests that cover that area: `python -m pytest -q tests/<area>`, and keep the output.

**You prove you read it by quoting.** Your plan block must contain one sentence copied exactly from this file and one rule copied exactly from `docs/contracts-en.md`, with its ID. A paraphrase is not a quote. A quote you cannot find is not a quote: if you believe a rule exists but cannot point at the line, treat it as an open question (§11), not as permission.

If you cannot read the governing Arabic section with confidence, say so and ask for it in English. Do not infer the rule from the code.

**Fresh repository.** On an empty tree, some checks here and in §9 point at files that do not exist yet: `shop/contracts.py`, `shop/domain/`, `tests/test_import_graph.py`. That is expected at phase 0. Do not create a stub to satisfy a check, and do not skip the check silently. Write `not yet present: <path>` in the plan block and `not verified: <command> (file does not exist yet)` in the report. The phase 0 task is the one that brings those files into existence, and it is the only task allowed to create them.

## 2. Print the plan, then write

Every task, before the first edit, print this block and nothing else:

```
PLAN
phase: 0 | 1 | 2 | 3 | 4
task: <one sentence, the outcome, not the activity>
layer: domain | application | adapters | interface
files I will change: <exact paths>
files I will read but not change: <exact paths>
governing rule: "<verbatim from AGENTS.md>"
governing doc line: "<verbatim from docs/contracts-en.md, with its rule ID>"
tests I will run: <exact commands>
open questions: <numbered list, or none>
```

Then:

- If `open questions` is not `none`, stop. Do not write code. Wait for answers.
- If a file you will change sits outside the layer named, you are crossing a boundary: do §3 first.
- Keep the block. When you finish, `git diff --stat` must list exactly those files and no others.

One task at a time. Finish it, report it (§12), stop. Do not start the next thing you notice.

## 3. Boundaries

The four layers and what each may import (architecture §2):

| Layer | May import |
|---|---|
| `shop/domain/` | the standard library only |
| `shop/application/` | `domain` and port definitions |
| `shop/adapters/` | `domain`, `application`, third-party libraries |
| `shop/interface/` | `application`, `composition.py` |

`composition.py` is the only file that knows which adapter is real.

Before you change a file in a layer other than the one your task was given, stop and print:

```
BOUNDARY CROSSING
from: <layer>/<file>
to: <layer>/<file>
why the task needs it: <one sentence>
what breaks if I stay inside my layer: <one sentence>
the version that stays inside my layer: <one sentence, or "none">
```

Wait for approval. A failing test is not permission. A single import line is a boundary crossing; there is no small one. You may never cross a boundary to make a test pass, to make an import resolve, or to clean something up while you are there.

## 4. The invariants

These are the architecture. Each has a test, and the tests are the contract (architecture §8.2, phase-1-spec §1 and §10).

1. `impose()` is a pure function: inputs in, result out. No database, no files, no clock, no randomness. Same input, same output, forever. (spec §1.1)
2. `price_order()` reads `sheet_count`. It never computes one. If two places compute a sheet count, one of them is a bug. (spec §1.2)
3. Facts are snapshotted onto the order: `sheet_count`, `paper_price_snapshot`, `margin_snapshot`, `price_rule`, `total_piasters`, `priced_at`. Changing a price today never changes an order from yesterday. (spec §1.3, §6.4)
4. No decision on the operator. Anything needing judgement becomes an `ExceptionEvent` with a kind, and the screen says one Arabic sentence. (spec §1.4)
5. No production without an approval recorded on the same `PreviewVersion` the current imposition was computed from. (architecture §8.2 #4)
6. The layout is cuttable by straight lines end to end: every card edge sits on a cut line that runs the full length of the sheet. No free-form packing. (architecture §8.2 #3, spec §5.3)
7. Money: integer piasters only, `total = sum(payments) + balance` always, rounding through `ceil_to`. (architecture §8.2 #5)
8. Files are addressed by their sha256 through `BlobStore`. A row points at a digest. A blob with no row and a row with no blob are both failures. (architecture §4.3, §8.2 #7)
9. State changes only through `TRANSITIONS` and its guards in `shop/domain/order_status.py`, and every change writes a `StatusEvent` with who and when. Adding a state is allowed. Changing what an existing state means is a contract change. (spec §4, architecture §7.3)
10. Sizes, gaps, margins, prices, and thresholds come from rows (`SheetSize`, `CardSize`, `PaperType`, `PriceRule`, `ShopSettings`), never from a constant in code. (spec §5.3)
11. Outward effects go through `OutboxMessage` with a `dedupe_key`, sent by the worker after the commit. Never inside `transaction.atomic`. (architecture §2.5)
12. Build the current phase only. A later phase's table is an empty column or a port with a fake, never an implementation. (architecture §7)

## 5. Dependencies

Approved and present: Django, PyMuPDF, pytest, hypothesis, and on Windows only (phase 2 and later) pywin32 and NSSM. Pin exact versions in `requirements.txt`. Nothing else is approved.

A new package, a version bump, a new service, a new port, a new scheduled task, or a new third-party API needs approval before you write the import. Print:

```
DEPENDENCY PROPOSAL
package and exact version:
what it does for us:
why the standard library or an approved package cannot:
cost: install size, update risk on one Windows shop PC, licence
where it is imported: adapters/ only
what I do if you say no:
```

Then stop.

Never `pip install` inside a task. Never edit `requirements.txt` without approval. Never upgrade Django, SQLite, or Python. Never add a package that needs a compiler, a daemon, or a background service.

## 6. Scope

- One task, one outcome. Finish it, report it, stop.
- No drive-by fixes. Something wrong outside your task goes under `noticed, not fixed` in the report. You do not touch it.
- No reformatting a file you did not otherwise change. No whitespace-only diffs. No import sorting across the repo.
- No renames for taste. No moving files. No splitting a module "for clarity" unless that is the task.
- No deleting code you do not understand. If you believe code is dead, prove it with `rg -n "<name>"`, report it, and leave it.
- No new file when an existing file is the right home.
- Never widen the task. "It also needed" belongs in the report, not in the diff.
- Phase gate: phase 0 is not done until its exit criterion holds (copy `C:\ShopData`, delete it, restore it in under an hour, same row count, architecture §7.2). Do not start phase 1 while a phase 0 item is missing. Do not start phase 2 while phase 1's end-to-end test is red.
- Do not leave the repo red. If you cannot finish, revert to the last green state and report where you stopped.

## 7. Code quality

Every line here is checkable, so check it.

- Type hints on every function signature, including `-> None`. No `Any` outside an adapter boundary, and a comment there saying why.
- One job per function, about a screenful. If the middle of a function needs a comment to explain it, split the function.
- No boolean parameter that switches behaviour inside a function. Two functions with two names.
- Names say what the thing is: `sheet_count_for_quantity`, not `calc`, not `handle`, not `data`, not `helper`. `_piasters` on money, `_mm` on lengths.
- Raise, do not return a wrong answer. Impossible input raises a named domain exception (`ImpossibleLayout`, `CardTooLarge`, `NoCurrentImposition`). Never return `0`, `None`, or `[]` in place of an error.
- Never `except: pass`. Never `except Exception: return`. Catch what you can handle and let the rest reach the screen as one Arabic sentence plus a four-letter code (architecture §7.2).
- No dead code, no commented-out code, no unused import, no unreachable branch.
- `# TODO(name, date):` or nothing at all. A TODO without an owner is not allowed.
- No comment that restates the line below it. Comment the why, once, where it is not obvious.
- Deterministic by construction: pass `now` in, never call it inside the domain. No iteration over an unordered set where order matters.
- No `print`. Use the logger. Logs never carry a customer name, a phone number, a token, a key, or a full payload. Log the order id and the four-letter code.
- Follow the formatter and linter already configured in `pyproject.toml`. Do not introduce a second style.
- User-facing strings are Arabic, one sentence, no printing jargon, and never a question the operator cannot answer. The copy comes from the spec. If it is not there, ask for it.

## 8. Tests

- Anything numeric or geometric gets a test before the code: imposition, pricing, transitions.
- `impose()` also gets property tests with hypothesis (architecture §8.3): every card placed, no overlap, gap respected, inside the usable area, cuttable, deterministic.
- Never change an expected number to get green. The numbers in spec §10.1 are the business. If one looks wrong, stop and ask.
- Never `skip`, `xfail`, `assert True`, or delete a test. Never weaken an assertion to `is not None`.
- Never mock the domain. It is pure. Call it.
- Adapters get a fake and a contract test that runs the same assertions against the fake and the real implementation (architecture §8.1).
- One end-to-end test through the Django test client: record, impose, price, preview, approve, print file (architecture §8.1).
- You cannot test the printer or Photoshop. Say so in the report instead of writing a test that pretends to.

## 9. Definition of done

You are done only when every line below is true and its output is in your report. Paste the command output, not a summary of it.

```
python -m pytest -q                                  # all pass, no skips
python -m pytest tests/test_import_graph.py -q        # 1 passed
python manage.py check                                # System check identified no issues
python manage.py makemigrations --check --dry-run     # No changes detected
rg -n "float\(|round\(" -g '*.py' shop                # no hits on a money path
git diff --stat                                       # exactly the files in your plan
```

Plus, in words:

- what changed, one line per file, and why
- which invariant or spec section each change serves
- what you could not verify, and why
- what you noticed and did not fix

If a command cannot run yet because the repo is still being built (§1, fresh repository), say which one and why. Do not invent a passing result.

## 10. Never

1. Change a migration that has shipped. Add a new one. Every migration on `main` is frozen.
2. Change a public contract: `ImpositionRequest`, `ImpositionResult`, `price_order` and `PriceQuote`, the `OrderStatus` values and what a `TRANSITIONS` entry means, `DesignRenderer.render`, blob addressing, `OutboxMessage` and its channel names, the relay routes under `/api/v1/`, or the version strings in `contracts.py`. A change there is a new document version and a migration plan, not a commit.
3. Edit generated files: migrations by hand, `*.pyc`, `__pycache__`, `blobs/`, `snapshots/`, `invoices/`, `logs/`, anything under `C:\ShopData`. Model change means generate a migration; never hand-write SQL.
4. Invent a requirement: a size, a price, a percentage, a threshold, a state, a screen, a field, a sentence of Arabic. Missing means ask.
5. Put business logic in a Django model: no `save()` or `clean()` that computes a price or decides a transition, no signal that changes state, no manager that decides. The model stores, the use case decides, the domain computes.
6. Compute a sheet count, a capacity, or a price anywhere but its owner.
7. Use `float` for money, or store piasters in a `DecimalField` and convert later.
8. Call the network, the printer, Photoshop, or WhatsApp inside a transaction, inside a view, or inside a state transition.
9. Write customer data, tokens, or keys into a log, a comment, a fixture, a test, or the repo.
10. Add an abstraction "for the future": a repository over the ORM, a unit of work, an event bus, CQRS, a plugin registry, a DI container, Docker. Architecture §3.2 rejects these by name.
11. Guess. Not a number, not a rule, not a file's purpose, not a requirement.
12. Leave the repo with a failing test, a disabled test, or a half-finished file.

## 11. Stop and ask

Stop, and do not write code, when any of these is true:

1. The task needs a file in a layer other than the one you were given.
2. The task needs a new package, version, service, port, scheduled task, table, or external API.
3. The task would change a public contract (§10.2).
4. The task would change a migration that already exists.
5. Two documents disagree, or a document disagrees with the code, or the documents are silent where you need a rule.
6. A number is missing: a card size, a paper price, a margin, a minimum, a deposit percentage, a threshold, a gap.
7. The task names a screen, a field, a state, or a message that the documents do not define.
8. The only fix you can see means deleting or rewriting code you did not write in this task.
9. A test fails and you cannot explain why in one sentence.
10. The work needs more files than your plan listed.
11. You are about to write a second way to compute something that already exists.
12. The change would reach a customer, the owner's phone, the printer, or the network.
13. You cannot tell which phase the task belongs to, or the task would build something a later phase owns.
14. You cannot read the governing Arabic section with confidence.

Format for a question: what you were doing, what you found, the options you see, your pick and why, and what you will do if nobody answers. One message, not five.

## 12. Report shape

End every task with exactly this. No other format, no extra sections.

```
DONE | BLOCKED
task: <one sentence>
changed: <path> - <why, one line>        (one line per file, or "nothing")
tests: <command> -> <the result line, pasted>
import graph: pass | fail
warnings: 0 | <count and the text>
migrations: none | <name>
scope: <git diff --stat, pasted>
not verified: <list, or "nothing">
noticed, not fixed: <list, or "nothing">
next step: <one line> | needs approval: <what>
```

If you are blocked, the same shape with `BLOCKED` and the blocking question in `next step`. A blocked report is a good report. A guess is not.
