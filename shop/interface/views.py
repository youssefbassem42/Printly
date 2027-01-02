"""Arabic RTL operator screens for stage 5.

Views only parse HTTP input, call application use cases through composition,
and render templates. No business rule and no ORM query lives here.
"""

from __future__ import annotations

import contextlib
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import TypedDict, cast

import fitz
from django.conf import settings as django_settings
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.http import (
    Http404,
    HttpRequest,
    HttpResponse,
    HttpResponseBadRequest,
    HttpResponseForbidden,
    HttpResponseNotAllowed,
    JsonResponse,
)
from django.shortcuts import redirect, render
from django.urls import reverse

from shop import composition
from shop.adapters.render.cover import design_dimensions
from shop.adapters.render.print_pdf import render_print_file
from shop.application import use_cases
from shop.application.formatting import (
    card_type_label,
    format_arabic_date,
    format_iso_date_to_arabic,
    format_piasters,
    order_status_label,
    parse_nonnegative_pounds_to_piasters,
    parse_pounds_to_piasters,
)
from shop.application.print_quality import print_resolution_warning
from shop.application.settings import (
    PriceRuleDraft,
    SettingsValidationError,
    compute_price_example,
    format_card_size_cm,
    paper_stock_warning,
    preview_cards_per_sheet,
    setting_field_label,
    setting_section_label,
    validate_card_size_cm_fields,
    validate_card_sizes_fields,
    validate_paper_fields,
    validate_price_rule_fields,
    validate_shop_settings_fields,
)
from shop.application.use_cases import (
    DeliveryBalanceDue,
    IllegalTransition,
    ImpossibleLayout,
    InsufficientStock,
    OrderNotPriced,
    ProductionBlocked,
)
from shop.composition import Order, PreviewVersion, shop_files_dir
from shop.domain.imposition import Margins
from shop.interface.card_fields import (
    card_field_names_for_card_type,
    card_fields_for_card_type,
)

_View = Callable[..., HttpResponse]
_DRAFT_KEY = "shop_order_draft"
_DOMAIN_ERRORS = (
    ValueError,
    FileNotFoundError,
    IllegalTransition,
    OrderNotPriced,
    ProductionBlocked,
    DeliveryBalanceDue,
)


class _Draft(TypedDict, total=False):
    card_type: str
    customer_id: int
    customer_name: str
    customer_phone: str
    card_data: dict[str, str]
    confirmed: bool
    order_id: int
    design_file: str
    design_width_mm: int
    design_height_mm: int


def _login_required(view: _View) -> _View:
    return cast(_View, login_required(view))


def _session_draft(request: HttpRequest) -> _Draft:
    raw: object = request.session.get(_DRAFT_KEY)
    if isinstance(raw, dict):
        return cast(_Draft, raw)
    return {}


def _save_draft(request: HttpRequest, draft: _Draft) -> None:
    request.session[_DRAFT_KEY] = draft


def _draft_card_data(draft: _Draft) -> dict[str, str]:
    raw: object = draft.get("card_data")
    if not isinstance(raw, dict):
        return {}
    raw_dict = cast(dict[object, object], raw)
    return {str(key): str(value) for key, value in raw_dict.items()}


def _draft_order_id(draft: _Draft) -> int | None:
    value: object = draft.get("order_id")
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    return None


def _draft_customer_id(draft: _Draft) -> int | None:
    value: object = draft.get("customer_id")
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    return None


def _draft_design_file(draft: _Draft) -> str | None:
    value: object = draft.get("design_file")
    return str(value) if isinstance(value, str) else None


def _draft_design_dimensions(draft: _Draft) -> tuple[int, int] | None:
    width = draft.get("design_width_mm")
    height = draft.get("design_height_mm")
    if (
        isinstance(width, int)
        and not isinstance(width, bool)
        and isinstance(height, int)
        and not isinstance(height, bool)
        and width > 0
        and height > 0
    ):
        return width, height
    return None


def _invalid_request() -> HttpResponse:
    return HttpResponseBadRequest("طلب غير صالح (FORM).")


def _invalid_operation() -> HttpResponse:
    return HttpResponseBadRequest("تعذر تنفيذ العملية (ORDR).")


def _layout_impossible() -> HttpResponse:
    return HttpResponseBadRequest("تعذر ترتيب الكروت على الورقة (LAYT).")


def _method_not_allowed(allowed: str) -> HttpResponse:
    return HttpResponseNotAllowed([allowed])


def _post_fields(request: HttpRequest, allowed: frozenset[str]) -> dict[str, str] | None:
    submitted: dict[str, str] = {str(key): str(request.POST.get(key, "")) for key in request.POST}
    submitted.pop("csrfmiddlewaretoken", None)
    if not set(submitted).issubset(allowed):
        return None
    return submitted


def _order_or_404(order_id: int) -> Order:
    order = composition.get_order(order_id)
    if order is None:
        raise Http404("order not found")
    return order


def _order_customer_name(order: Order) -> str:
    customer = composition.get_customer(order.customer_id)
    return str(customer.name) if customer is not None else ""


def _paper_choice_rows() -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for paper in composition.active_paper_types():
        stock = paper.stock_sheets
        warning = paper_stock_warning(
            name=str(paper.name),
            stock_sheets=None if stock is None else int(stock),
            low_stock_threshold_sheets=int(paper.low_stock_threshold_sheets),
        )
        rows.append(
            {
                "id": int(paper.pk),
                "name": str(paper.name),
                "price_display": format_piasters(int(paper.price_per_sheet_piasters)),
                "stock_warning": warning,
            }
        )
    return rows


def _screen_context(
    *,
    step: int | None = None,
    order_id: int | None = None,
    customer_name: str = "",
    back_url: str | None = None,
) -> dict[str, object]:
    settings_row = composition.get_shop_settings()
    return {
        "step": step,
        "order_id": order_id,
        "order_number": str(order_id) if order_id is not None else "—",
        "customer_name": customer_name or "—",
        "back_url": back_url,
        "shop_name": str(settings_row.shop_name) if settings_row is not None else "المطبعة",
    }


@_login_required
def new_order(request: HttpRequest) -> HttpResponse:
    if request.method == "POST":
        fields = _post_fields(request, frozenset({"card_type"}))
        if fields is None:
            return _invalid_request()
        card_type = fields.get("card_type", "").strip()
        try:
            use_cases.validate_card_type(card_type, composition.card_type_values())
        except ValueError:
            return _invalid_operation()
        _save_draft(request, {"card_type": card_type})
        return redirect("shop:customer")

    context = _screen_context(step=1)
    context["card_types"] = [
        {"value": value, "label": card_type_label(value)}
        for value in composition.card_type_values()
    ]
    return render(request, "shop/new_order.html", context)


@_login_required
def customer(request: HttpRequest) -> HttpResponse:
    draft = _session_draft(request)
    if not draft.get("card_type"):
        return redirect("shop:new_order")

    if request.method == "POST":
        fields = _post_fields(request, frozenset({"name", "phone", "religion"}))
        if fields is None:
            return _invalid_request()
        try:
            customer_record = use_cases.create_customer(
                composition.customer_factory,
                name=fields.get("name", ""),
                phone=fields.get("phone", ""),
            )
        except _DOMAIN_ERRORS:
            return _invalid_operation()
        draft["customer_id"] = int(customer_record.pk)
        draft["customer_name"] = str(customer_record.name)
        draft["customer_phone"] = str(customer_record.phone)
        draft["religion"] = str(fields.get("religion", "")).strip()
        _save_draft(request, draft)
        templates = composition.active_templates_for_card_type(str(draft.get("card_type", "")))
        if len(templates) == 0:
            return redirect("shop:card_data")
        if len(templates) == 1:
            draft["template_id"] = int(templates[0].pk)
            _save_draft(request, draft)
            return redirect("shop:card_data")
        return redirect("shop:select_template")

    context = _screen_context(
        step=2,
        customer_name=str(draft.get("customer_name", "")),
        back_url=reverse("shop:new_order"),
    )
    context["name_value"] = str(draft.get("customer_name", ""))
    context["phone_value"] = str(draft.get("customer_phone", ""))
    context["religion_value"] = str(draft.get("religion", ""))
    return render(request, "shop/customer.html", context)


@_login_required
def select_template(request: HttpRequest) -> HttpResponse:
    """Pick the design template the customer chose, for the selected card type."""
    draft = _session_draft(request)
    if not draft.get("card_type") or _draft_customer_id(draft) is None:
        return redirect("shop:new_order")

    card_type = str(draft.get("card_type", ""))
    templates = composition.active_templates_for_card_type(card_type)

    if not templates:
        # No templates for this card type: skip straight to card data
        # (uses the fixed fallback fields).
        return redirect("shop:card_data")

    if len(templates) == 1:
        # Only one template: select it automatically and go to card data.
        draft["template_id"] = int(templates[0].pk)
        _save_draft(request, draft)
        return redirect("shop:card_data")

    if request.method == "POST":
        fields = _post_fields(request, frozenset({"template_id"}))
        if fields is None:
            return _invalid_request()
        template_id = fields.get("template_id", "").strip()
        try:
            template_id = int(template_id)
        except (ValueError, TypeError):
            return _invalid_operation()
        template = None
        for t in templates:
            if t.pk == template_id:
                template = t
                break
        if template is None:
            return _invalid_operation()
        draft["template_id"] = int(template.pk)
        _save_draft(request, draft)
        return redirect("shop:card_data")

    context = _screen_context(
        step=3,
        customer_name=str(draft.get("customer_name", "")),
        back_url=reverse("shop:customer"),
    )
    context["templates"] = [
        {"id": int(t.pk), "name": str(t.name)} for t in templates
    ]
    context["card_type"] = card_type
    context["card_type_label"] = card_type_label(card_type)
    return render(request, "shop/select_template.html", context)


