"""Arabic one-page invoice PDF renderer (stage 5)."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date, datetime
from html import escape
from pathlib import Path
from typing import Any

import fitz

from shop.adapters.db.models import ShopSettings
from shop.adapters.render.arabic import insert_rtl_html
from shop.application.formatting import (
    card_type_label,
    format_arabic_date,
    format_piasters,
)
from shop.application.use_cases import balance_from_payments

# Order and payment rows are untyped at this adapter boundary; Any is confined here.
_FIXED_PDF_DATE = "D:20000101000000Z"
_PAGE_WIDTH_PT = 595
_PAGE_HEIGHT_PT = 842
_PAYMENT_KIND_ARABIC = {"deposit": "عربون", "payment": "دفعة", "balance": "رصيد"}


def _invoice_date_text(
    invoice_date: date | datetime | str | None,
    order: Any,
) -> str:
    from django.utils import timezone

    if isinstance(invoice_date, datetime):
        value = timezone.localtime(invoice_date)
    elif isinstance(invoice_date, date):
        value = timezone.datetime(
            invoice_date.year, invoice_date.month, invoice_date.day
        )
    elif isinstance(invoice_date, str):
        return invoice_date
    else:
        fallback = getattr(order, "priced_at", None) or getattr(order, "created_at", None)
        if isinstance(fallback, datetime):
            value = timezone.localtime(fallback)
        elif isinstance(fallback, date):
            value = timezone.datetime(
                fallback.year, fallback.month, fallback.day
            )
        else:
            return ""
    return format_arabic_date(value.year, value.month, value.day)


def _payment_date_text(paid_at: object) -> str:
    from django.utils import timezone

    if isinstance(paid_at, datetime):
        local = timezone.localtime(paid_at)
        return format_arabic_date(local.year, local.month, local.day)
    if isinstance(paid_at, date):
        return format_arabic_date(paid_at.year, paid_at.month, paid_at.day)
    return str(paid_at)


def _payment_rows(payments: list[Any]) -> str:
    if not payments:
        return "<tr><td colspan='3'>لا توجد دفعات</td></tr>"
    rows: list[str] = []
    for payment in payments:
        kind = str(payment.kind)
        kind_label = _PAYMENT_KIND_ARABIC.get(kind, kind)
        paid_date = _payment_date_text(payment.paid_at)
        amount = format_piasters(int(payment.amount_piasters))
        rows.append(
            "<tr>"
            f"<td>{escape(kind_label)}</td>"
            f"<td>{escape(paid_date)}</td>"
            f"<td>{escape(amount)} جنيه</td>"
            "</tr>"
        )
    return "".join(rows)


def render_invoice(
    order: Any,
    payments: Iterable[Any],
    out_path: str | Path,
    invoice_date: date | datetime | str | None = None,
) -> Path:
    output = Path(out_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    payment_list = list(payments)
    if order.total_piasters is None:
        raise ValueError("cannot invoice an unpriced order")
    total_piasters = int(order.total_piasters)
    payments_total = sum(int(payment.amount_piasters) for payment in payment_list)
    balance_piasters = balance_from_payments(total_piasters, payments_total)
    settings_row = ShopSettings.objects.filter(pk=1).first()
    shop_name = str(settings_row.shop_name) if settings_row is not None else "المطبعة"
    shop_phone = str(settings_row.shop_phone) if settings_row is not None else ""
    shop_address = str(settings_row.shop_address) if settings_row is not None else ""
    display_date = _invoice_date_text(invoice_date, order)
    customer_name = str(order.customer.name)
    card_type = card_type_label(str(order.card_type))
    paper_name = str(order.paper_type.name)
    sheet_count = int(order.sheet_count or 0)
    html = f"""
    <html dir="rtl" lang="ar"><body>
      <h1>{escape(shop_name)} - فاتورة</h1>
      <p>رقم الطلب: {int(order.pk)}</p>
      <p>التاريخ: {escape(display_date)}</p>
      <p>العميل: {escape(customer_name)}</p>
      <p>نوع الكارت: {escape(card_type)}</p>
      <p>الكمية: {int(order.quantity_cards)} كارت</p>
      <p>الورق: {escape(paper_name)}</p>
      <p>عدد الأوراق: {sheet_count}</p>
      {f"<p>الهاتف: {escape(shop_phone)}</p>" if shop_phone else ""}
      {f"<p>العنوان: {escape(shop_address)}</p>" if shop_address else ""}
      <h2>المبالغ</h2>
      <p>الإجمالي: {escape(format_piasters(total_piasters))} جنيه</p>
      <p>المدفوع: {escape(format_piasters(payments_total))} جنيه</p>
      <p>المتبقي: {escape(format_piasters(balance_piasters))} جنيه</p>
      <h2>الدفعات</h2>
      <table>
        <tr><th>النوع</th><th>التاريخ</th><th>المبلغ</th></tr>
        {_payment_rows(payment_list)}
      </table>
    </body></html>
    """
    doc = fitz.open()
    try:
        page = doc.new_page(width=_PAGE_WIDTH_PT, height=_PAGE_HEIGHT_PT)
        insert_rtl_html(page, fitz.Rect(45, 45, 550, 797), html, font_size_pt=12)
        doc.set_metadata(
            {
                "title": "Printly invoice",
                "author": "Printly",
                "creator": "Printly",
                "producer": "Printly",
                "creationDate": _FIXED_PDF_DATE,
                "modDate": _FIXED_PDF_DATE,
            }
        )
        doc.save(str(output), garbage=4, deflate=True, no_new_id=True)
    finally:
        doc.close()
    return output
