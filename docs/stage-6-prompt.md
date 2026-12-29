# Stage 6 of 6: run it for real, then put a demo online

`AGENTS.md` and `docs/contracts-en.md` are in force and already read. This file adds only what stage 6 needs. If it appears to contradict either, stop and ask (AGENTS.md §11).

Numbering: `phase: 1`, `stage: 6 of 6` in your PLAN block.

## Two different things, do not mix them

**The real thing runs on the shop's PC.** That is the architecture: the engine, the database and the files live on that machine and work with the network down. One real order is run there, and that is the delivery.

**A demo goes on a free host.** It exists so the owner can look at it from his phone and show it to someone. It is not where the shop works, and no real order is entered into it.

Free hosts sleep, and their disks are ephemeral: a free instance that redeploys loses its SQLite file and its uploaded files. That is fatal for real data and harmless for a demo with seeded sample data. Say this plainly in the README you write, so nobody later mistakes the demo for the system.

## Part A: the shop PC

1. A management command `seed_demo` that creates a shop settings row, the seven card types, two paper types with prices, one price rule, and one template with a sample design, so a fresh install is usable in one command.
2. A `run.ps1` that starts the app on the shop PC and opens the browser at it. No console window left in the operator's face.
3. The backup script: `VACUUM INTO` a snapshot to a second disk on an hourly schedule, and a nightly copy off the machine. Write it as a script plus a scheduled task, not as a paragraph of instructions.
4. The restore drill, written as a numbered procedure with the commands, and performed once. Record how long it took and where it broke.

## Part B: the demo

A `Dockerfile` and a `render.yaml` (or the equivalent for the free host you pick) that runs the same code with `DEBUG=False`, a generated secret key from an environment variable, `ALLOWED_HOSTS` from the environment, and `seed_demo` run at first boot. Sample data only. A banner at the top of every screen saying it is a demo, in Arabic.

If the free host cannot run the app without changes to the code, stop and say so rather than adding a settings branch that only exists for the demo.

## Part C: the real order

Run one real order from the shop through the system, from the first screen to the printed sheet. Record: the card type, the quantity, the paper, the sheet count the system produced, the sheet count the owner would have used by hand, and the time each took.

That comparison is the deliverable of the whole phase. Put it in `docs/trial-1.md` as a small table with the real numbers.

## Acceptance

```
python -m pytest -q
ruff check .
mypy .
python manage.py check --deploy
```

Plus: the demo URL opens and shows the banner; the backup script produces a snapshot file; the restore drill has been performed once and its timing recorded; `docs/trial-1.md` exists with real numbers.

## You are done when

1. A fresh machine can go from clone to a usable app with two commands.
2. The backup runs on a schedule and has produced at least one snapshot.
3. The restore drill has been done once, not just written.
4. The demo is online, seeded, banner-marked, and `DEBUG=False`.
5. `docs/trial-1.md` holds the first real order and the comparison against the manual method.
6. Nothing in the code knows whether it is running on the shop PC or the demo host, except configuration.

## Stop and ask if

- The free host needs a code change rather than configuration.
- The backup target the owner has in mind does not exist yet; do not invent a storage account.
- The real order cannot be run because a template is missing or a paper price is unknown. That is an owner question, not a code question.

## Report shape

`STAGE 6 DONE | demo <url> | backup snapshots <n> | restore <minutes> | trial 1: <sheets system> vs <sheets manual>, <time system> vs <time manual> | not verified: <none or what>`
