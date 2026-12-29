from collections.abc import Iterator
from pathlib import Path

import fitz
import pytest
from django.test.utils import setup_databases, teardown_databases
from django.utils import timezone

from shop.adapters.db.models import (
    Approval,
    CardSize,
    CardType,
    Customer,
    Design,
    ImpositionRun,
    Order,
    PaperType,
    PreviewVersion,
    PriceRule,
    SheetSize,
    ShopSettings,
    StatusEvent,
)
from shop.adapters.render.print_pdf import render_print_file
from shop.application.use_cases import (
    ProductionBlocked,
    attach_design,
    create_order,
    create_preview,
    mark_ready,
    price_order_now,
    record_approval,
    run_imposition,
    start_production,
)
from shop.domain.order_status import IllegalTransition


@pytest.fixture(autouse=True)
def _django_database() -> Iterator[None]:
    old_config = setup_databases(verbosity=0, interactive=False)
    try:
        yield
    finally:
        teardown_databases(old_config, verbosity=0)


def _create_design_pdf(path: Path) -> None:
    doc = fitz.open()
    page = doc.new_page(width=90 * 72 / 25.4, height=200 * 72 / 25.4)
    page.draw_rect(fitz.Rect(10, 10, 100, 100), color=(1, 0, 0), fill=(1, 0, 0))
    doc.save(str(path))
    doc.close()


def _current_run(order: Order) -> ImpositionRun | None:
    run: ImpositionRun | None = ImpositionRun.objects.filter(order=order, is_current=True).first()
    return run


def _latest_approval(order: Order) -> Approval | None:
    approval: Approval | None = Approval.objects.filter(order=order).order_by("-created_at").first()
    return approval


def _latest_preview(order: Order) -> PreviewVersion | None:
    preview: PreviewVersion | None = (
        PreviewVersion.objects.filter(order=order).order_by("-version_no").first()
    )
    return preview


def test_order_from_draft_to_print_ready_pdf(tmp_path: Path) -> None:
    # 1. Create a customer, paper type, price rule, card size, sheet size, settings and design file.
    customer = Customer.objects.create(name="Test Customer", phone="01000000000")
    paper_type = PaperType.objects.create(name="Glossy", price_per_sheet_piasters=1500)
    price_rule = PriceRule.objects.create(
        margin_percent=40,
        rounding_step_piasters=500,
        minimum_price_piasters=0,
        deposit_percent=50,
    )
    CardSize.objects.create(card_type=CardType.WEDDING, width_mm=90, height_mm=200, is_active=True)
    sheet_size = SheetSize.objects.create(width_mm=480, height_mm=330, is_active=True)
    settings, _ = ShopSettings.objects.update_or_create(
        pk=1,
        defaults={
            "gap_mm": 3,
            "margins": {"top_mm": 6, "right_mm": 6, "bottom_mm": 6, "left_mm": 6},
            "default_price_rule": price_rule,
        },
    )
    design_file = tmp_path / "design.pdf"
    _create_design_pdf(design_file)

    # 2. Create an order for 13 cards of a 90 x 200 card at gap 3 and margin 6.
    order_record = create_order(
        Order.objects.create,
        customer=customer,
        card_type=str(CardType.WEDDING),
        quantity_cards=13,
        paper_type=paper_type,
    )
    order = Order.objects.get(pk=order_record.pk)
    design_record = attach_design(
        order,
        Design.objects.create,
        file=str(design_file),
        width_mm=90,
        height_mm=200,
    )
    design = Design.objects.get(pk=design_record.pk)

    # 3. Run the imposition: 6 per sheet and 3 sheets, matching G-10.
    result, run_record = run_imposition(
        order,
        design=design,
        sheet_size=sheet_size,
        settings=settings,
        deactivate_current_runs=lambda o: ImpositionRun.objects.filter(
            order=o, is_current=True
        ).update(is_current=False),
        create_run=ImpositionRun.objects.create,
    )
    assert result.per_sheet_capacity[design.pk] == 6
    assert result.sheet_count == 3
    assert run_record.sheet_count == 3
    run = ImpositionRun.objects.get(pk=run_record.pk)
    assert run.is_current is True

    # 4. Price it: snapshot fields written, total is integer piasters.
    quote = price_order_now(
        order,
        rule=price_rule,
        paper_price_piasters=paper_type.price_per_sheet_piasters,
        get_current_run=_current_run,
        priced_at=timezone.now(),
    )
    order.refresh_from_db()
    assert quote.paper_cost_piasters == 4500
    assert quote.total_piasters == 6500
    assert quote.deposit_piasters == 3500
    assert order.sheet_count == 3
    assert order.paper_price_snapshot == 1500
    assert order.margin_snapshot == 40
    assert order.price_rule_id == price_rule.pk
    assert order.total_piasters == 6500
    assert order.deposit_required_piasters == 3500
    assert order.priced_at is not None
    assert isinstance(order.total_piasters, int)

    # 5. Create a preview and record an approval on that version.
    preview_record = create_preview(
        order,
        PreviewVersion.objects.create,
        design=design,
        next_version_no=lambda o: (
            (
                PreviewVersion.objects.filter(order=o)
                .order_by("-version_no")
                .values_list("version_no", flat=True)
                .first()
                or 0
            )
            + 1
        ),
        note="first preview",
    )
    preview = PreviewVersion.objects.get(pk=preview_record.pk)
    order.refresh_from_db()
    assert order.status == "preview"
    approved_at = timezone.now()
    approval = record_approval(
        order,
        Approval.objects.create,
        preview_version=preview,
        approved_by="Test Customer",
        approved_at=approved_at,
        channel="in_person",
        latest_preview=_latest_preview,
    )
    order.refresh_from_db()
    assert order.status == "approved"
    assert approval.order_id == order.pk
    assert StatusEvent.objects.filter(order=order).count() == 2

    # 6. Start production before the print file exists must raise (I-4).
    events_before_blocked = StatusEvent.objects.filter(order=order).count()
    with pytest.raises(ProductionBlocked):
        start_production(
            order,
            get_current_run=_current_run,
            get_latest_approval=_latest_approval,
            print_file_exists=lambda path: Path(path).is_file(),
        )
    order.refresh_from_db()
    assert order.status == "approved"
    assert StatusEvent.objects.filter(order=order).count() == events_before_blocked

    # 7. Render the print file: 3 pages, page size exactly 480 x 330 mm.
    print_path = tmp_path / "print.pdf"
    rendered = render_print_file(result, print_path, 480, 330)
    assert rendered == print_path
    pdf = fitz.open(str(rendered))
    try:
        assert pdf.page_count == 3
        for page in pdf:
            assert abs(page.rect.width * 25.4 / 72 - 480) < 0.1
            assert abs(page.rect.height * 25.4 / 72 - 330) < 0.1
        first_page_text = pdf[0].get_text()
        assert "100" in first_page_text
        calibration_lines = []
        for drawing in pdf[0].get_drawings():
            for item in drawing["items"]:
                if item[0] == "l":
                    start, end = item[1], item[2]
                    calibration_lines.append(
                        ((end.x - start.x) ** 2 + (end.y - start.y) ** 2) ** 0.5
                    )
        assert any(abs(length * 25.4 / 72 - 100) < 0.1 for length in calibration_lines)
        assert "100" not in pdf[1].get_text()
    finally:
        pdf.close()
    current_run = ImpositionRun.objects.get(pk=run.pk)
    current_run.print_file_path = str(rendered)
    current_run.save(update_fields=["print_file_path", "updated_at"])

    # 8. start_production now succeeds and writes exactly one StatusEvent.
    events_before_start = StatusEvent.objects.filter(order=order).count()
    production_event = start_production(
        order,
        get_current_run=_current_run,
        get_latest_approval=_latest_approval,
        print_file_exists=lambda path: Path(path).is_file(),
    )
    order.refresh_from_db()
    assert order.status == "in_production"
    assert production_event.from_status == "approved"
    assert production_event.to_status == "in_production"
    assert production_event.by == "system"
    assert StatusEvent.objects.filter(order=order).count() == events_before_start + 1

    # 9. Re-render from the same run: byte-identical files.
    second_print_path = tmp_path / "print-again.pdf"
    render_print_file(result, second_print_path, 480, 330)
    assert print_path.read_bytes() == second_print_path.read_bytes()

    # 10. An illegal transition (ready to draft) is refused.
    mark_ready(order)
    order.refresh_from_db()
    assert order.status == "ready"
    events_before_illegal = StatusEvent.objects.filter(order=order).count()
    with pytest.raises(IllegalTransition):
        order.set_status("draft", actor="operator")
    order.refresh_from_db()
    assert order.status == "ready"
    assert StatusEvent.objects.filter(order=order).count() == events_before_illegal


