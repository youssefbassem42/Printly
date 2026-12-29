"""Card-data fields and Arabic labels for the operator screens.

The card data set is intentionally small and lives in one place so it can grow
when templates define their own fields. The seeded visiting-card template uses
four fields; the other card types keep the stage-5 fixed three.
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
    CardField(name="title", label="المسمى الوظيفي"),
    CardField(name="address", label="العنوان"),
)
CARD_DATA_FIELDS_BY_NAME: dict[str, CardField] = {
    field.name: field for field in CARD_DATA_FIELDS
}
DEFAULT_CARD_DATA_FIELD_NAMES: tuple[str, ...] = ("name", "date", "phone")
CARD_DATA_FIELD_NAMES_BY_CARD_TYPE: dict[str, tuple[str, ...]] = {
    "visiting_card": ("name", "title", "phone", "address"),
}


def card_fields_for_card_type(card_type: str) -> tuple[CardField, ...]:
    field_names = CARD_DATA_FIELD_NAMES_BY_CARD_TYPE.get(
        card_type, DEFAULT_CARD_DATA_FIELD_NAMES
    )
    return tuple(CARD_DATA_FIELDS_BY_NAME[name] for name in field_names)


def card_field_names_for_card_type(card_type: str) -> tuple[str, ...]:
    return tuple(field.name for field in card_fields_for_card_type(card_type))