@_login_required
def card_data(request: HttpRequest) -> HttpResponse:
    draft = _session_draft(request)
    if not draft.get("card_type") or _draft_customer_id(draft) is None:
        return redirect("shop:new_order")

    card_type = str(draft.get("card_type", ""))
    religion = str(draft.get("religion", ""))

    if not django_settings.DESIGN_UPLOAD_ENABLED:
        templates = composition.active_templates_for_card_type(card_type)
        template_id = draft.get("template_id")
        if templates and not template_id:
            return redirect("shop:select_template")
        try:
            template_id = int(template_id) if template_id else None
        except (ValueError, TypeError):
            template_id = None
        template = None
        if template_id is not None:
            for t in templates:
                if t.pk == template_id:
                    template = t
                    break
        if templates and template is None:
            return redirect("shop:select_template")
        if template is not None:
            fields = composition.template_fields_for_template(template)
        else:
            # Design-upload demo: fixed fields, no template.
            template = None
            fields = [
                {
                    "name": field.name,
                    "label": field.label,
                    "field_type": "text",
                    "required": True,
                    "position_x_mm": None,
                    "position_y_mm": None,
                    "font_size_pt": 18,
                    "alignment": "right",
                    "phrase_text": "",
                    "religion_value": "",
                }
                for field in card_fields_for_card_type(card_type)
            ]

    # Filter out fields gated behind a different religion.
    visible_fields = [
        f for f in fields
        if not f["religion_value"] or f["religion_value"] == religion
    ]
    field_names = frozenset(f["name"] for f in visible_fields)

    if request.method == "POST":
        fields = _post_fields(request, field_names)
        if fields is None:
            return _invalid_request()
        try:
            cleaned = use_cases.validate_card_data(fields, tuple(field_names))
        except _DOMAIN_ERRORS:
            return _invalid_operation()
        draft["card_data"] = cleaned
        draft["religion"] = religion
        _save_draft(request, draft)
        return redirect("shop:confirm")

    saved = _draft_card_data(draft)
    context = _screen_context(
        step=4,
        customer_name=str(draft.get("customer_name", "")),
        back_url=reverse("shop:select_template"),
    )
    context["fields"] = [
        {
            "name": f["name"],
            "label": f["label"],
            "field_type": f["field_type"],
            "required": f["required"],
            "value": saved.get(f["name"], ""),
        }
        for f in visible_fields
    ]
    context["design_upload"] = django_settings.DESIGN_UPLOAD_ENABLED
    return render(request, "shop/card_data.html", context)


_DESIGN_SUFFIXES = {".pdf", ".png", ".jpg", ".jpeg"}


@_login_required
def upload_design(request: HttpRequest) -> HttpResponse:
    if not django_settings.DESIGN_UPLOAD_ENABLED:
        return redirect("shop:card_data")
    draft = _session_draft(request)
    if not draft.get("card_type") or _draft_customer_id(draft) is None:
        return redirect("shop:new_order")

    if _draft_design_file(draft) and _draft_design_dimensions(draft) is not None:
        return redirect("shop:confirm")

    def _render_upload(
        *,
        error: str | None = None,
        width_value: str = "100",
        height_value: str = "70",
    ) -> HttpResponse:
        context = _screen_context(
            step=3,
            customer_name=str(draft.get("customer_name", "")),
            back_url=reverse("shop:customer"),
        )
        if error is not None:
            context["error"] = error
        context["width_value"] = width_value
        context["height_value"] = height_value
        return render(request, "shop/upload_design.html", context)

    if request.method == "POST":
        uploaded = request.FILES.get("design_file")
        if not uploaded:
            return _render_upload(error="يرجى اختيار ملف للرفع.")
        suffix = Path(uploaded.name).suffix.lower()
        if suffix not in _DESIGN_SUFFIXES:
            return _render_upload(
                error="نوع ملف غير مدعوم. يرجى رفع ملف PDF أو PNG أو JPG.",
            )
        try:
            file_path = composition.save_uploaded_design(uploaded)
        except Exception:
            return _render_upload(error="لا يمكن حفظ الملف المرفوع.")

        width_mm: int | None = None
        height_mm: int | None = None
        try:
            if suffix == ".pdf":
                width_mm, height_mm = composition.read_pdf_size_mm(file_path)
            else:
                width_raw = str(request.POST.get("width_mm", "100")).strip()
                height_raw = str(request.POST.get("height_mm", "70")).strip()
                width_mm = int(width_raw) if width_raw else 100
                height_mm = int(height_raw) if height_raw else 70
                if width_mm <= 0 or height_mm <= 0:
                    raise ValueError("dimensions must be positive")
        except (ValueError, OSError):
            with contextlib.suppress(OSError):
                Path(file_path).unlink()
            return _render_upload(
                error="لا يمكن قراءة الملف المرفوع.",
                width_value=str(request.POST.get("width_mm", "100")),
                height_value=str(request.POST.get("height_mm", "70")),
            )
        except Exception:
            with contextlib.suppress(OSError):
                Path(file_path).unlink()
            return _render_upload(
                error="لا يمكن قراءة الملف المرفوع.",
                width_value=str(request.POST.get("width_mm", "100")),
                height_value=str(request.POST.get("height_mm", "70")),
            )

        if width_mm is None or height_mm is None:
            with contextlib.suppress(OSError):
                Path(file_path).unlink()
            return _render_upload(error="لا يمكن قراءة أبعاد التصميم من الملف.")

        fits = composition.design_fits_sheet(width_mm, height_mm)
        if not fits:
            with contextlib.suppress(OSError):
                Path(file_path).unlink()
            return _render_upload(
                error="التصميم لا يناسب الورقة الحالية مع الهوامش والفاصل المحددة.",
                width_value=str(width_mm),
                height_value=str(height_mm),
            )

        draft["design_file"] = file_path
        draft["design_width_mm"] = width_mm
        draft["design_height_mm"] = height_mm
        _save_draft(request, draft)
        return redirect("shop:confirm")

    return _render_upload()


@_login_required
def confirm(request: HttpRequest) -> HttpResponse:
    draft = _session_draft(request)
    if _draft_customer_id(draft) is None:
        return redirect("shop:new_order")

    if django_settings.DESIGN_UPLOAD_ENABLED:
        design_file = _draft_design_file(draft)
        dimensions = _draft_design_dimensions(draft)
        if not design_file or dimensions is None:
            return redirect("shop:design_upload")
        width_mm, height_mm = dimensions

        if request.method == "POST":
            fields = _post_fields(request, frozenset())
            if fields is None:
                return _invalid_request()
            draft["confirmed"] = True
            _save_draft(request, draft)
            return redirect("shop:quantity_paper")

        context = _screen_context(
            step=5,
            customer_name=str(draft.get("customer_name", "")),
            back_url=reverse("shop:design_upload"),
        )
        context["design_upload"] = True
        context["design_width_mm"] = width_mm
        context["design_height_mm"] = height_mm
        context["design_size_text"] = f"مقاس التصميم {width_mm}×{height_mm} مم"  # noqa: RUF001
        return render(request, "shop/confirm.html", context)

    card_data_values = _draft_card_data(draft)
    if not card_data_values:
        return redirect("shop:card_data")
    card_type = str(draft.get("card_type", ""))
    field_names = card_field_names_for_card_type(card_type)
    fields_for_display = card_fields_for_card_type(card_type)

    if request.method == "POST":
        fields = _post_fields(request, frozenset())
        if fields is None:
            return _invalid_request()
        try:
            cleaned = use_cases.validate_card_data(card_data_values, field_names)
        except _DOMAIN_ERRORS:
            return _invalid_operation()
        draft["card_data"] = cleaned
        draft["confirmed"] = True
        _save_draft(request, draft)
        return redirect("shop:quantity_paper")

    context = _screen_context(
        step=5,
        customer_name=str(draft.get("customer_name", "")),
        back_url=reverse("shop:card_data"),
    )
    context["card_items"] = [
        {
            "label": field.label,
            "value": format_iso_date_to_arabic(card_data_values.get(field.name, "")),
        }
        for field in fields_for_display
    ]
    return render(request, "shop/confirm.html", context)


