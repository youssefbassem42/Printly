"""Frozen contract version strings.

These live in shop/contracts.py, one version string each, per docs/contracts-en.md §F.
A change to any of them is a new document version and a migration plan, not a contract
change made in the wrong place (AGENTS.md §10.2).

Do not invent a name or a value that is not in the extract. The values below are copied
exactly from docs/contracts-en.md §F.
"""

GRID_V1 = "grid-v1"
PRICING_V1 = "pricing-v1"
STATUS_V1 = "status-v1"
RENDERER_V1 = "renderer-v1"
BLOB_V1 = "blob-v1"
OUTBOX_V1 = "outbox-v1"
RELAY_V1 = "relay-v1"
