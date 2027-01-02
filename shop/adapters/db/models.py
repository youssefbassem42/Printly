"""Database models.

All models inherit BaseModel. Domain code never imports this module.
The model stores; the use case decides; the domain computes.
"""

from __future__ import annotations

from datetime import datetime
from typing import ClassVar

from django.db import models, transaction
from django.utils import timezone

from shop.domain.order_status import TRANSITIONS, IllegalTransition, can_transition

__all__ = [
    "TRANSITIONS",
    "Approval",
    "BaseModel",
    "CardSize",
    "CardType",
    "Customer",
    "Design",
    "ExceptionEvent",
    "ImpositionRun",
    "Order",
    "OrderStatus",
    "OutboxMessage",
    "PaperType",
    "Payment",
    "PreviewVersion",
    "PriceRule",
    "ServiceRun",
    "SettingChange",
    "SheetSize",
    "ShopSettings",
    "StatusEvent",
    "Template",
]


class BaseModel(models.Model):  # type: ignore[misc]
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True
        ordering = ("-created_at",)


class CardType(models.TextChoices):  # type: ignore[misc]
    WEDDING = "wedding", "Wedding"
    FUNERAL = "funeral", "Funeral"
    PERSONAL_CARD = "personal_card", "Personal card"
    DOCTOR_PRESCRIPTION = "doctor_prescription", "Doctor prescription"
    VISITING_CARD = "visiting_card", "Visiting card"
    SEBUA = "sebua", "Sebua"
    TEACHER_NOTES = "teacher_notes", "Teacher notes"


class SheetSize(BaseModel):
    width_mm = models.PositiveIntegerField()
    height_mm = models.PositiveIntegerField()
    is_active = models.BooleanField(default=True)


class CardSize(BaseModel):
    card_type = models.CharField(max_length=32, choices=CardType.choices)
    width_mm = models.PositiveIntegerField()
    height_mm = models.PositiveIntegerField()
    is_active = models.BooleanField(default=True)


class PaperType(BaseModel):
    name = models.CharField(max_length=120)
    price_per_sheet_piasters = models.PositiveIntegerField()
    stock_sheets = models.PositiveIntegerField(null=True, blank=True)
    low_stock_threshold_sheets = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)


class PriceRule(BaseModel):
    margin_percent = models.PositiveIntegerField(default=0)
    rounding_step_piasters = models.PositiveIntegerField(default=500)
    minimum_price_piasters = models.PositiveIntegerField(default=0)
    deposit_percent = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)


class Customer(BaseModel):
    name = models.CharField(max_length=200)
    phone = models.CharField(max_length=32)


class Template(BaseModel):
    card_type = models.CharField(max_length=32, choices=CardType.choices)
    name = models.CharField(max_length=120)
    design_file = models.CharField(max_length=512)
    is_active = models.BooleanField(default=True)


class TemplateField(BaseModel):
    class FieldType(models.TextChoices):
        TEXT = "text", "نص"
        DATE = "date", "تاريخ"
        PHONE = "phone", "هاتف"

    class Alignment(models.TextChoices):
        RIGHT = "right", "يمين"
        CENTER = "center", "وسط"
        LEFT = "left", "يسار"

    template = models.ForeignKey(
        Template, on_delete=models.CASCADE, related_name="fields"
    )
    name = models.CharField(max_length=64)
    label = models.CharField(max_length=120)
    field_type = models.CharField(max_length=16, choices=FieldType.choices, default=FieldType.TEXT)
    required = models.BooleanField(default=True)
    position_x_mm = models.PositiveIntegerField(null=True, blank=True)
    position_y_mm = models.PositiveIntegerField(null=True, blank=True)
    font_size_pt = models.PositiveIntegerField(default=18)
    alignment = models.CharField(max_length=16, choices=Alignment.choices, default=Alignment.RIGHT)
    phrase_text = models.CharField(max_length=255, blank=True, default="")
    religion_value = models.CharField(max_length=32, blank=True, default="")

    class Meta:
        ordering = ("pk",)


