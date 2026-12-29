"""Order status state machine for contract status-v1.

Pure domain code: standard library only, no Django, no I/O.
"""

from enum import StrEnum


class OrderStatus(StrEnum):
    DRAFT = "draft"
    PREVIEW = "preview"
    REVISION = "revision"
    APPROVED = "approved"
    IN_PRODUCTION = "in_production"
    READY = "ready"
    DELIVERED = "delivered"
    CANCELED = "canceled"


class IllegalTransition(Exception):
    """The requested status change is not allowed by TRANSITIONS."""


# (from_status, to_status) -> (actor, condition), matching contracts-en.md S-2 row for row.
TRANSITIONS: dict[tuple[str, str], tuple[str, str]] = {
    (
        OrderStatus.DRAFT,
        OrderStatus.PREVIEW,
    ): (
        "operator",
        "data complete, customer confirmed name and date on screen, design file uploaded",
    ),
    (
        OrderStatus.PREVIEW,
        OrderStatus.REVISION,
    ): ("operator", "a written note on the version"),
    (
        OrderStatus.REVISION,
        OrderStatus.PREVIEW,
    ): ("operator", "a new preview version with a new number"),
    (
        OrderStatus.PREVIEW,
        OrderStatus.APPROVED,
    ): ("customer", "an approval recorded on the current version"),
    (
        OrderStatus.APPROVED,
        OrderStatus.IN_PRODUCTION,
    ): (
        "system",
        "the print file generated from that same approved version. No deposit condition (C0)",
    ),
    (
        OrderStatus.IN_PRODUCTION,
        OrderStatus.READY,
    ): ("operator", "printing finished"),
    (
        OrderStatus.READY,
        OrderStatus.DELIVERED,
    ): ("operator", "the balance collected or recorded as a debt"),
    (
        OrderStatus.DRAFT,
        OrderStatus.CANCELED,
    ): ("owner", "a written reason"),
    (
        OrderStatus.PREVIEW,
        OrderStatus.CANCELED,
    ): ("owner", "a written reason"),
    (
        OrderStatus.REVISION,
        OrderStatus.CANCELED,
    ): ("owner", "a written reason"),
    (
        OrderStatus.APPROVED,
        OrderStatus.CANCELED,
    ): ("owner", "a written reason"),
    (
        OrderStatus.IN_PRODUCTION,
        OrderStatus.CANCELED,
    ): ("owner", "a written reason"),
    (
        OrderStatus.READY,
        OrderStatus.CANCELED,
    ): ("owner", "a written reason"),
}

STATUSES: frozenset[str] = frozenset(status.value for status in OrderStatus)


def can_transition(from_status: str, to_status: str, actor: str) -> bool:
    entry = TRANSITIONS.get((str(from_status), str(to_status)))
    return entry is not None and entry[0] == actor


def next_statuses(from_status: str) -> set[str]:
    current = str(from_status)
    return {to_status for (source, to_status) in TRANSITIONS if source == current}