@_login_required
def quantity_paper(request: HttpRequest) -> HttpResponse:
    draft = _session_draft(request)
    if not draft.get("card_type") or _draft_customer_id(draft) is None:
        return redirect("shop:new_order")
    if not draft.get("confirmed"):
        return redirect("shop:confirm")

    if request.method == "POST":
        fields = _post_fields(
            request,
            frozenset({"quantity_cards", "paper_type_id", "no_deposit"}),
        )
        if fields is None:
            return _invalid_request()
        existing_order_id = _draft_order_id(draft)
        if existing_order_id is not None:
            return redirect("shop:price", order_id=existing_order_id)
        settings_row = composition.get_shop_settings()
        if settings_row is None:
            return _invalid_operation()
        try:
            quantity_cards = int(fields.get("quantity_cards", ""))
            paper_type_id = int(fields.get("paper_type_id", ""))
        except ValueError:
            return _invalid_operation()
        if quantity_cards <= 0 or quantity_cards > int(settings_row.max_quantity_cards):
            return _invalid_operation()
        no_deposit = fields.get("no_deposit", "").strip().lower() in {"1", "true", "on", "yes"}
        deposit_percent_override = 0 if no_deposit else None
        customer_record = composition.get_customer(_draft_customer_id(draft) or 0)
        paper_record = composition.get_active_paper_type(paper_type_id)
        sheet_size = composition.active_sheet_size()
        if customer_record is None or paper_record is None:
            return _invalid_operation()
        if sheet_size is None:
            return _invalid_operation()
        price_rule = composition.price_rule_for_settings(settings_row)
        if price_rule is None:
            return _invalid_operation()
        card_type = str(draft.get("card_type", ""))
        try:
            use_cases.validate_card_type(card_type, composition.card_type_values())
            order_record = use_cases.create_order(
                composition.order_factory,
                customer=customer_record,
                card_type=card_type,
                religion=str(draft.get("religion", "")),
                quantity_cards=quantity_cards,
                paper_type=paper_record,
                deposit_percent_override=deposit_percent_override,
            )
        except _DOMAIN_ERRORS:
            return _invalid_operation()
        order = composition.get_order(int(order_record.pk))
        if order is None:
            return _invalid_operation()
        try:
            if django_settings.DESIGN_UPLOAD_ENABLED:
                design_file = _draft_design_file(draft)
                dimensions = _draft_design_dimensions(draft)
                if not design_file or dimensions is None:
                    return _invalid_operation()
                width_mm, height_mm = dimensions
                design_record = use_cases.attach_design(
                    order,
                    composition.design_factory,
                    file=design_file,
                    width_mm=width_mm,
                    height_mm=height_mm,
                )
            else:
                card_data_values = _draft_card_data(draft)
                design_file, width_mm, height_mm = composition.generate_design_file(
                    order, card_type, card_data_values
                )
                design_record = use_cases.attach_design(
                    order,
                    composition.design_factory,
                    file=design_file,
                    width_mm=width_mm,
                    height_mm=height_mm,
                )
            design = composition.get_design(int(design_record.pk))
            if design is None:
                return _invalid_operation()
            use_cases.run_imposition(
                order,
                design=design,
                sheet_size=sheet_size,
                settings=settings_row,
                deactivate_current_runs=composition.deactivate_current_runs,
                create_run=composition.run_factory,
                atomic=composition.atomic_block,
            )
            use_cases.price_order_now(
                order,
                rule=price_rule,
                paper_price_piasters=int(paper_record.price_per_sheet_piasters),
                get_current_run=composition.get_current_run,
                priced_at=composition.now(),
            )
        except ImpossibleLayout as exc:
            use_cases.record_layout_exception(
                order,
                composition.exception_factory,
                exception=exc,
            )
            return _layout_impossible()
        except _DOMAIN_ERRORS:
            return _invalid_operation()
        draft["order_id"] = int(order.pk)
        _save_draft(request, draft)
        return redirect("shop:price", order_id=order.pk)

    settings_row = composition.ensure_shop_settings()
    context = _screen_context(
        step=6,
        order_id=_draft_order_id(draft),
        customer_name=str(draft.get("customer_name", "")),
        back_url=reverse("shop:confirm"),
    )
    context["max_quantity_cards"] = int(settings_row.max_quantity_cards)
    existing_order_id = _draft_order_id(draft)
    if existing_order_id is not None:
        existing_order = composition.get_order(existing_order_id)
        if existing_order is not None:
            paper_record = composition.get_paper_type(existing_order.paper_type_id)
            context["locked_order"] = True
            context["quantity_cards"] = int(existing_order.quantity_cards)
            context["paper_name"] = str(paper_record.name) if paper_record is not None else ""
            context["price_url"] = reverse("shop:price", args=[existing_order.pk])
            return render(request, "shop/quantity_paper.html", context)
    context["locked_order"] = False
    context["quantity_value"] = 1
    papers = _paper_choice_rows()
    if not papers:
        context["error"] = "لا توجد أنواع ورق مفعلة. يرجى إضافة نوع ورق واحد على الأقل."
    context["papers"] = papers
    return render(request, "shop/quantity_paper.html", context)


@_login_required
def price(request: HttpRequest, order_id: int) -> HttpResponse:
    order = _order_or_404(order_id)
    payments = composition.payments_for_order(order)
    try:
        summary = use_cases.payment_summary(order, payments)
    except _DOMAIN_ERRORS:
        return _invalid_operation()
    total_piasters = order.total_piasters
    if total_piasters is None:
        return _invalid_operation()
    deposit_piasters = int(order.deposit_required_piasters or 0)
    context = _screen_context(
        step=7,
        order_id=int(order.pk),
        customer_name=_order_customer_name(order),
        back_url=reverse("shop:quantity_paper"),
    )
    context.update(
        {
            "total_display": format_piasters(int(total_piasters)),
            "show_deposit": deposit_piasters > 0,
            "deposit_display": format_piasters(deposit_piasters),
            "paid_display": format_piasters(summary.payments_total_piasters),
            "balance_display": format_piasters(summary.balance_piasters),
        }
    )
    return render(request, "shop/price.html", context)


@_login_required
def record_payment(request: HttpRequest, order_id: int) -> HttpResponse:
    if request.method != "POST":
        return _method_not_allowed("POST")
    order = _order_or_404(order_id)
    fields = _post_fields(request, frozenset({"amount_pounds"}))
    if fields is None:
        return _invalid_request()
    try:
        amount_piasters = parse_pounds_to_piasters(fields.get("amount_pounds", ""))
        with composition.atomic_block():
            use_cases.record_payment(
                composition.payment_factory,
                order=order,
                kind="payment",
                amount_piasters=amount_piasters,
                paid_at=composition.now(),
                recorded_by=str(request.user.get_username()),
            )
    except _DOMAIN_ERRORS:
        return _invalid_operation()
    return redirect("shop:price", order_id=order.pk)


@_login_required
def start_preview(request: HttpRequest, order_id: int) -> HttpResponse:
    if request.method != "POST":
        return _method_not_allowed("POST")
    order = _order_or_404(order_id)
    fields = _post_fields(request, frozenset())
    if fields is None:
        return _invalid_request()
    design = composition.latest_design(order)
    if design is None:
        return _invalid_operation()
    try:
        use_cases.create_preview(
            order,
            composition.preview_factory,
            design=design,
            next_version_no=composition.next_version_no,
            note="",
        )
    except _DOMAIN_ERRORS:
        return _invalid_operation()
    return redirect("shop:preview", order_id=order.pk)


def _preview_screen_context(
    request: HttpRequest,
    order: Order,
    preview_version: PreviewVersion,
    *,
    print_warning: str = "",
    error: str = "",
) -> dict[str, object] | None:
    del request
    design = composition.get_design(preview_version.design_id)
    if design is None:
        return None
    try:
        preview_uri = composition.design_preview_data_uri(str(design.file))
    except _DOMAIN_ERRORS:
        return None
    context = _screen_context(
        step=8,
        order_id=int(order.pk),
        customer_name=_order_customer_name(order),
        back_url=reverse("shop:price", args=[order.pk]),
    )
    context.update(
        {
            "preview_version_no": int(preview_version.version_no),
            "design_preview_uri": preview_uri,
            "print_warning": print_warning,
            "error": error,
        }
    )
    return context


@_login_required
def preview(request: HttpRequest, order_id: int) -> HttpResponse:
    order = _order_or_404(order_id)
    preview_version = composition.get_latest_preview(order)
    if preview_version is None:
        return redirect("shop:price", order_id=order.pk)
    design = composition.get_design(preview_version.design_id)
    if design is None:
        return _invalid_operation()
    try:
        warning = print_resolution_warning(composition.design_effective_dpi(design))
    except _DOMAIN_ERRORS:
        return _invalid_operation()
    context = _preview_screen_context(request, order, preview_version, print_warning=warning)
    if context is None:
        return _invalid_operation()
    return render(request, "shop/preview.html", context)


_APPROVAL_FIELDS = frozenset({"confirm_low_resolution", "confirm_print", "confirm"})
_CONFIRM_VALUES = {"1", "true", "on", "yes"}