def test_render_print_file_uses_run_sheet_size_after_active_sheet_changes(tmp_path: Path) -> None:
    customer = Customer.objects.create(name="Test Customer", phone="01000000000")
    paper_type = PaperType.objects.create(name="Glossy", price_per_sheet_piasters=1500)
    price_rule = PriceRule.objects.create(
        margin_percent=40,
        rounding_step_piasters=500,
        minimum_price_piasters=0,
        deposit_percent=50,
    )
    CardSize.objects.create(card_type=CardType.WEDDING, width_mm=90, height_mm=200, is_active=True)
    sheet_size = SheetSize.objects.create(width_mm=480, height_mm=330, is_active=True)
    settings, _ = ShopSettings.objects.update_or_create(
        pk=1,
        defaults={
            "gap_mm": 3,
            "margins": {"top_mm": 6, "right_mm": 6, "bottom_mm": 6, "left_mm": 6},
            "default_price_rule": price_rule,
        },
    )
    design_file = tmp_path / "design.pdf"
    _create_design_pdf(design_file)
    order_record = create_order(
        Order.objects.create,
        customer=customer,
        card_type=str(CardType.WEDDING),
        quantity_cards=13,
        paper_type=paper_type,
    )
    order = Order.objects.get(pk=order_record.pk)
    design_record = attach_design(
        order,
        Design.objects.create,
        file=str(design_file),
        width_mm=90,
        height_mm=200,
    )
    design = Design.objects.get(pk=design_record.pk)
    _, run_record = run_imposition(
        order,
        design=design,
        sheet_size=sheet_size,
        settings=settings,
        deactivate_current_runs=lambda o: ImpositionRun.objects.filter(
            order=o, is_current=True
        ).update(is_current=False),
        create_run=ImpositionRun.objects.create,
    )
    run = ImpositionRun.objects.get(pk=run_record.pk)
    sheet_size.is_active = False
    sheet_size.save(update_fields=["is_active", "updated_at"])
    SheetSize.objects.create(width_mm=600, height_mm=400, is_active=True)

    from shop.composition import render_print_file_for_run

    rendered = Path(render_print_file_for_run(order, run))
    pdf = fitz.open(str(rendered))
    try:
        assert pdf.page_count == 3
        for page in pdf:
            assert abs(page.rect.width * 25.4 / 72 - 480) < 0.1
            assert abs(page.rect.height * 25.4 / 72 - 330) < 0.1
    finally:
        pdf.close()