class Design(BaseModel):
    order = models.ForeignKey("Order", on_delete=models.CASCADE, related_name="designs")
    template = models.ForeignKey(
        Template, on_delete=models.SET_NULL, null=True, blank=True, related_name="designs"
    )
    file = models.CharField(max_length=512)
    width_mm = models.PositiveIntegerField()
    height_mm = models.PositiveIntegerField()
    bleed_mm = models.PositiveIntegerField(default=0)
    rotation_allowed = models.BooleanField(default=True)


class Order(BaseModel):
    class Status(models.TextChoices):  # type: ignore[misc]
        DRAFT = "draft", "Draft"
        PREVIEW = "preview", "Preview"
        REVISION = "revision", "Revision"
        APPROVED = "approved", "Approved"
        IN_PRODUCTION = "in_production", "In production"
        READY = "ready", "Ready"
        DELIVERED = "delivered", "Delivered"
        CANCELED = "canceled", "Canceled"

    customer = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name="orders")
    card_type = models.CharField(max_length=32, choices=CardType.choices)
    religion = models.CharField(max_length=32, blank=True, default="")
    quantity_cards = models.PositiveIntegerField()
    paper_type = models.ForeignKey(PaperType, on_delete=models.PROTECT, related_name="orders")
    status = models.CharField(max_length=32, choices=Status.choices, default=Status.DRAFT)
    total_piasters = models.PositiveIntegerField(null=True, blank=True)
    deposit_required_piasters = models.PositiveIntegerField(null=True, blank=True)
    deposit_percent_override = models.PositiveSmallIntegerField(null=True, blank=True)
    sheet_count = models.PositiveIntegerField(null=True, blank=True)
    paper_price_snapshot = models.PositiveIntegerField(null=True, blank=True)
    margin_snapshot = models.PositiveIntegerField(null=True, blank=True)
    price_rule = models.ForeignKey(
        PriceRule, on_delete=models.PROTECT, null=True, blank=True, related_name="orders"
    )
    priced_at = models.DateTimeField(null=True, blank=True)
    reprint_count = models.PositiveIntegerField(default=0)
    design_fee_piasters = models.PositiveIntegerField(default=0)

    def set_status(
        self,
        to_status: str,
        *,
        actor: str,
        reason: str = "",
        at: datetime | None = None,
    ) -> StatusEvent:
        if not can_transition(self.status, to_status, actor):
            raise IllegalTransition(
                f"order {self.pk}: {self.status} -> {to_status} by {actor} is not allowed"
            )
        from_status = self.status
        timestamp = at if at is not None else timezone.now()
        with transaction.atomic():
            self.status = to_status
            self.save(update_fields=["status", "updated_at"])
            event: StatusEvent = StatusEvent.objects.create(
                order=self,
                from_status=from_status,
                to_status=to_status,
                at=timestamp,
                by=actor,
                reason=reason,
            )
            return event


OrderStatus = Order.Status


class PreviewVersion(BaseModel):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="preview_versions")
    version_no = models.PositiveIntegerField()
    design = models.ForeignKey(Design, on_delete=models.PROTECT, related_name="preview_versions")
    note = models.TextField(blank=True, default="")

    class Meta:
        ordering = ("-created_at",)
        constraints: ClassVar[list[object]] = [
            models.UniqueConstraint(
                fields=("order", "version_no"), name="unique_preview_version_per_order"
            )
        ]


class Approval(BaseModel):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="approvals")
    preview_version = models.ForeignKey(
        PreviewVersion, on_delete=models.PROTECT, related_name="approvals"
    )
    approved_by = models.CharField(max_length=120)
    approved_at = models.DateTimeField()
    channel = models.CharField(max_length=32)


class ImpositionRun(BaseModel):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="imposition_runs")
    request_json = models.JSONField()
    result_json = models.JSONField()
    sheet_count = models.PositiveIntegerField()
    copy_count = models.PositiveIntegerField(default=1)
    is_current = models.BooleanField(default=True)
    algorithm_version = models.CharField(max_length=32)
    print_file_path = models.CharField(max_length=512, blank=True, default="")


