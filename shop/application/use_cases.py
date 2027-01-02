"""Order use cases for phase 1.

Application code: imports shop.domain and the standard library only. Dependencies
(factories and lookups) are passed in by the adapter/interface layer.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from contextlib import AbstractContextManager, nullcontext
from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Protocol, cast

from shop.domain.imposition import (
    Constraints,
    ImpositionRequest,
    ImpositionResult,
    Item,
    Margins,
    impose,
)
from shop.domain.imposition import ImpossibleLayout as ImpossibleLayout
from shop.domain.order_status import (
    IllegalTransition as IllegalTransition,
)
from shop.domain.order_status import (
    OrderStatus,
    can_transition,
)
from shop.domain.pricing import NoCurrentImposition, PriceQuote, price_order


class OrderAlreadyPriced(Exception):
    """P-7: the snapshot fields are written once and never recomputed."""


class OrderNotPriced(Exception):
    """B-2: the order is priced after imposition and before preview."""


class ProductionBlocked(Exception):
    """S-2/I-4: production needs the current run, matching approval, and print file."""


class DeliveryBalanceDue(Exception):
    """S-2: delivered needs the balance collected or recorded as a debt."""


class InsufficientStock(ValueError):
    """Tracked paper stock cannot cover the sheets requested by a run."""


class PaperStockRecord(Protocol):
    name: str
    stock_sheets: int | None

    def save(self, update_fields: list[str] | None = None) -> None: ...


class CustomerRecord(Protocol):
    pk: int
    name: str
    phone: str


class CustomerFactory(Protocol):
    def __call__(self, *, name: str, phone: str) -> CustomerRecord: ...


class PaymentRecord(Protocol):
    pk: int
    order_id: int
    kind: str
    amount_piasters: int
    paid_at: datetime
    recorded_by: str


class PaymentFactory(Protocol):
    def __call__(
        self,
        *,
        order: OrderRecord,
        kind: str,
        amount_piasters: int,
        paid_at: datetime,
        recorded_by: str,
    ) -> PaymentRecord: ...


class PaymentAmountRecord(Protocol):
    @property
    def amount_piasters(self) -> int: ...


@dataclass(frozen=True)
class PaymentSummary:
    payments_total_piasters: int
    balance_piasters: int


class StatusEventRecord(Protocol):
    @property
    def from_status(self) -> str: ...

    @property
    def to_status(self) -> str: ...

    @property
    def at(self) -> datetime: ...

    @property
    def by(self) -> str: ...

    @property
    def reason(self) -> str: ...


class OrderRecord(Protocol):
    pk: int
    status: str
    card_type: str
    religion: str
    quantity_cards: int
    design_fee_piasters: int
    reprint_count: int
    total_piasters: int | None
    deposit_required_piasters: int | None
    deposit_percent_override: int | None
    sheet_count: int | None
    paper_price_snapshot: int | None
    margin_snapshot: int | None
    price_rule_id: int | None
    priced_at: datetime | None
    paper_type: PaperStockRecord

    def save(self, update_fields: list[str] | None = None) -> None: ...

    def set_status(
        self,
        to_status: str,
        *,
        actor: str,
        reason: str = "",
        at: datetime | None = None,
    ) -> StatusEventRecord: ...


class DesignRecord(Protocol):
    @property
    def pk(self) -> int: ...

    @property
    def order_id(self) -> int: ...

    @property
    def width_mm(self) -> int: ...

    @property
    def height_mm(self) -> int: ...

    @property
    def bleed_mm(self) -> int: ...

    @property
    def rotation_allowed(self) -> bool: ...


class SheetSizeRecord(Protocol):
    @property
    def width_mm(self) -> int: ...

    @property
    def height_mm(self) -> int: ...


class SettingsRecord(Protocol):
    @property
    def gap_mm(self) -> int: ...

    @property
    def margins(self) -> dict[str, int]: ...


class PriceRuleRecord(Protocol):
    @property
    def pk(self) -> int: ...

    @property
    def margin_percent(self) -> int: ...

    @property
    def rounding_step_piasters(self) -> int: ...

    @property
    def minimum_price_piasters(self) -> int: ...

    @property
    def deposit_percent(self) -> int: ...


class ExceptionEventRecord(Protocol):
    @property
    def pk(self) -> int: ...


class ExceptionEventFactory(Protocol):
    def __call__(
        self,
        *,
        order: OrderRecord,
        kind: str,
        payload_json: dict[str, object],
    ) -> ExceptionEventRecord: ...


class ImpositionRunRecord(Protocol):
    @property
    def pk(self) -> int: ...

    @property
    def sheet_count(self) -> int: ...

    @property
    def is_current(self) -> bool: ...

    @property
    def algorithm_version(self) -> str: ...

    @property
    def request_json(self) -> dict[str, object]: ...

    @property
    def result_json(self) -> dict[str, object]: ...

    @property
    def print_file_path(self) -> str: ...


class PreviewVersionRecord(Protocol):
    @property
    def pk(self) -> int: ...

    @property
    def order_id(self) -> int: ...

    @property
    def version_no(self) -> int: ...

    @property
    def design_id(self) -> int: ...


class ApprovalRecord(Protocol):
    @property
    def order_id(self) -> int: ...

    @property
    def preview_version_id(self) -> int: ...

    @property
    def preview_version(self) -> PreviewVersionRecord: ...


@dataclass(frozen=True)
class _OrderFacts:
    design_fee_piasters: int


def validate_card_type(card_type: str, allowed_card_types: object) -> str:
    allowed = cast(Iterable[str], allowed_card_types)
    if card_type not in allowed:
        raise ValueError("card type is not one of the seven contract types (C0)")
    return card_type


def validate_card_data(
    card_data: Mapping[str, str],
    field_names: tuple[str, ...],
) -> dict[str, str]:
    allowed = set(field_names)
    unknown = set(card_data) - allowed
    if unknown:
        raise ValueError(f"unknown card data fields: {sorted(unknown)}")
    cleaned: dict[str, str] = {}
    for field_name in field_names:
        raw = card_data.get(field_name)
        if raw is None or not raw.strip():
            raise ValueError(f"card data field is required: {field_name}")
        cleaned[field_name] = raw.strip()
    return cleaned


def create_customer(
    customer_factory: object,
    *,
    name: str,
    phone: str,
) -> CustomerRecord:
    cleaned_name = name.strip()
    cleaned_phone = phone.strip()
    if not cleaned_name or not cleaned_phone:
        raise ValueError("customer name and phone are required")
    factory = cast("CustomerFactory", customer_factory)
    return factory(name=cleaned_name, phone=cleaned_phone)


def balance_from_payments(total_piasters: int, payments_total_piasters: int) -> int:
    if total_piasters < 0 or payments_total_piasters < 0:
        raise ValueError("money totals must not be negative")
    return total_piasters - payments_total_piasters


def payment_summary(
    order: OrderRecord,
    payments: Iterable[PaymentAmountRecord],
) -> PaymentSummary:
    if order.total_piasters is None:
        raise ValueError("order has not been priced")
    payments_total = sum(payment.amount_piasters for payment in payments)
    return PaymentSummary(
        payments_total_piasters=payments_total,
        balance_piasters=balance_from_payments(order.total_piasters, payments_total),
    )


def record_payment(
    payment_factory: object,
    *,
    order: OrderRecord,
    kind: str,
    amount_piasters: int,
    paid_at: datetime,
    recorded_by: str,
) -> PaymentRecord:
    if amount_piasters <= 0:
        raise ValueError("payment amount must be positive piasters")
    cleaned_kind = kind.strip()
    cleaned_recorder = recorded_by.strip()
    if not cleaned_kind or not cleaned_recorder:
        raise ValueError("payment kind and recorder are required")
    factory = cast("PaymentFactory", payment_factory)
    return factory(
        order=order,
        kind=cleaned_kind,
        amount_piasters=amount_piasters,
        paid_at=paid_at,
        recorded_by=cleaned_recorder,
    )


def _validated_deposit_override(deposit_percent_override: int | None) -> int | None:
    if deposit_percent_override is None:
        return None
    if (
        not isinstance(deposit_percent_override, int)
        or isinstance(deposit_percent_override, bool)
        or deposit_percent_override < 0
        or deposit_percent_override > 100
    ):
        raise ValueError("deposit percent override must be between 0 and 100")
    return deposit_percent_override


def create_order(
    order_factory: object,
    *,
    customer: object,
    card_type: str,
    religion: str = "",
    quantity_cards: int,
    paper_type: object,
    deposit_percent_override: int | None = None,
) -> OrderRecord:
    if quantity_cards <= 0:
        raise ValueError("quantity_cards must be positive")
    override = _validated_deposit_override(deposit_percent_override)
    factory = cast("OrderFactory", order_factory)
    return factory(
        customer=customer,
        card_type=card_type,
        religion=religion,
        quantity_cards=quantity_cards,
        paper_type=paper_type,
        status=OrderStatus.DRAFT.value,
        deposit_percent_override=override,
    )


class OrderFactory(Protocol):
    def __call__(
        self,
        *,
        customer: object,
        card_type: str,
        religion: str = "",
        quantity_cards: int,
        paper_type: object,
        status: str,
        deposit_percent_override: int | None = None,
    ) -> OrderRecord: ...


def attach_design(
    order: OrderRecord,
    design_factory: object,
    *,
    file: str,
    width_mm: int,
    height_mm: int,
    template: object | None = None,
    bleed_mm: int = 0,
    rotation_allowed: bool = True,
) -> DesignRecord:
    if not file:
        raise ValueError("design file is required")
    if width_mm <= 0 or height_mm <= 0:
        raise ValueError("design dimensions must be positive")
    if bleed_mm < 0:
        raise ValueError("bleed must not be negative")
    factory = cast("DesignFactory", design_factory)
    return factory(
        order=order,
        template=template,
        file=file,
        width_mm=width_mm,
        height_mm=height_mm,
        bleed_mm=bleed_mm,
        rotation_allowed=rotation_allowed,
    )


class DesignFactory(Protocol):
    def __call__(
        self,
        *,
        order: OrderRecord,
        template: object | None,
        file: str,
        width_mm: int,
        height_mm: int,
        bleed_mm: int,
        rotation_allowed: bool,
    ) -> DesignRecord: ...


def _margin_value(margins: dict[str, int], key: str) -> int:
    value: object = margins.get(key)
    if not isinstance(value, int) or isinstance(value, bool):
        raise ValueError(f"settings margins missing integer {key}")
    return value


def _margins_from_settings(settings: SettingsRecord) -> Margins:
    margins = settings.margins
    return Margins(
        top_mm=_margin_value(margins, "top_mm"),
        right_mm=_margin_value(margins, "right_mm"),
        bottom_mm=_margin_value(margins, "bottom_mm"),
        left_mm=_margin_value(margins, "left_mm"),
    )


class RunFactory(Protocol):
    def __call__(
        self,
        *,
        order: OrderRecord,
        request_json: dict[str, object],
        result_json: dict[str, object],
        sheet_count: int,
        copy_count: int,
        is_current: bool,
        algorithm_version: str,
    ) -> ImpositionRunRecord: ...


def record_layout_exception(
    order: OrderRecord,
    exception_factory: object,
    *,
    exception: ImpossibleLayout,
) -> ExceptionEventRecord:
    message = str(exception)
    kind = "card_too_large" if "G-6: card does not fit" in message else "layout_impossible"
    factory = cast("ExceptionEventFactory", exception_factory)
    return factory(
        order=order,
        kind=kind,
        payload_json={"message": message},
    )


def run_imposition(
    order: OrderRecord,
    *,
    design: DesignRecord,
    sheet_size: SheetSizeRecord,
    settings: SettingsRecord,
    deactivate_current_runs: object,
    create_run: object,
    atomic: object | None = None,
) -> tuple[ImpositionResult, ImpositionRunRecord]:
    if design.order_id != order.pk:
        raise ValueError("design does not belong to the order")
    request = ImpositionRequest(
        sheet_width_mm=sheet_size.width_mm,
        sheet_height_mm=sheet_size.height_mm,
        items=[
            Item(
                design_id=design.pk,
                width_mm=design.width_mm,
                height_mm=design.height_mm,
                quantity=order.quantity_cards,
                bleed_mm=design.bleed_mm,
                rotation_allowed=design.rotation_allowed,
            )
        ],
        constraints=Constraints(
            margins_mm=_margins_from_settings(settings),
            gap_mm=settings.gap_mm,
        ),
    )
    result = impose(request)
    deactivate = cast("DeactivateRuns", deactivate_current_runs)
    run_factory = cast("RunFactory", create_run)
    request_payload = cast(dict[str, object], asdict(request))
    result_payload = cast(dict[str, object], asdict(result))
    with _atomic_block(atomic):
        deactivate(order)
        run = run_factory(
            order=order,
            request_json=request_payload,
            result_json=result_payload,
            sheet_count=result.sheet_count,
            copy_count=order.quantity_cards,
            is_current=True,
            algorithm_version=result.algorithm_version,
        )
    return result, run


class DeactivateRuns(Protocol):
    def __call__(self, order: OrderRecord) -> None: ...


class AtomicBlockFactory(Protocol):
    def __call__(self) -> AbstractContextManager[object]: ...


def _atomic_block(atomic: object | None) -> AbstractContextManager[object]:
    if atomic is None:
        return nullcontext()
    factory = cast("AtomicBlockFactory", atomic)
    return factory()


class CurrentRunLookup(Protocol):
    def __call__(self, order: OrderRecord) -> ImpositionRunRecord | None: ...


@dataclass(frozen=True)
class _EffectivePriceRule:
    pk: int
    margin_percent: int
    rounding_step_piasters: int
    minimum_price_piasters: int
    deposit_percent: int


def _effective_price_rule(
    rule: PriceRuleRecord,
    deposit_percent_override: int | None,
) -> PriceRuleRecord:
    override = _validated_deposit_override(deposit_percent_override)
    deposit_percent = rule.deposit_percent if override is None else override
    return _EffectivePriceRule(
        pk=rule.pk,
        margin_percent=rule.margin_percent,
        rounding_step_piasters=rule.rounding_step_piasters,
        minimum_price_piasters=rule.minimum_price_piasters,
        deposit_percent=deposit_percent,
    )


def price_order_now(
    order: OrderRecord,
    *,
    rule: PriceRuleRecord,
    paper_price_piasters: int,
    get_current_run: object,
    priced_at: datetime,
) -> PriceQuote:
    lookup = cast("CurrentRunLookup", get_current_run)
    current_run = lookup(order)
    if current_run is None or not current_run.is_current or current_run.sheet_count <= 0:
        raise NoCurrentImposition("P-10: there is no current imposition run")
    if order.priced_at is not None:
        raise OrderAlreadyPriced("P-7: order snapshot fields are already written")
    effective_rule = _effective_price_rule(rule, order.deposit_percent_override)
    quote = price_order(
        _OrderFacts(design_fee_piasters=order.design_fee_piasters),
        effective_rule,
        paper_price_piasters,
        current_run.sheet_count,
    )
    order.sheet_count = current_run.sheet_count
    order.paper_price_snapshot = paper_price_piasters
    order.margin_snapshot = rule.margin_percent
    order.price_rule_id = rule.pk
    order.total_piasters = quote.total_piasters
    order.deposit_required_piasters = quote.deposit_piasters
    order.priced_at = priced_at
    order.save(
        update_fields=[
            "sheet_count",
            "paper_price_snapshot",
            "margin_snapshot",
            "price_rule",
            "total_piasters",
            "deposit_required_piasters",
            "priced_at",
            "updated_at",
        ]
    )
    return quote


class PreviewFactory(Protocol):
    def __call__(
        self,
        *,
        order: OrderRecord,
        version_no: int,
        design: DesignRecord,
        note: str,
    ) -> PreviewVersionRecord: ...


class NextVersionNo(Protocol):
    def __call__(self, order: OrderRecord) -> int: ...


def create_preview(
    order: OrderRecord,
    preview_factory: object,
    *,
    design: DesignRecord,
    next_version_no: object,
    note: str = "",
) -> PreviewVersionRecord:
    if design.order_id != order.pk:
        raise ValueError("preview design does not belong to the order")
    if order.priced_at is None:
        raise OrderNotPriced(f"order {order.pk} must be priced before preview (B-2)")
    if not can_transition(order.status, OrderStatus.PREVIEW, "operator"):
        raise IllegalTransition(f"order {order.pk}: cannot create preview from {order.status}")
    next_number = cast("NextVersionNo", next_version_no)
    version_no = next_number(order)
    if version_no <= 0:
        raise ValueError("preview version number must be positive")
    factory = cast("PreviewFactory", preview_factory)
    preview = factory(order=order, version_no=version_no, design=design, note=note)
    order.set_status(
        OrderStatus.PREVIEW.value,
        actor="operator",
        reason=f"preview version {version_no}",
    )
    return preview


class ApprovalFactory(Protocol):
    def __call__(
        self,
        *,
        order: OrderRecord,
        preview_version: PreviewVersionRecord,
        approved_by: str,
        approved_at: datetime,
        channel: str,
    ) -> ApprovalRecord: ...


class LatestPreviewLookup(Protocol):
    def __call__(self, order: OrderRecord) -> PreviewVersionRecord | None: ...


def revise_preview(
    order: OrderRecord,
    preview_factory: object,
    *,
    design: DesignRecord,
    note: str,
    next_version_no: object,
) -> PreviewVersionRecord:
    if design.order_id != order.pk:
        raise ValueError("revision design does not belong to the order")
    written_note = note.strip()
    if not written_note:
        raise ValueError("S-2: revision requires a written note on the version")
    if not can_transition(order.status, OrderStatus.REVISION, "operator"):
        raise IllegalTransition(f"order {order.pk}: cannot request revision from {order.status}")
    next_number = cast("NextVersionNo", next_version_no)
    version_no = next_number(order)
    if version_no <= 0:
        raise ValueError("preview version number must be positive")
    factory = cast("PreviewFactory", preview_factory)
    preview = factory(order=order, version_no=version_no, design=design, note=written_note)
    order.set_status(
        OrderStatus.REVISION.value,
        actor="operator",
        reason=written_note,
    )
    order.set_status(
        OrderStatus.PREVIEW.value,
        actor="operator",
        reason=f"preview version {version_no}",
    )
    return preview


def record_approval(
    order: OrderRecord,
    approval_factory: object,
    *,
    preview_version: PreviewVersionRecord,
    approved_by: str,
    approved_at: datetime,
    channel: str,
    latest_preview: object,
) -> ApprovalRecord:
    if preview_version.order_id != order.pk:
        raise ValueError("preview version does not belong to the order")
    if order.priced_at is None:
        raise OrderNotPriced(f"order {order.pk} must be priced before approval (B-2)")
    latest_lookup = cast("LatestPreviewLookup", latest_preview)
    latest = latest_lookup(order)
    if latest is None or latest.pk != preview_version.pk:
        raise ValueError("S-2: approval must be recorded on the current preview version")
    if not can_transition(order.status, OrderStatus.APPROVED, "customer"):
        raise IllegalTransition(f"order {order.pk}: cannot approve from {order.status}")
    factory = cast("ApprovalFactory", approval_factory)
    approval = factory(
        order=order,
        preview_version=preview_version,
        approved_by=approved_by,
        approved_at=approved_at,
        channel=channel,
    )
    order.set_status(
        OrderStatus.APPROVED.value,
        actor="customer",
        reason="approval recorded on the current preview version",
        at=approved_at,
    )
    return approval


class LatestApprovalLookup(Protocol):
    def __call__(self, order: OrderRecord) -> ApprovalRecord | None: ...


class PrintFileExists(Protocol):
    def __call__(self, path: str) -> bool: ...


class PrintFileRenderer(Protocol):
    def __call__(self, order: OrderRecord, run: ImpositionRunRecord) -> str: ...


class PrintFilePathSaver(Protocol):
    def __call__(self, run: ImpositionRunRecord, path: str) -> None: ...


def _run_design_id(run: ImpositionRunRecord) -> int | None:
    items = run.request_json.get("items")
    if not isinstance(items, list) or not items:
        return None
    first = cast(list[dict[str, object]], items)[0]
    design_id = first.get("design_id")
    if isinstance(design_id, int) and not isinstance(design_id, bool):
        return design_id
    return None


def _production_ready_run(
    order: OrderRecord,
    *,
    get_current_run: object,
    get_latest_approval: object,
    get_latest_preview: object | None,
) -> ImpositionRunRecord:
    run_lookup = cast("CurrentRunLookup", get_current_run)
    current_run = run_lookup(order)
    if current_run is None or not current_run.is_current:
        raise ProductionBlocked("I-4: there is no current imposition run")
    approval_lookup = cast("LatestApprovalLookup", get_latest_approval)
    approval = approval_lookup(order)
    if approval is None or approval.order_id != order.pk:
        raise ProductionBlocked("I-4: no approval is recorded for this order")
    preview = approval.preview_version
    if preview.order_id != order.pk:
        raise ProductionBlocked("I-4: the approved preview belongs to another order")
    if _run_design_id(current_run) != preview.design_id:
        raise ProductionBlocked("I-4: approval is not on the version the current run used")
    if get_latest_preview is not None:
        preview_lookup = cast("LatestPreviewLookup", get_latest_preview)
        latest_preview = preview_lookup(order)
        if latest_preview is None or latest_preview.pk != approval.preview_version_id:
            raise ProductionBlocked("I-4: approval is not on the current preview version")
    return current_run


def generate_print_file(
    order: OrderRecord,
    *,
    get_current_run: object,
    get_latest_approval: object,
    get_latest_preview: object | None = None,
    render_print_file: object,
    save_print_file_path: object,
) -> str:
    current_run = _production_ready_run(
        order,
        get_current_run=get_current_run,
        get_latest_approval=get_latest_approval,
        get_latest_preview=get_latest_preview,
    )
    renderer = cast("PrintFileRenderer", render_print_file)
    path = renderer(order, current_run)
    if not path:
        raise ProductionBlocked("I-4: the print file was not generated")
    saver = cast("PrintFilePathSaver", save_print_file_path)
    saver(current_run, path)
    return path


def current_print_file_path(order: OrderRecord, *, get_current_run: object) -> str:
    run_lookup = cast("CurrentRunLookup", get_current_run)
    current_run = run_lookup(order)
    if current_run is None or not current_run.is_current or not current_run.print_file_path:
        raise ProductionBlocked("I-4: there is no print file for the current run")
    return current_run.print_file_path


def per_sheet_capacity_for(run: ImpositionRunRecord, design_id: int) -> int:
    capacity = run.result_json.get("per_sheet_capacity")
    if not isinstance(capacity, dict):
        raise ValueError("imposition result has no per-sheet capacity")
    capacity_map = cast(dict[object, object], capacity)
    raw_value = capacity_map.get(design_id)
    if raw_value is None:
        raw_value = capacity_map.get(str(design_id))
    if not isinstance(raw_value, int) or isinstance(raw_value, bool) or raw_value <= 0:
        raise ValueError("imposition result has no capacity for this design")
    return raw_value


def start_production(
    order: OrderRecord,
    *,
    get_current_run: object,
    get_latest_approval: object,
    print_file_exists: object,
    get_latest_preview: object | None = None,
    reason: str = "print file generated from the approved preview version",
) -> StatusEventRecord:
    current_run = _production_ready_run(
        order,
        get_current_run=get_current_run,
        get_latest_approval=get_latest_approval,
        get_latest_preview=get_latest_preview,
    )
    exists = cast("PrintFileExists", print_file_exists)
    if not current_run.print_file_path or not exists(current_run.print_file_path):
        raise ProductionBlocked("I-4: the print file has not been generated from the current run")
    if not can_transition(order.status, OrderStatus.IN_PRODUCTION, "system"):
        return order.set_status(
            OrderStatus.IN_PRODUCTION.value,
            actor="system",
            reason=reason,
        )
    deduct_paper_stock(order.paper_type, sheets=int(current_run.sheet_count))
    return order.set_status(
        OrderStatus.IN_PRODUCTION.value,
        actor="system",
        reason=reason,
    )


def mark_ready(
    order: OrderRecord,
    *,
    actor: str = "operator",
    reason: str = "printing finished",
    at: datetime | None = None,
) -> StatusEventRecord:
    return order.set_status(OrderStatus.READY.value, actor=actor, reason=reason, at=at)


def mark_delivered(
    order: OrderRecord,
    *,
    payments_total_piasters: int,
    actor: str = "operator",
    reason: str = "balance collected or recorded as a debt",
    at: datetime | None = None,
) -> StatusEventRecord:
    if order.total_piasters is None:
        raise ValueError("order has not been priced")
    balance_piasters = balance_from_payments(order.total_piasters, payments_total_piasters)
    if balance_piasters > 0 and not reason.strip():
        raise DeliveryBalanceDue("S-2: outstanding balance must be recorded as a debt")
    return order.set_status(OrderStatus.DELIVERED.value, actor=actor, reason=reason, at=at)


def cancel_order(
    order: OrderRecord,
    *,
    reason: str,
    actor: str = "owner",
    at: datetime | None = None,
) -> StatusEventRecord:
    if not reason.strip():
        raise ValueError("S-2: cancel requires a written reason")
    previous_status = order.status
    event = order.set_status(OrderStatus.CANCELED.value, actor=actor, reason=reason, at=at)
    if (
        previous_status in {OrderStatus.IN_PRODUCTION.value, OrderStatus.READY.value}
        and order.sheet_count is not None
        and order.sheet_count > 0
    ):
        restore_paper_stock(order.paper_type, sheets=int(order.sheet_count))
    return event


def deduct_paper_stock(paper: PaperStockRecord, *, sheets: int) -> None:
    if not isinstance(sheets, int) or isinstance(sheets, bool) or sheets <= 0:
        raise ValueError("sheets must be positive")
    if paper.stock_sheets is None:
        return
    available = int(paper.stock_sheets)
    if available < sheets:
        raise InsufficientStock(
            f"المخزون غير كافٍ من {paper.name}. المطلوب {sheets} ورقة والمتاح {available} ورقة."
        )
    paper.stock_sheets = available - sheets
    paper.save(update_fields=["stock_sheets", "updated_at"])


def restore_paper_stock(paper: PaperStockRecord, *, sheets: int) -> None:
    if not isinstance(sheets, int) or isinstance(sheets, bool) or sheets <= 0:
        raise ValueError("sheets must be positive")
    if paper.stock_sheets is None:
        return
    paper.stock_sheets = int(paper.stock_sheets) + sheets
    paper.save(update_fields=["stock_sheets", "updated_at"])


def restore_stock_on_order_deletion(order: OrderRecord) -> None:
    """Return reserved stock before an order row is deleted by a use case."""
    if order.status not in {
        OrderStatus.IN_PRODUCTION.value,
        OrderStatus.READY.value,
        OrderStatus.DELIVERED.value,
    }:
        return
    if order.sheet_count is None or order.sheet_count <= 0:
        return
    restore_paper_stock(order.paper_type, sheets=int(order.sheet_count))


def reprint(order: OrderRecord) -> int:
    order.reprint_count = order.reprint_count + 1
    order.save(update_fields=["reprint_count"])
    return order.reprint_count
