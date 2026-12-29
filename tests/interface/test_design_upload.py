"""Tests for the design-upload demo (DESIGN_UPLOAD_ENABLED).

Covers: PDF size detection, PNG size entry, oversized rejection, and flag-off behaviour.
"""

from pathlib import Path

import fitz
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, override_settings
from django.urls import reverse

from shop.adapters.db.models import Order, PaperType


def _make_pdf(tmp_path: Path, width_mm: float = 100.0, height_mm: float = 70.0) -> Path:
    pdf_path = tmp_path / "design.pdf"
    doc = fitz.open()
    doc.new_page(width=width_mm * 72 / 25.4, height=height_mm * 72 / 25.4)
    doc.save(str(pdf_path))
    return pdf_path


def _make_png(tmp_path: Path) -> Path:
    png_path = tmp_path / "design.png"
    pixmap = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 200, 200), False)
    pixmap.save(str(png_path))
    return png_path


def _uploaded_file(path: Path) -> SimpleUploadedFile:
    return SimpleUploadedFile(
        name=path.name,
        content=path.read_bytes(),
        content_type="application/pdf" if path.suffix.lower() == ".pdf" else "image/png",
    )


def _walk_to_upload(operator_client: Client, shop_data: dict[str, object]) -> None:
    del shop_data
    response = operator_client.post(
        reverse("shop:new_order"), {"card_type": "wedding"}
    )
    assert response.status_code == 302
    response = operator_client.post(
        reverse("shop:customer"), {"name": "Test Customer", "phone": "01000000000"}
    )
    assert response.status_code == 302


def test_pdf_upload_detects_size_and_shows_arabic(
    operator_client: Client,
    shop_data: dict[str, object],
    tmp_path: Path,
) -> None:
    del shop_data
    with override_settings(DESIGN_UPLOAD_ENABLED=True):
        _walk_to_upload(operator_client, {})

        pdf_path = _make_pdf(tmp_path, width_mm=100.0, height_mm=70.0)
        response = operator_client.post(
            reverse("shop:design_upload"),
            {"design_file": _uploaded_file(pdf_path)},
        )
        assert response.status_code == 302
        assert response.url == reverse("shop:confirm")

        confirm = operator_client.get(reverse("shop:confirm"))
        assert confirm.status_code == 200
        html = confirm.content.decode("utf-8")
        assert "مقاس التصميم 100×70 مم" in html  # noqa: RUF001

        # Proceed through confirm to quantity_paper.
        assert operator_client.post(reverse("shop:confirm"), {}).status_code == 302


def test_png_upload_asks_for_size_with_defaults(
    operator_client: Client,
    shop_data: dict[str, object],
    tmp_path: Path,
) -> None:
    del shop_data
    with override_settings(DESIGN_UPLOAD_ENABLED=True):
        _walk_to_upload(operator_client, {})

        png_path = _make_png(tmp_path)
        response = operator_client.get(reverse("shop:design_upload"))
        assert response.status_code == 200
        html = response.content.decode("utf-8")
        assert 'name="width_mm"' in html
        assert 'value="100"' in html
        assert 'name="height_mm"' in html
        assert 'value="70"' in html

        response = operator_client.post(
            reverse("shop:design_upload"),
            {
                "design_file": _uploaded_file(png_path),
                "width_mm": "120",
                "height_mm": "85",
            },
        )
        assert response.status_code == 302
        assert response.url == reverse("shop:confirm")

        confirm = operator_client.get(reverse("shop:confirm"))
        assert confirm.status_code == 200
        html = confirm.content.decode("utf-8")
        assert "مقاس التصميم 120×85 مم" in html  # noqa: RUF001


def test_oversized_design_is_rejected(
    operator_client: Client,
    shop_data: dict[str, object],
    tmp_path: Path,
) -> None:
    del shop_data
    with override_settings(DESIGN_UPLOAD_ENABLED=True):
        _walk_to_upload(operator_client, {})

        # Sheet is 480x330 mm with 6 mm margins; 500x400 mm does not fit.
        pdf_path = _make_pdf(tmp_path, width_mm=500.0, height_mm=400.0)
        response = operator_client.post(
            reverse("shop:design_upload"),
            {"design_file": _uploaded_file(pdf_path)},
        )
        assert response.status_code == 200
        html = response.content.decode("utf-8")
        assert "لا يناسب" in html
        # The draft must not have advanced to confirm.
        redirect = operator_client.get(reverse("shop:confirm"))
        assert redirect.url == reverse("shop:design_upload")


def test_unreadable_file_is_rejected(
    operator_client: Client,
    shop_data: dict[str, object],
    tmp_path: Path,
) -> None:
    del shop_data
    with override_settings(DESIGN_UPLOAD_ENABLED=True):
        _walk_to_upload(operator_client, {})

        bad_path = tmp_path / "bad.pdf"
        bad_path.write_bytes(b"this is not a valid PDF file at all")
        response = operator_client.post(
            reverse("shop:design_upload"),
            {"design_file": _uploaded_file(bad_path)},
        )
        assert response.status_code == 200
        html = response.content.decode("utf-8")
        assert "لا يمكن قراءة الملف" in html


def test_upload_step_does_not_exist_when_flag_off(
    operator_client: Client,
    shop_data: dict[str, object],
) -> None:
    del shop_data
    with override_settings(DESIGN_UPLOAD_ENABLED=False):
        _walk_to_upload(operator_client, {})

        # The upload URL redirects back to card_data when the flag is off.
        response = operator_client.get(reverse("shop:design_upload"))
        assert response.status_code == 302
        assert response.url == reverse("shop:card_data")

        # card_data still renders the template field form.
        response = operator_client.get(reverse("shop:card_data"))
        assert response.status_code == 200
        html = response.content.decode("utf-8")
        assert "بيانات الكارت" in html


def test_upload_flow_creates_order_with_uploaded_design(
    operator_client: Client,
    shop_data: dict[str, object],
    tmp_path: Path,
) -> None:
    """End-to-end upload flow creates an order with the uploaded design."""
    with override_settings(DESIGN_UPLOAD_ENABLED=True):
        _walk_to_upload(operator_client, shop_data)

        pdf_path = _make_pdf(tmp_path, width_mm=90.0, height_mm=200.0)
        response = operator_client.post(
            reverse("shop:design_upload"),
            {"design_file": _uploaded_file(pdf_path)},
        )
        assert response.status_code == 302
        assert operator_client.post(reverse("shop:confirm"), {}).status_code == 302

        paper = shop_data["thick_paper"]
        assert isinstance(paper, PaperType)
        response = operator_client.post(
            reverse("shop:quantity_paper"),
            {
                "quantity_cards": "13",
                "paper_type_id": str(paper.pk),
            },
        )
        assert response.status_code == 302
        order = Order.objects.order_by("-pk").first()
        assert order is not None
        design = order.designs.order_by("-pk").first()
        assert design is not None
        assert design.width_mm == 90
        assert design.height_mm == 200
        assert response.url == reverse("shop:price", args=[order.pk])