class Payment(BaseModel):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="payments")
    kind = models.CharField(max_length=32)
    amount_piasters = models.PositiveIntegerField()
    paid_at = models.DateTimeField()
    recorded_by = models.CharField(max_length=120)


class StatusEvent(BaseModel):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="status_events")
    from_status = models.CharField(max_length=32)
    to_status = models.CharField(max_length=32)
    at = models.DateTimeField()
    by = models.CharField(max_length=32)
    reason = models.TextField(blank=True, default="")


class ExceptionEvent(BaseModel):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="exception_events")
    kind = models.CharField(max_length=64)
    payload_json = models.JSONField(default=dict)
    resolved_at = models.DateTimeField(null=True, blank=True)


class OutboxMessage(BaseModel):
    channel = models.CharField(max_length=64)
    payload_json = models.JSONField(default=dict)
    dedupe_key = models.CharField(max_length=128, unique=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    attempts = models.PositiveIntegerField(default=0)


def _default_margins() -> dict[str, int]:
    return {"top_mm": 6, "right_mm": 6, "bottom_mm": 6, "left_mm": 6}


class ShopSettings(BaseModel):
    shop_name = models.CharField(max_length=200, default="المطبعة")
    shop_phone = models.CharField(max_length=32, blank=True, default="")
    shop_address = models.CharField(max_length=255, blank=True, default="")
    gap_mm = models.PositiveIntegerField(default=3)
    margins = models.JSONField(default=_default_margins)
    service_margin_mm = models.PositiveIntegerField(default=4)
    service_gap_mm = models.PositiveIntegerField(default=2)
    max_copies = models.PositiveIntegerField(default=5000)
    max_images = models.PositiveIntegerField(default=300)
    max_sheets = models.PositiveIntegerField(default=500)
    max_quantity_cards = models.PositiveIntegerField(default=5000)
    default_price_rule = models.ForeignKey(
        PriceRule, on_delete=models.SET_NULL, null=True, blank=True, related_name="shop_settings"
    )

    class Meta:
        ordering = ("-created_at",)
        constraints: ClassVar[list[object]] = [
            models.CheckConstraint(condition=models.Q(pk=1), name="shop_settings_singleton")
        ]


class SettingChange(BaseModel):
    changed_at = models.DateTimeField(default=timezone.now)
    changed_by = models.CharField(max_length=150)
    section = models.CharField(max_length=32)
    entity_type = models.CharField(max_length=32)
    entity_id = models.PositiveIntegerField(null=True, blank=True)
    field_key = models.CharField(max_length=64)
    old_value = models.TextField(blank=True, default="")
    new_value = models.TextField(blank=True, default="")

    class Meta:
        ordering = ("-changed_at", "-pk")


class ServiceRun(BaseModel):
    class ServiceType(models.TextChoices):
        SINGLE_IMAGE = "single_image", "رص صورة واحدة"
        MULTI_IMAGE = "multi_image", "رص صور"

    user = models.CharField(max_length=120)
    service_type = models.CharField(max_length=32, choices=ServiceType.choices)
    image_count = models.PositiveIntegerField()
    width_cm = models.PositiveIntegerField()
    height_cm = models.PositiveIntegerField()
    margin_top_mm = models.FloatField(default=4)
    margin_right_mm = models.FloatField(default=4)
    margin_bottom_mm = models.FloatField(default=4)
    margin_left_mm = models.FloatField(default=4)
    gap_mm = models.FloatField(default=2)
    sheet_count = models.PositiveIntegerField()
    paper_type = models.ForeignKey(PaperType, on_delete=models.PROTECT, related_name="service_runs")
    total_piasters = models.PositiveIntegerField()
    deposit_piasters = models.PositiveIntegerField()
    file_path = models.CharField(max_length=512)

    class Meta:
        ordering = ("-created_at",)