@_login_required
def approve_preview(request: HttpRequest, order_id: int) -> HttpResponse:
    if request.method != "POST":
        return _method_not_allowed("POST")
    order = _order_or_404(order_id)
    fields = _post_fields(request, _APPROVAL_FIELDS)
    if fields is None:
        return _invalid_request()
    preview_version = composition.get_latest_preview(order)
    if preview_version is None:
        return _invalid_operation()
    design = composition.get_design(preview_version.design_id)
    if design is None:
        return _invalid_operation()
    try:
        dpi = composition.design_effective_dpi(design)
    except _DOMAIN_ERRORS:
        return _invalid_operation()
    warning = print_resolution_warning(dpi)
    confirmed = any(
        fields.get(field_name, "").strip().lower() in _CONFIRM_VALUES
        for field_name in _APPROVAL_FIELDS
    )
    if warning and not confirmed:
        context = _preview_screen_context(request, order, preview_version, print_warning=warning)
        if context is None:
            return _invalid_operation()
        return render(request, "shop/preview.html", context)
    customer_record = composition.get_customer(order.customer_id)
    approved_by = str(customer_record.name) if customer_record is not None else ""
    try:
        with composition.atomic_block():
            use_cases.record_approval(
                order,
                composition.approval_factory,
                preview_version=preview_version,
                approved_by=approved_by,
                approved_at=composition.now(),
                channel="in_person",
                latest_preview=composition.get_latest_preview,
            )
            use_cases.generate_print_file(
                order,
                get_current_run=composition.get_current_run,
                get_latest_approval=composition.get_latest_approval,
                get_latest_preview=composition.get_latest_preview,
                render_print_file=composition.render_print_file_for_run,
                save_print_file_path=composition.save_run_print_file_path,
            )
            use_cases.start_production(
                order,
                get_current_run=composition.get_current_run,
                get_latest_approval=composition.get_latest_approval,
                print_file_exists=composition.print_file_exists,
                get_latest_preview=composition.get_latest_preview,
            )
    except InsufficientStock as exc:
        context = _preview_screen_context(
            request,
            order,
            preview_version,
            print_warning=warning,
            error=str(exc),
        )
        if context is None:
            return _invalid_operation()
        return render(request, "shop/preview.html", context)
    except _DOMAIN_ERRORS:
        return _invalid_operation()
    return redirect("shop:print_screen", order_id=order.pk)


@_login_required
def revise_preview(request: HttpRequest, order_id: int) -> HttpResponse:
    if request.method != "POST":
        return _method_not_allowed("POST")
    order = _order_or_404(order_id)
    fields = _post_fields(request, frozenset({"note"}))
    if fields is None:
        return _invalid_request()
    preview_version = composition.get_latest_preview(order)
    if preview_version is None:
        return _invalid_operation()
    design = composition.get_design(preview_version.design_id)
    if design is None:
        return _invalid_operation()
    try:
        use_cases.revise_preview(
            order,
            composition.preview_factory,
            design=design,
            note=fields.get("note", ""),
            next_version_no=composition.next_version_no,
        )
    except _DOMAIN_ERRORS:
        return _invalid_operation()
    return redirect("shop:preview", order_id=order.pk)


_PRINT_UNAVAILABLE_MESSAGE = "الطباعة المباشرة غير متاحة على هذا الجهاز. استخدم تنزيل ملف الطباعة."
_PRINT_FAILED_MESSAGE = "تعذر إرسال الملف إلى الطابعة الافتراضية. استخدم تنزيل ملف الطباعة."
_PRINT_SENT_MESSAGE = "تم إرسال الملف إلى الطابعة الافتراضية."


def _render_print_screen(
    request: HttpRequest,
    order: Order,
    *,
    print_error: str = "",
) -> HttpResponse:
    current_run = composition.get_current_run(order)
    if current_run is None:
        return _invalid_operation()
    preview_version = composition.get_latest_preview(order)
    if preview_version is None:
        return _invalid_operation()
    try:
        capacity = use_cases.per_sheet_capacity_for(current_run, preview_version.design_id)
    except _DOMAIN_ERRORS:
        return _invalid_operation()
    paper_record = composition.get_paper_type(order.paper_type_id)
    design = composition.get_design(preview_version.design_id)
    print_warning = ""
    if design is not None:
        try:
            print_warning = print_resolution_warning(composition.design_effective_dpi(design))
        except _DOMAIN_ERRORS:
            print_warning = ""
    context = _screen_context(
        step=9,
        order_id=int(order.pk),
        customer_name=_order_customer_name(order),
        back_url=reverse("shop:preview", args=[order.pk]),
    )
    copy_count = int(getattr(current_run, "copy_count", 1) or 1)
    full_sheets = copy_count // capacity if capacity else 0
    remainder = copy_count % capacity if capacity else 0
    if remainder > 0:
        print_instruction = (
            f"اطبع الصفحة الأولى {full_sheets} مرات، والصفحة الثانية مرة واحدة"
        )
    else:
        print_instruction = f"اطبع الصفحة الأولى {full_sheets} مرات"
    context.update(
        {
            "paper_name": str(paper_record.name) if paper_record is not None else "",
            "sheet_count": int(current_run.sheet_count),
            "per_sheet_capacity": capacity,
            "print_file_available": composition.print_file_exists(current_run.print_file_path),
            "print_warning": print_warning,
            "printing_available": composition.printing_available(),
            "print_unavailable_message": _PRINT_UNAVAILABLE_MESSAGE,
            "print_error": print_error,
            "print_success": request.GET.get("sent") == "1",
            "print_sent_message": _PRINT_SENT_MESSAGE,
            "print_instruction": print_instruction,
        }
    )
    return render(request, "shop/print.html", context)


@_login_required
def print_screen(request: HttpRequest, order_id: int) -> HttpResponse:
    order = _order_or_404(order_id)
    return _render_print_screen(request, order)


@_login_required
def send_to_printer(request: HttpRequest, order_id: int) -> HttpResponse:
    if request.method != "POST":
        return _method_not_allowed("POST")
    order = _order_or_404(order_id)
    fields = _post_fields(request, frozenset())
    if fields is None:
        return _invalid_request()
    try:
        file_path = use_cases.current_print_file_path(
            order,
            get_current_run=composition.get_current_run,
        )
    except _DOMAIN_ERRORS:
        return _invalid_operation()
    if not composition.print_file_exists(file_path):
        return _invalid_operation()
    if not composition.printing_available():
        return _render_print_screen(request, order, print_error=_PRINT_UNAVAILABLE_MESSAGE)
    if not composition.send_file_to_default_printer(file_path):
        return _render_print_screen(request, order, print_error=_PRINT_FAILED_MESSAGE)
    return redirect(f"{reverse('shop:print_screen', args=[order.pk])}?sent=1")


@_login_required
def download_print_file(request: HttpRequest, order_id: int) -> HttpResponse:
    order = _order_or_404(order_id)
    try:
        file_path = use_cases.current_print_file_path(
            order,
            get_current_run=composition.get_current_run,
        )
    except _DOMAIN_ERRORS:
        return _invalid_operation()
    if not composition.print_file_exists(file_path):
        raise Http404("print file not found")
    content = composition.read_file_bytes(Path(file_path))
    response = HttpResponse(content, content_type="application/pdf")
    response["Content-Disposition"] = f'attachment; filename="print-order-{order.pk}.pdf"'
    return response


@_login_required
def mark_ready(request: HttpRequest, order_id: int) -> HttpResponse:
    if request.method != "POST":
        return _method_not_allowed("POST")
    order = _order_or_404(order_id)
    fields = _post_fields(request, frozenset())
    if fields is None:
        return _invalid_request()
    try:
        use_cases.mark_ready(order, actor=str(request.user.get_username()))
    except _DOMAIN_ERRORS:
        return _invalid_operation()
    return redirect("shop:ready", order_id=order.pk)


@_login_required
def ready(request: HttpRequest, order_id: int) -> HttpResponse:
    order = _order_or_404(order_id)
    payments = composition.payments_for_order(order)
    try:
        summary = use_cases.payment_summary(order, payments)
    except _DOMAIN_ERRORS:
        return _invalid_operation()
    total_piasters = order.total_piasters
    if total_piasters is None:
        return _invalid_operation()
    context = _screen_context(
        step=10,
        order_id=int(order.pk),
        customer_name=_order_customer_name(order),
        back_url=reverse("shop:print_screen", args=[order.pk]),
    )
    context.update(
        {
            "total_display": format_piasters(total_piasters),
            "paid_display": format_piasters(summary.payments_total_piasters),
            "balance_display": format_piasters(summary.balance_piasters),
            "delivered": str(order.status) == "delivered",
        }
    )
    return render(request, "shop/delivered.html", context)


@_login_required
def mark_delivered(request: HttpRequest, order_id: int) -> HttpResponse:
    if request.method != "POST":
        return _method_not_allowed("POST")
    order = _order_or_404(order_id)
    fields = _post_fields(request, frozenset())
    if fields is None:
        return _invalid_request()
    payments = composition.payments_for_order(order)
    try:
        summary = use_cases.payment_summary(order, payments)
        use_cases.mark_delivered(
            order,
            payments_total_piasters=summary.payments_total_piasters,
            actor=str(request.user.get_username()),
        )
    except _DOMAIN_ERRORS:
        return _invalid_operation()
    return redirect("shop:ready", order_id=order.pk)


