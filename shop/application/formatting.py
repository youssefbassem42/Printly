"""Display-edge formatting and input parsing for integer piaster amounts (P-9, D-4)."""

_CARD_TYPE_LABELS: dict[str, str] = {
    "wedding": "أفراح",
    "funeral": "جنائز",
    "personal_card": "كروت شخصية",
    "doctor_prescription": "روشتات دكاترة",
    "visiting_card": "كارت زيارة",
    "sebua": "كارت سبوع",
    "teacher_notes": "مذكرات مدرسين",
}


def card_type_label(card_type: str) -> str:
    return _CARD_TYPE_LABELS.get(card_type, card_type)


def format_piasters(amount_piasters: int) -> str:
    if not isinstance(amount_piasters, int) or isinstance(amount_piasters, bool):
        raise ValueError("amount must be integer piasters")
    sign = "-" if amount_piasters < 0 else ""
    absolute = abs(amount_piasters)
    return f"{sign}{absolute // 100}.{absolute % 100:02d}"


def parse_pounds_to_piasters(raw: str) -> int:
    """Parse an operator-entered pound amount using integer arithmetic only."""
    amount_piasters = parse_nonnegative_pounds_to_piasters(raw)
    if amount_piasters <= 0:
        raise ValueError("amount must be positive")
    return amount_piasters


def parse_nonnegative_pounds_to_piasters(raw: str) -> int:
    """Parse a pound amount that may be zero without using float."""
    text = raw.strip()
    if not text or text.startswith(("+", "-")):
        raise ValueError("amount must be a nonnegative number")
    whole_part, separator, fraction_part = text.partition(".")
    if not whole_part.isdecimal():
        raise ValueError("amount must be a number")
    if separator:
        if not fraction_part or not fraction_part.isdecimal() or len(fraction_part) > 2:
            raise ValueError("amount may have at most two decimal places")
        fraction = fraction_part.ljust(2, "0")
    else:
        fraction = "00"
    return int(whole_part) * 100 + int(fraction)


def parse_cm_to_mm(raw: str) -> int:
    """Parse centimetres with at most one decimal into integer millimetres."""
    text = raw.strip()
    if not text or text.startswith(("+", "-")):
        raise ValueError("length must be a positive number")
    whole_part, separator, fraction_part = text.partition(".")
    if not whole_part.isdecimal():
        raise ValueError("length must be a number")
    if separator:
        if not fraction_part or not fraction_part.isdecimal() or len(fraction_part) > 1:
            raise ValueError("length may have at most one decimal place")
        mm = int(whole_part) * 10 + int(fraction_part)
    else:
        mm = int(whole_part) * 10
    if mm <= 0:
        raise ValueError("length must be positive")
    return mm


def format_cm_from_mm(length_mm: int) -> str:
    """Format integer millimetres as centimetres with at most one decimal."""
    whole = length_mm // 10
    remainder = length_mm % 10
    if remainder == 0:
        return str(whole)
    return f"{whole}.{remainder}"
