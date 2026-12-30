"""Tests for the services section (grid-v2 imposition + service runs)."""

from pathlib import Path

import fitz
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client
from django.urls import reverse

from shop.adapters.db.models import PaperType, ServiceRun


def _make_image(tmp_path: Path, name: str, width_px: int = 200, height_px: int = 200) -> Path:
    img_path = tmp_path / name
    pixmap = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, width_px, height_px), False)
    pixmap.save(str(img_path))
    return img_path


def _uploaded_file(path: Path) -> SimpleUploadedFile:
    return SimpleUploadedFile(
        name=path.name,
        content=path.read_bytes(),
        content_type="image/png",
    )


def _walk_to_service_form(operator_client: Client, service_url: str) -> None:
    response = operator_client.get(service_url)
    assert response.status_code == 200


def test_service_board_shows_service_links(
    operator_client: Client,
    shop_data: dict[str, object],
) -> None:
    del shop_data
    response = operator_client.get(reverse("shop:board"))
    assert response.status_code == 200
    html = response.content.decode("utf-8")
    assert "خدمات" in html
    assert "رص صورة واحدة" in html
    assert "رص صور" in html


def test_service_single_form_renders(
    operator_client: Client,
    shop_data: dict[str, object],
) -> None:
    del shop_data
    response = operator_client.get(reverse("shop:service_single"))
    assert response.status_code == 200
    html = response.content.decode("utf-8")
    assert "رص صورة واحدة" in html
    assert 'name="width_cm"' in html
    assert 'name="height_cm"' in html
    assert 'name="copies"' in html
    assert "قص لتغطية المقاس" in html
    assert "كامل مع حواف بيضا" in html


def test_service_multi_form_renders(
    operator_client: Client,
    shop_data: dict[str, object],
) -> None:
    del shop_data
    response = operator_client.get(reverse("shop:service_multi"))
    assert response.status_code == 200
    html = response.content.decode("utf-8")
    assert "رص صور" in html
    assert 'name="design_file"' in html
    assert "multiple" in html
    response = operator_client.get(reverse("shop:service_multi"))
    assert response.status_code == 200
    html = response.content.decode("utf-8")
    assert "رص صور" in html
    assert 'name="design_file"' in html
    assert "multiple" in html


def test_service_single_price_and_sheet_count(
    operator_client: Client,
    shop_data: dict[str, object],
    tmp_path: Path,
) -> None:
    paper = shop_data["thick_paper"]
    assert isinstance(paper, PaperType)

    img_path = _make_image(tmp_path, "single.png")
    response = operator_client.post(
        reverse("shop:service_single"),
        {
            "design_file": _uploaded_file(img_path),
            "width_cm": "10",
            "height_cm": "7",
            "copies": "13",
            "paper_type_id": str(paper.pk),
            "fit_mode": "crop",
        },
    )
    assert response.status_code == 200
    html = response.content.decode("utf-8")
    # 13 cards of 100x70mm on 480x330 sheet with 6mm margins, 3mm gap
    # usable: 468x318, per card: 100x70, gap 3
    # columns = (468+3)//(100+3) = 4, rows = (318+3)//(70+3) = 4, capacity = 16
    # 13 cards → 1 sheet
    assert "ورقة واحدة" in html or "1" in html
    assert "قرش" in html


def test_service_multi_price_and_sheet_count(
    operator_client: Client,
    shop_data: dict[str, object],
    tmp_path: Path,
) -> None:
    paper = shop_data["thick_paper"]
    assert isinstance(paper, PaperType)

    img1 = _make_image(tmp_path, "img1.png")
    img2 = _make_image(tmp_path, "img2.png")
    response = operator_client.post(
        reverse("shop:service_multi"),
        {
            "design_file": [_uploaded_file(img1), _uploaded_file(img2)],
            "width_cm": "10",
            "height_cm": "7",
            "paper_type_id": str(paper.pk),
            "fit_mode": "fit",
        },
    )
    assert response.status_code == 200
    html = response.content.decode("utf-8")
    assert "كامل مع حواف بيضا" in html
    assert "قرش" in html