@_login_required
def invoice_pdf(request: HttpRequest, order_id: int) -> HttpResponse:
    order = _order_or_404(order_id)
    payments = composition.payments_for_order(order)
    try:
        use_cases.payment_summary(order, payments)
        invoice_path = composition.build_invoice(
            order,
            payments,
            invoice_date=composition.today(),
        )
    except _DOMAIN_ERRORS:
        return _invalid_operation()
    content = composition.read_file_bytes(invoice_path)
    response = HttpResponse(content, content_type="application/pdf")
    response["Content-Disposition"] = f'attachment; filename="invoice-order-{order.pk}.pdf"'
    return response


_ARABIC_MONTHS = (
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


def _format_arabic_datetime(value) -> str:
    """Format a datetime as 30 ديسمبر 2026، 12:28 م."""
    from django.utils import timezone

    if value is None:
        return ""
    local = timezone.localtime(value)
    hour = local.hour % 12
    if hour == 0:
        hour = 12
    period = "ص" if local.hour < 12 else "م"
    date_text = format_arabic_date(local.year, local.month, local.day)
    return f"{date_text}، {hour}:{local.minute:02d} {period}"


# --- Owner settings -----------------------------------------------------------

_SETTINGS_SECTIONS = frozenset({"papers", "card_sizes", "price_rule", "shop", "templates"})
_PAPER_FIELDS = frozenset(
    {
        "section",
        "action",
        "paper_id",
        "name",
        "price_pounds",
        "stock_sheets",
        "low_stock_threshold_sheets",
        "is_active",
    }
)
_PRICE_RULE_FIELDS = frozenset(
    {
        "section",
        "margin_percent",
        "rounding_step_pounds",
        "minimum_price_pounds",
        "deposit_percent",
    }
)
_SHOP_FIELDS = frozenset(
    {
        "section",
        "shop_name",
        "shop_phone",
        "shop_address",
        "sheet_width_mm",
        "sheet_height_mm",
        "margin_top_mm",
        "margin_right_mm",
        "margin_bottom_mm",
        "margin_left_mm",
        "gap_mm",
        "service_margin_mm",
        "service_gap_mm",
        "max_copies",
        "max_images",
        "max_sheets",
        "max_quantity_cards",
    }
)
_TEMPLATE_FIELDS = frozenset({"section", "template_id", "is_active"})


def _owner_forbidden(request: HttpRequest) -> HttpResponse | None:
    if not bool(request.user.is_staff):
        return HttpResponseForbidden("هذه الصفحة مخصصة لصاحب المطبعة فقط.")
    return None


def _settings_allowed_fields(section: str) -> frozenset[str]:
    if section == "papers":
        return _PAPER_FIELDS
    if section == "card_sizes":
        fields = {"section"}
        for card_type in composition.card_type_values():
            fields.add(f"width_cm_{card_type}")
            fields.add(f"height_cm_{card_type}")
        return frozenset(fields)
    if section == "price_rule":
        return _PRICE_RULE_FIELDS
    if section == "shop":
        return _SHOP_FIELDS
    return _TEMPLATE_FIELDS


def _settings_context(*, errors: list[str] | None = None) -> dict[str, object]:
    settings_row = composition.ensure_shop_settings()
    sheet_width_mm, sheet_height_mm, margins, gap_mm = composition.current_layout_basis()
    size_map = composition.active_card_size_map()
    card_types: list[dict[str, object]] = []
    for card_type in composition.card_type_values():
        row = size_map.get(card_type)
        width_cm = format_card_size_cm(int(row.width_mm)) if row is not None else ""
        height_cm = format_card_size_cm(int(row.height_mm)) if row is not None else ""
        cards_per_sheet = ""
        if row is not None:
            try:
                cards_per_sheet = str(
                    preview_cards_per_sheet(
                        width_mm=int(row.width_mm),
                        height_mm=int(row.height_mm),
                        sheet_width_mm=sheet_width_mm,
                        sheet_height_mm=sheet_height_mm,
                        margins=margins,
                        gap_mm=gap_mm,
                    )
                )
            except SettingsValidationError:
                cards_per_sheet = ""
        card_types.append(
            {
                "value": card_type,
                "label": card_type_label(card_type),
                "width_cm": width_cm,
                "height_cm": height_cm,
                "cards_per_sheet": cards_per_sheet,
            }
        )

    all_papers = composition.all_paper_types()
    papers: list[dict[str, object]] = []
    for paper in all_papers:
        stock = int(paper.stock_sheets) if paper.stock_sheets is not None else None
        warning = paper_stock_warning(
            name=str(paper.name),
            stock_sheets=stock,
            low_stock_threshold_sheets=int(paper.low_stock_threshold_sheets),
        )
        papers.append(
            {
                "id": int(paper.pk),
                "name": str(paper.name),
                "price_pounds": format_piasters(int(paper.price_per_sheet_piasters)),
                "stock_sheets": "" if stock is None else str(stock),
                "low_stock_threshold_sheets": str(int(paper.low_stock_threshold_sheets)),
                "is_active": bool(paper.is_active),
                "stock_warning": warning,
            }
        )

    rule = composition.price_rule_for_settings(settings_row)
    if rule is not None:
        rule_values: dict[str, str] = {
            "margin_percent": str(int(rule.margin_percent)),
            "rounding_step_pounds": format_piasters(int(rule.rounding_step_piasters)),
            "minimum_price_pounds": format_piasters(int(rule.minimum_price_piasters)),
            "deposit_percent": str(int(rule.deposit_percent)),
        }
        rule_draft = PriceRuleDraft(
            margin_percent=int(rule.margin_percent),
            rounding_step_piasters=int(rule.rounding_step_piasters),
            minimum_price_piasters=int(rule.minimum_price_piasters),
            deposit_percent=int(rule.deposit_percent),
        )
    else:
        rule_values = {
            "margin_percent": "",
            "rounding_step_pounds": "",
            "minimum_price_pounds": "",
            "deposit_percent": "",
        }
        rule_draft = None

    active_papers = composition.active_paper_types()
    example_paper = active_papers[0] if active_papers else (all_papers[0] if all_papers else None)
    example_paper_price = (
        int(example_paper.price_per_sheet_piasters) if example_paper is not None else 0
    )
    example_total = "—"
    example_deposit = "—"
    example_paper_cost = "—"
    if rule_draft is not None:
        try:
            quote = compute_price_example(
                rule=rule_draft,
                paper_price_piasters=example_paper_price,
                sheet_count=1,
            )
            example_total = format_piasters(quote.total_piasters)
            example_deposit = format_piasters(quote.deposit_piasters)
            example_paper_cost = format_piasters(quote.paper_cost_piasters)
        except SettingsValidationError:
            example_total = "—"
            example_deposit = "—"
            example_paper_cost = "—"

    shop_values: dict[str, str] = {
        "shop_name": str(settings_row.shop_name),
        "shop_phone": str(settings_row.shop_phone),
        "shop_address": str(settings_row.shop_address),
        "sheet_width_mm": str(sheet_width_mm),
        "sheet_height_mm": str(sheet_height_mm),
        "margin_top_mm": str(margins.top_mm),
        "margin_right_mm": str(margins.right_mm),
        "margin_bottom_mm": str(margins.bottom_mm),
        "margin_left_mm": str(margins.left_mm),
        "gap_mm": str(gap_mm),
        "service_margin_mm": str(int(settings_row.service_margin_mm)),
        "service_gap_mm": str(int(settings_row.service_gap_mm)),
        "max_copies": str(int(settings_row.max_copies)),
        "max_images": str(int(settings_row.max_images)),
        "max_sheets": str(int(settings_row.max_sheets)),
        "max_quantity_cards": str(int(settings_row.max_quantity_cards)),
    }

    templates = [
        {
            "id": int(template.pk),
            "name": str(template.name),
            "card_type_label": card_type_label(str(template.card_type)),
            "is_active": bool(template.is_active),
        }
        for template in composition.all_templates()
    ]

    changes = [
        {
            "changed_at_display": _format_arabic_datetime(change.changed_at),
            "changed_by": str(change.changed_by),
            "section_label": setting_section_label(str(change.section)),
            "field_label": setting_field_label(str(change.field_key)),
            "old_value": str(change.old_value),
            "new_value": str(change.new_value),
        }
        for change in composition.recent_setting_changes()
    ]

    return {
        "errors": errors or [],
        "papers": papers,
        "card_types": card_types,
        "price_rule": rule_values,
        "price_example": {
            "paper_price_pounds": format_piasters(example_paper_price),
            "sheet_count": "1",
            "paper_cost_display": example_paper_cost,
            "total_display": example_total,
            "deposit_display": example_deposit,
        },
        "shop": shop_values,
        "templates": templates,
        "changes": changes,
    }


def _parse_positive_id(raw: str) -> int:
    text = raw.strip()
    if not text.isdecimal():
        raise SettingsValidationError(["المعرف المطلوب غير صالح."])
    value = int(text)
    if value <= 0:
        raise SettingsValidationError(["المعرف المطلوب غير صالح."])
    return value


def _save_settings_section(
    section: str,
    fields: dict[str, str],
    *,
    changed_by: str,
) -> None:
    if section == "papers":
        action = fields.get("action", "").strip()
        if action == "create":
            paper_draft = validate_paper_fields(fields)
            composition.create_paper_type(paper_draft, changed_by=changed_by)
            return
        if action == "update":
            paper = composition.get_paper_type(_parse_positive_id(fields.get("paper_id", "")))
            if paper is None:
                raise SettingsValidationError(["نوع الورق غير موجود."])
            if "is_active" not in fields:
                fields["is_active"] = "true" if paper.is_active else "false"
            paper_draft = validate_paper_fields(fields)
            composition.update_paper_type(paper, paper_draft, changed_by=changed_by)
            return
        raise SettingsValidationError(["العملية المطلوبة غير صالحة."])
    if section == "card_sizes":
        sizes = validate_card_sizes_fields(fields, composition.card_type_values())
        composition.save_card_sizes(sizes, changed_by=changed_by)
        return
    if section == "price_rule":
        price_draft = validate_price_rule_fields(fields)
        composition.save_price_rule(price_draft, changed_by=changed_by)
        return
    if section == "shop":
        shop_draft = validate_shop_settings_fields(fields)
        composition.save_shop_settings(shop_draft, changed_by=changed_by)
        return
    if section == "templates":
        template = composition.get_template(_parse_positive_id(fields.get("template_id", "")))
        if template is None:
            raise SettingsValidationError(["القالب غير موجود."])
        is_active = fields.get("is_active", "").strip().lower() in {"1", "true", "on", "yes"}
        composition.set_template_active(template, is_active, changed_by=changed_by)
        return
    raise SettingsValidationError(["القسم المطلوب غير صالح."])


@_login_required
def settings_page(request: HttpRequest) -> HttpResponse:
    forbidden = _owner_forbidden(request)
    if forbidden is not None:
        return forbidden
    if request.method == "POST":
        section = str(request.POST.get("section", "")).strip()
        if section not in _SETTINGS_SECTIONS:
            return _invalid_request()
        fields = _post_fields(request, _settings_allowed_fields(section))
        if fields is None:
            return _invalid_request()
        try:
            _save_settings_section(
                section,
                fields,
                changed_by=str(request.user.get_username()),
            )
        except SettingsValidationError as exc:
            return render(
                request,
                "shop/settings.html",
                _settings_context(errors=exc.errors),
                status=400,
            )
        except _DOMAIN_ERRORS:
            return _invalid_operation()
        return redirect("shop:settings")
    return render(request, "shop/settings.html", _settings_context())


@_login_required
def settings_cards_per_sheet(request: HttpRequest) -> HttpResponse:
    forbidden = _owner_forbidden(request)
    if forbidden is not None:
        return forbidden
    if request.method not in {"GET", "POST"}:
        return HttpResponseNotAllowed(["GET", "POST"])
    params = request.GET if request.method == "GET" else request.POST
    width_raw = str(params.get("width_cm", ""))
    height_raw = str(params.get("height_cm", ""))
    try:
        width_mm, height_mm = validate_card_size_cm_fields(width_raw, height_raw)
        sheet_width_mm, sheet_height_mm, margins, gap_mm = composition.current_layout_basis()
        capacity = preview_cards_per_sheet(
            width_mm=width_mm,
            height_mm=height_mm,
            sheet_width_mm=sheet_width_mm,
            sheet_height_mm=sheet_height_mm,
            margins=margins,
            gap_mm=gap_mm,
        )
    except SettingsValidationError as exc:
        message = " ".join(exc.errors)
        return JsonResponse({"ok": False, "error": message, "message": message}, status=400)
    return JsonResponse(
        {
            "ok": True,
            "cards_per_sheet": capacity,
            "message": f"عدد الكروت في الورقة: {capacity}",
        }
    )


@_login_required
def settings_price_example(request: HttpRequest) -> HttpResponse:
    forbidden = _owner_forbidden(request)
    if forbidden is not None:
        return forbidden
    if request.method not in {"GET", "POST"}:
        return HttpResponseNotAllowed(["GET", "POST"])
    params = request.GET if request.method == "GET" else request.POST
    fields = {
        key: str(params.get(key, ""))
        for key in (
            "margin_percent",
            "rounding_step_pounds",
            "minimum_price_pounds",
            "deposit_percent",
            "paper_price_pounds",
            "sheet_count",
        )
    }
    try:
        rule = validate_price_rule_fields(fields)
        try:
            paper_price_piasters = parse_nonnegative_pounds_to_piasters(
                fields["paper_price_pounds"]
            )
        except ValueError as exc:
            raise SettingsValidationError(
                ["سعر الورق يجب أن يكون رقماً غير سالب بالجنيه."]
            ) from exc
        sheet_raw = fields["sheet_count"].strip()
        if not sheet_raw.isdecimal() or int(sheet_raw) <= 0:
            raise SettingsValidationError(
                ["عدد الأوراق يجب أن يكون عدداً صحيحاً أكبر من صفر."]
            )
        quote = compute_price_example(
            rule=rule,
            paper_price_piasters=paper_price_piasters,
            sheet_count=int(sheet_raw),
        )
    except SettingsValidationError as exc:
        message = " ".join(exc.errors)
        return JsonResponse({"ok": False, "error": message, "message": message}, status=400)
    return JsonResponse(
        {
            "ok": True,
            "paper_cost_display": format_piasters(quote.paper_cost_piasters),
            "total_display": format_piasters(quote.total_piasters),
            "deposit_display": format_piasters(quote.deposit_piasters),
            "balance_display": format_piasters(quote.balance_piasters),
        }
    )


# --- Services -----------------------------------------------------------------

_SERVICE_IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png"}


@_login_required
def board(request: HttpRequest) -> HttpResponse:
    """Dashboard board: orders and service runs side by side, with service links."""
    orders = composition.get_recent_orders()
    for order in orders:
        order.created_at_ar = _format_arabic_datetime(order.created_at)
        order.status_label = order_status_label(str(order.status))
        order.card_type_label = card_type_label(str(order.card_type))
    runs = composition.service_runs()
    operator_names = {
        str(user.get_username()): (user.get_full_name().strip() or "المشغّل")
        for user in get_user_model().objects.all()
    }
    formatted_runs = []
    for run in runs:
        formatted_runs.append(
            {
                "run": run,
                "created_at_ar": _format_arabic_datetime(run.created_at),
                "total_piasters_display": format_piasters(int(run.total_piasters)) + " جنيه",
                "deposit_piasters_display": format_piasters(int(run.deposit_piasters)) + " جنيه",
                "user_display": operator_names.get(str(run.user), "المشغّل"),
            }
        )
    context = _screen_context(step=None)
    context["orders"] = orders
    context["service_runs"] = formatted_runs
    return render(request, "shop/board.html", context)


@_login_required
def service_single(request: HttpRequest) -> HttpResponse:
    """رص صورة واحدة: upload one image, enter cm size and copies, get price and PDF."""
    if request.method == "POST":
        return _service_submit(request, "single_image")
    return _service_form(request, "single_image")


@_login_required
def service_multi(request: HttpRequest) -> HttpResponse:
    """رص صور: upload many images, enter shared cm size, get price and PDF."""
    if request.method == "POST":
        return _service_submit(request, "multi_image")
    return _service_form(request, "multi_image")


_SERVICE_MAX_MARGIN_MM = 200.0
_SERVICE_MIN_GAP_MM = 2.0
_SERVICE_MAX_GAP_MM = 40.0


class _ServiceInputError(Exception):
    """A layout field the operator has to fix before the job can be priced."""


def _format_mm(value: float) -> str:
    """Show a millimetre value without a pointless decimal: 4.0 -> "4", 4.5 -> "4.5"."""
    rounded = round(float(value), 1)
    if rounded == int(rounded):
        return str(int(rounded))
    return f"{rounded:.1f}"


def _service_layout_from_post(request: HttpRequest) -> tuple[Margins, float]:
    """Read the four margins and the gap from the form, falling back to the shop defaults."""
    defaults = composition.get_service_margins()
    fields = (
        ("margin_top_mm", "الهامش العلوي", defaults.top_mm),
        ("margin_right_mm", "الهامش الأيمن", defaults.right_mm),
        ("margin_bottom_mm", "الهامش السفلي", defaults.bottom_mm),
        ("margin_left_mm", "الهامش الأيسر", defaults.left_mm),
    )
    parsed: dict[str, float] = {}
    for key, label, default in fields:
        raw = str(request.POST.get(key, "")).strip()
        if not raw:
            parsed[key] = float(default)
            continue
        try:
            value = float(raw)
        except ValueError as exc:
            raise _ServiceInputError(
                f"{label} غير صالح. اكتب رقماً بالمليمتر، مثل 4 أو 4.5."
            ) from exc
        if value != value or value in (float("inf"), float("-inf")):
            raise _ServiceInputError(f"{label} غير صالح. اكتب رقماً بالمليمتر.")
        value = round(value, 1)
        if value < 0:
            raise _ServiceInputError(f"{label} لا يقبل قيمة سالبة.")
        if value > _SERVICE_MAX_MARGIN_MM:
            raise _ServiceInputError(
                f"{label} أكبر من الحد المسموح ({_format_mm(_SERVICE_MAX_MARGIN_MM)} مم)."
            )
        parsed[key] = value

    margins = Margins(
        top_mm=parsed["margin_top_mm"],
        right_mm=parsed["margin_right_mm"],
        bottom_mm=parsed["margin_bottom_mm"],
        left_mm=parsed["margin_left_mm"],
    )

    gap_raw = str(request.POST.get("gap_mm", "")).strip()
    if not gap_raw:
        gap_mm = float(composition.get_service_gap_mm())
    else:
        try:
            gap_mm = round(float(gap_raw), 1)
        except ValueError as exc:
            raise _ServiceInputError(
                "الفاصل غير صالح. اكتب رقماً بالمليمتر، مثل 2 أو 2.5."
            ) from exc
        if gap_mm != gap_mm or gap_mm in (float("inf"), float("-inf")):
            raise _ServiceInputError("الفاصل غير صالح. اكتب رقماً بالمليمتر.")
        if gap_mm < _SERVICE_MIN_GAP_MM:
            raise _ServiceInputError(
                f"الفاصل لازم يكون {_format_mm(_SERVICE_MIN_GAP_MM)} مم على الأقل، "
                "عشان المقص يلاقي مسافة يقطع فيها."
            )
        if gap_mm > _SERVICE_MAX_GAP_MM:
            raise _ServiceInputError(
                f"الفاصل أكبر من الحد المسموح ({_format_mm(_SERVICE_MAX_GAP_MM)} مم)."
            )

    return margins, gap_mm


def _service_layout_context(context: dict[str, object], source: dict[str, str] | None) -> None:
    """Fill the margin and gap fields, keeping whatever the operator typed."""
    defaults = composition.get_service_margins()
    default_values = {
        "margin_top_mm": defaults.top_mm,
        "margin_right_mm": defaults.right_mm,
        "margin_bottom_mm": defaults.bottom_mm,
        "margin_left_mm": defaults.left_mm,
        "gap_mm": composition.get_service_gap_mm(),
    }
    for key, default in default_values.items():
        raw = "" if source is None else str(source.get(key, "")).strip()
        context[key] = raw or _format_mm(default)


def _service_shape_warning(design_path: str, width_mm: int, height_mm: int) -> bool:
    """True when the design's shape and the size typed for it disagree."""
    if width_mm == height_mm:
        return False
    design_width, design_height = design_dimensions(design_path)
    return (design_width > design_height) != (width_mm > height_mm)


def _service_layout_labels(
    context: dict[str, object], margins: Margins, gap_mm: float
) -> None:
    """Show the numbers the layout was built with on the confirm screen."""
    context["margin_top_display"] = _format_mm(margins.top_mm)
    context["margin_right_display"] = _format_mm(margins.right_mm)
    context["margin_bottom_display"] = _format_mm(margins.bottom_mm)
    context["margin_left_display"] = _format_mm(margins.left_mm)
    context["gap_display"] = _format_mm(gap_mm)


def _service_layout_from_draft(draft: dict[str, object]) -> tuple[Margins, float]:
    raw = draft.get("margins")
    stored = cast(dict[str, object], raw) if isinstance(raw, dict) else {}
    margins = Margins(
        top_mm=float(str(stored.get("top", 4))),
        right_mm=float(str(stored.get("right", 4))),
        bottom_mm=float(str(stored.get("bottom", 4))),
        left_mm=float(str(stored.get("left", 4))),
    )
    return margins, float(str(draft.get("gap_mm", 2)))


def _service_form(request: HttpRequest, service_type: str) -> HttpResponse:
    context = _screen_context(step=None)
    context["service_type"] = service_type
    context["service_type_label"] = (
        "رص صورة واحدة" if service_type == "single_image" else "رص صور"
    )
    papers = _paper_choice_rows()
    if not papers:
        context["error"] = "لا توجد أنواع ورق مفعلة. يرجى إضافة نوع ورق واحد على الأقل."
    context["papers"] = papers
    context["max_images"] = int(composition.ensure_shop_settings().max_images)
    _service_layout_context(context, None)
    template = (
        "shop/service_single.html" if service_type == "single_image" else "shop/service_multi.html"
    )
    return render(request, template, context)


def _service_submit(request: HttpRequest, service_type: str) -> HttpResponse:
    uploaded = request.FILES.getlist("design_file")
    if not uploaded:
        return _service_error(request, service_type, "لا توجد صور. يرجى رفع صورة واحدة على الأقل.")

    width_raw = str(request.POST.get("width_cm", "")).strip()
    height_raw = str(request.POST.get("height_cm", "")).strip()
    try:
        width_cm = int(width_raw)
        height_cm = int(height_raw)
    except (ValueError, TypeError):
        return _service_error(
            request, service_type, "المقاس يجب أن يكون عدداً صحيحاً أكبر من صفر بالسنتيمتر."
        )
    if width_cm <= 0 or height_cm <= 0:
        return _service_error(
            request, service_type, "المقاس يجب أن يكون أكبر من صفر بالسنتيمتر."
        )

    width_mm = width_cm * 10
    height_mm = height_cm * 10

    try:
        margins, gap_mm = _service_layout_from_post(request)
    except _ServiceInputError as exc:
        return _service_error(request, service_type, str(exc))

    # Validate files are JPG/PNG and readable
    saved_paths: list[str] = []
    for upload in uploaded:
        suffix = Path(upload.name).suffix.lower()
        if suffix not in _SERVICE_IMAGE_SUFFIXES:
            for path in saved_paths:
                with contextlib.suppress(OSError):
                    Path(path).unlink()
            return _service_error(
                request,
                service_type,
                "نوع ملف غير مدعوم. يرجى رفع ملف JPG أو PNG فقط.",
            )
        try:
            path = composition.save_service_image(upload)
            # Verify readable
            fitz.open(path).close()
            saved_paths.append(path)
        except Exception:
            for path in saved_paths:
                with contextlib.suppress(OSError):
                    Path(path).unlink()
            return _service_error(request, service_type, "لا يمكن قراءة الملف المرفوع.")

    # Validate size fits the sheet using service-specific defaults
    settings_row = composition.ensure_shop_settings()
    sheet_size = composition.ensure_sheet_size()

    try:
        result = composition.compute_service_imposition(
            width_mm=width_mm,
            height_mm=height_mm,
            quantity=len(saved_paths) if service_type == "multi_image" else int(
                request.POST.get("copies", "1")
            ),
            sheet_width_mm=int(sheet_size.width_mm),
            sheet_height_mm=int(sheet_size.height_mm),
            margins=margins,
            gap_mm=gap_mm,
        )
    except ImpossibleLayout:
        for path in saved_paths:
            with contextlib.suppress(OSError):
                Path(path).unlink()
        return _service_error(
            request,
            service_type,
            "التصميم لا يناسب الورقة الحالية مع الهوامش والفاصل المحددة.",
        )

    copies = (
        int(request.POST.get("copies", "1"))
        if service_type == "single_image"
        else len(saved_paths)
    )
    image_count = len(saved_paths)
    max_images = int(settings_row.max_images)
    max_copies = int(settings_row.max_copies)
    max_sheets = int(settings_row.max_sheets)
    if image_count > max_images:
        for path in saved_paths:
            with contextlib.suppress(OSError):
                Path(path).unlink()
        return _service_error(
            request,
            service_type,
            f"عدد الصور كثير جداً. الحد الأقصى {max_images} صورة.",
        )
    if copies > max_copies:
        for path in saved_paths:
            with contextlib.suppress(OSError):
                Path(path).unlink()
        return _service_error(
            request,
            service_type,
            f"عدد النسخ كثير جداً. الحد الأقصى {max_copies} نسخة.",
        )
    if result.sheet_count > max_sheets:
        for path in saved_paths:
            with contextlib.suppress(OSError):
                Path(path).unlink()
        return _service_error(
            request,
            service_type,
            f"عدد الأوراق كثير جداً. الحد الأقصى {max_sheets} ورقة.",
        )

    paper_type_id = int(request.POST.get("paper_type_id", "0"))
    paper_record = composition.get_active_paper_type(paper_type_id)
    if paper_record is None:
        for path in saved_paths:
            with contextlib.suppress(OSError):
                Path(path).unlink()
        return _service_error(request, service_type, "نوع الورق غير صالح.")

    rule = composition.price_rule_for_settings(settings_row)
    if rule is None:
        for path in saved_paths:
            with contextlib.suppress(OSError):
                Path(path).unlink()
        return _service_error(request, service_type, "لم يتم العثور على قاعدة التسعير.")

    total_piasters, deposit_piasters = composition.price_service_job(
        sheet_count=result.sheet_count,
        paper_price_piasters=int(paper_record.price_per_sheet_piasters),
        rule=rule,
    )

    grid = composition.service_grid_info(
        width_mm=width_mm,
        height_mm=height_mm,
        quantity=copies,
        sheet_width_mm=int(sheet_size.width_mm),
        sheet_height_mm=int(sheet_size.height_mm),
        margins=margins,
        gap_mm=gap_mm,
    )

    # Store in session for the confirm step
    draft_key = "shop_service_draft"
    draft = {
        "service_type": service_type,
        "image_paths": saved_paths,
        "width_cm": width_cm,
        "height_cm": height_cm,
        "width_mm": width_mm,
        "height_mm": height_mm,
        "shape_warning": _service_shape_warning(saved_paths[0], width_mm, height_mm),
        "copies": copies,
        "paper_type_id": paper_type_id,
        "margins": {
            "top": margins.top_mm,
            "right": margins.right_mm,
            "bottom": margins.bottom_mm,
            "left": margins.left_mm,
        },
        "gap_mm": gap_mm,
        "sheet_count": result.sheet_count,
        "total_piasters": total_piasters,
        "deposit_piasters": deposit_piasters,
        "grid": grid,
    }
    request.session[draft_key] = draft

    context = _screen_context(step=None)
    context["service_type"] = service_type
    context["service_type_label"] = (
        "رص صورة واحدة" if service_type == "single_image" else "رص صور"
    )
    context["sheet_count"] = result.sheet_count
    context["total_piasters_display"] = format_piasters(total_piasters) + " جنيه"
    context["deposit_piasters_display"] = format_piasters(deposit_piasters) + " جنيه"
    context["paper_name"] = str(paper_record.name)
    context["width_cm"] = width_cm
    context["height_cm"] = height_cm
    context["shape_warning"] = _service_shape_warning(saved_paths[0], width_mm, height_mm)
    context["copies"] = copies
    context["image_count"] = len(saved_paths)
    context["display_count"] = copies if service_type == "single_image" else len(saved_paths)
    _service_layout_labels(context, margins, gap_mm)
    context["grid_columns"] = grid["columns"]
    context["grid_rows"] = grid["rows"]
    context["grid_capacity"] = grid["capacity_per_sheet"]
    context["grid_sheets"] = grid["sheets_needed"]
    context["grid_last_sheet"] = grid["last_sheet_count"]
    return render(request, "shop/service_confirm.html", context)


def _service_error(
    request: HttpRequest, service_type: str, message: str
) -> HttpResponse:
    context = _screen_context(step=None)
    context["service_type"] = service_type
    context["service_type_label"] = (
        "رص صورة واحدة" if service_type == "single_image" else "رص صور"
    )
    context["error"] = message
    context["papers"] = _paper_choice_rows()
    context["max_images"] = int(composition.ensure_shop_settings().max_images)
    _service_layout_context(context, cast(dict[str, str], request.POST))
    template = (
        "shop/service_single.html" if service_type == "single_image" else "shop/service_multi.html"
    )
    return render(request, template, context)


@_login_required
def service_confirm(request: HttpRequest) -> HttpResponse:
    """Produce the print-ready PDF and record the service run."""
    draft_key = "shop_service_draft"
    draft = request.session.get(draft_key)
    if not draft:
        return redirect("shop:board")

    if request.method != "POST":
        return redirect("shop:board")

    service_type = str(draft["service_type"])
    image_paths = draft["image_paths"]
    width_mm = int(draft["width_mm"])
    height_mm = int(draft["height_mm"])
    copies = int(draft["copies"])
    paper_type_id = int(draft["paper_type_id"])
    margins, gap_mm = _service_layout_from_draft(cast(dict[str, object], draft))
    total_piasters = int(draft["total_piasters"])
    deposit_piasters = int(draft["deposit_piasters"])

    paper_record = composition.get_active_paper_type(paper_type_id)
    if paper_record is None:
        return redirect("shop:board")

    settings_row = composition.get_shop_settings()
    sheet_size = composition.active_sheet_size()
    if settings_row is None or sheet_size is None:
        return redirect("shop:board")

    if service_type == "single_image":
        result = composition.compute_service_imposition(
            width_mm=width_mm,
            height_mm=height_mm,
            quantity=copies,
            sheet_width_mm=int(sheet_size.width_mm),
            sheet_height_mm=int(sheet_size.height_mm),
            margins=margins,
            gap_mm=gap_mm,
        )
    else:
        result = composition.compute_service_multi_imposition(
            image_count=len(image_paths),
            width_mm=width_mm,
            height_mm=height_mm,
            sheet_width_mm=int(sheet_size.width_mm),
            sheet_height_mm=int(sheet_size.height_mm),
            margins=margins,
            gap_mm=gap_mm,
        )
    sheet_count = int(result.sheet_count)

    # Build design_paths mapping design_id -> saved file path
    design_paths: dict[int, str] = {
        i + 1: str(path) for i, path in enumerate(image_paths)
    }

    # Render print file
    out_path = (
        shop_files_dir()
        / "services"
        / f"service-{uuid.uuid4().hex}.pdf"
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    rendered = render_print_file(
        result,
        str(out_path),
        int(sheet_size.width_mm),
        int(sheet_size.height_mm),
        design_paths=design_paths,
        collapse_sheets=(service_type == "single_image"),
    )

    # Record service run and deduct tracked stock atomically.
    user_name = str(request.user.get_username()) if request.user.is_authenticated else "operator"
    try:
        with composition.atomic_block():
            use_cases.deduct_paper_stock(paper_record, sheets=sheet_count)
            composition.create_service_run(
                user=user_name,
                service_type=service_type,
                image_count=len(image_paths),
                width_cm=int(draft["width_cm"]),
                height_cm=int(draft["height_cm"]),
                margins=margins,
                gap_mm=gap_mm,
                sheet_count=sheet_count,
                paper_type=paper_record,
                total_piasters=total_piasters,
                deposit_piasters=deposit_piasters,
                file_path=str(rendered.relative_to(shop_files_dir())),
            )
    except InsufficientStock as exc:
        with contextlib.suppress(OSError):
            Path(rendered).unlink()
        draft_dict = cast(dict[str, object], draft)
        return _render_service_confirm_error(request, draft_dict, str(exc))
    except _DOMAIN_ERRORS:
        with contextlib.suppress(OSError):
            Path(rendered).unlink()
        return _invalid_operation()

    # Clean up session draft
    request.session.pop(draft_key, None)

    context = _screen_context(step=None)
    context["service_type"] = service_type
    context["service_type_label"] = (
        "رص صورة واحدة" if service_type == "single_image" else "رص صور"
    )
    context["pdf_path"] = str(rendered)
    context["sheet_count"] = sheet_count
    context["total_piasters_display"] = format_piasters(total_piasters) + " جنيه"
    context["deposit_piasters_display"] = format_piasters(deposit_piasters) + " جنيه"
    context["copies"] = copies
    _service_layout_labels(context, margins, gap_mm)
    if service_type == "single_image":
        context["print_instruction"] = _service_print_instruction(
            sheet_count=result.sheet_count,
            capacity=result.per_sheet_capacity[1],
            last_sheet_count=len(result.sheets[-1].placements),
        )
    return render(request, "shop/service_done.html", context)


def _service_print_instruction(
    *,
    sheet_count: int,
    capacity: int,
    last_sheet_count: int,
) -> str:
    if sheet_count == 1:
        return "اطبع الصفحة الأولى مرة واحدة"
    if last_sheet_count == capacity:
        return f"اطبع الصفحة الأولى {sheet_count} مرات"
    return f"اطبع الصفحة الأولى {sheet_count - 1} مرات، والصفحة الثانية مرة واحدة"


def _render_service_confirm_error(
    request: HttpRequest,
    draft: dict[str, object],
    message: str,
) -> HttpResponse:
    service_type = str(draft["service_type"])
    grid = cast(dict[str, object], draft["grid"])
    paper_type_id = int(str(draft["paper_type_id"]))
    paper_record = composition.get_paper_type(paper_type_id)
    image_paths = cast(list[object], draft["image_paths"])
    copies = int(str(draft["copies"]))
    margins, gap_mm = _service_layout_from_draft(draft)
    context = _screen_context(step=None)
    context.update(
        {
            "service_type": service_type,
            "service_type_label": (
                "رص صورة واحدة" if service_type == "single_image" else "رص صور"
            ),
            "error": message,
            "display_count": copies if service_type == "single_image" else len(image_paths),
            "width_cm": int(str(draft["width_cm"])),
            "height_cm": int(str(draft["height_cm"])),
            "paper_name": str(paper_record.name) if paper_record is not None else "",
            "shape_warning": bool(draft.get("shape_warning", False)),
            "grid_columns": grid["columns"],
            "grid_rows": grid["rows"],
            "grid_capacity": grid["capacity_per_sheet"],
            "grid_sheets": grid["sheets_needed"],
            "grid_last_sheet": grid["last_sheet_count"],
            "total_piasters_display": format_piasters(int(str(draft["total_piasters"]))) + " جنيه",
            "deposit_piasters_display": format_piasters(int(str(draft["deposit_piasters"])))
            + " جنيه",
        }
    )
    _service_layout_labels(context, margins, gap_mm)
    return render(request, "shop/service_confirm.html", context)


@_login_required
def service_print_file(request: HttpRequest, path: str) -> HttpResponse:
    """Serve a produced service print file for download."""
    safe_path = shop_files_dir() / path
    if not safe_path.is_file() or not str(safe_path).startswith(str(shop_files_dir())):
        raise Http404("print file not found")
    content = composition.read_file_bytes(safe_path)
    response = HttpResponse(content, content_type="application/pdf")
    response["Content-Disposition"] = 'attachment; filename="service-print.pdf"'
    return response
