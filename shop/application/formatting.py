"""Display-edge formatting and input parsing for integer piaster amounts (P-9, D-4)."""

import re

_CARD_TYPE_LABELS: dict[str, str] = {
    "wedding": "أفراح",
    "funeral": "جنائز",
    "personal_card": "كروت شخصية",
    "doctor_prescription": "روشتات دكاترة",
    "visiting_card": "كارت زيارة",
    "sebua": "كارت سبوع",
    "teacher_notes": "مذكرات مدرسين",
}


ARABIC_MONTHS: tuple[str, ...] = (
    "يناير",
    "فبراير",
    "مارس",
    "أبريل",
    "مايو",
    "يونيو",
    "يوليو",
    "أغسطس",
    "سبتمبر",
    "أكتوبر",
    "نوفمبر",
    "ديسمبر",
)

_ORDER_STATUS_LABELS: dict[str, str] = {
    "draft": "مسودة",
    "preview": "معاينة",
    "revision": "تعديل",
    "approved": "معتمد",
    "in_production": "قيد الطباعة",
    "ready": "جاهز",
    "delivered": "تم التسليم",
    "canceled": "ملغي",
}


def card_type_label(card_type: str) -> str:
    return _CARD_TYPE_LABELS.get(card_type, card_type)


def order_status_label(status: str) -> str:
    return _ORDER_STATUS_LABELS.get(status, status)


def format_arabic_date(year: int, month: int, day: int) -> str:
    return f"{day} {ARABIC_MONTHS[month - 1]} {year}"


_ISO_DATE_PATTERN = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")


def format_iso_date_to_arabic(value: str) -> str:
    """Render an ISO date as an Arabic date. Any other value comes back unchanged."""
    match = _ISO_DATE_PATTERN.match(value.strip())
    if match is None:
        return value
    year, month, day = (int(part) for part in match.groups())
    if not (1 <= month <= 12 and 1 <= day <= 31):
        return value
    return format_arabic_date(year, month, day)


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
