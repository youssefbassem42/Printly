"""Fixed card-data fields and Arabic labels for the operator screens.

The card data set is intentionally small for stage 5 and lives in one place so
it can grow when templates define their own fields.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class CardField:
    name: str
    label: str


CARD_DATA_FIELDS: tuple[CardField, ...] = (
    CardField(name="name", label="الاسم"),
    CardField(name="date", label="التاريخ"),
    CardField(name="phone", label="الهاتف"),
)
CARD_DATA_FIELD_NAMES: tuple[str, ...] = tuple(field.name for field in CARD_DATA_FIELDS)