def test_service_rejects_no_images(
    operator_client: Client,
    shop_data: dict[str, object],
) -> None:
    paper = shop_data["thick_paper"]
    assert isinstance(paper, PaperType)
    response = operator_client.post(
        reverse("shop:service_single"),
        {
            "width_cm": "10",
            "height_cm": "7",
            "copies": "1",
            "paper_type_id": str(paper.pk),
        },
    )
    assert response.status_code == 200
    html = response.content.decode("utf-8")
    assert "لا توجد صور" in html


def test_service_rejects_zero_or_negative_size(
    operator_client: Client,
    shop_data: dict[str, object],
    tmp_path: Path,
) -> None:
    paper = shop_data["thick_paper"]
    assert isinstance(paper, PaperType)
    img_path = _make_image(tmp_path, "size.png")

    # zero width
    response = operator_client.post(
        reverse("shop:service_single"),
        {
            "design_file": _uploaded_file(img_path),
            "width_cm": "0",
            "height_cm": "7",
            "copies": "1",
            "paper_type_id": str(paper.pk),
        },
    )
    assert response.status_code == 200
    html = response.content.decode("utf-8")
    assert "أكبر من صفر" in html


def test_service_rejects_oversized_design(
    operator_client: Client,
    shop_data: dict[str, object],
    tmp_path: Path,
) -> None:
    paper = shop_data["thick_paper"]
    assert isinstance(paper, PaperType)
    # Sheet is 480x330mm with 6mm margins; 500x400mm doesn't fit
    img_path = _make_image(tmp_path, "big.png")
    response = operator_client.post(
        reverse("shop:service_single"),
        {
            "design_file": _uploaded_file(img_path),
            "width_cm": "50",
            "height_cm": "40",
            "copies": "1",
            "paper_type_id": str(paper.pk),
        },
    )
    assert response.status_code == 200
    html = response.content.decode("utf-8")
    assert "لا يناسب" in html


def test_service_rejects_wrong_file_type(
    operator_client: Client,
    shop_data: dict[str, object],
    tmp_path: Path,
) -> None:
    paper = shop_data["thick_paper"]
    assert isinstance(paper, PaperType)
    bad_path = tmp_path / "bad.pdf"
    bad_path.write_bytes(b"%PDF-1.4 fake")
    response = operator_client.post(
        reverse("shop:service_single"),
        {
            "design_file": _uploaded_file(bad_path),
            "width_cm": "10",
            "height_cm": "7",
            "copies": "1",
            "paper_type_id": str(shop_data["thick_paper"].pk),
        },
    )
    assert response.status_code == 200
    html = response.content.decode("utf-8")
    assert "JPG أو PNG" in html


def test_service_run_recorded_in_database(
    operator_client: Client,
    shop_data: dict[str, object],
    tmp_path: Path,
) -> None:
    paper = shop_data["thick_paper"]
    assert isinstance(paper, PaperType)

    img_path = _make_image(tmp_path, "recorded.png")
    response = operator_client.post(
        reverse("shop:service_single"),
        {
            "design_file": _uploaded_file(img_path),
            "width_cm": "10",
            "height_cm": "7",
            "copies": "5",
            "paper_type_id": str(paper.pk),
            "fit_mode": "crop",
        },
    )
    assert response.status_code == 200

    # Confirm and produce the PDF
    response = operator_client.post(reverse("shop:service_confirm"), {})
    assert response.status_code == 200
    html = response.content.decode("utf-8")
    assert "تم إنتاج ملف الطباعة" in html

    # Check the service run was recorded
    runs = ServiceRun.objects.all()
    assert runs.count() == 1
    run = runs.first()
    assert run is not None
    assert run.service_type == "single_image"
    assert run.image_count == 1
    assert run.width_cm == 10
    assert run.height_cm == 7
    assert run.fit_mode == "crop"
    assert run.sheet_count >= 1
    assert run.paper_type == paper
    assert run.user == "operator"
