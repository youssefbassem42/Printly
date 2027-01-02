"""URL routes for the stage-5 operator screens."""

from __future__ import annotations

from django.contrib.auth.views import LoginView, LogoutView
from django.urls import path
from django.urls.resolvers import URLPattern

from shop.interface import views

app_name = "shop"

urlpatterns: list[URLPattern] = [
    path("login/", LoginView.as_view(template_name="shop/login.html"), name="login"),
    path("logout/", LogoutView.as_view(), name="logout"),
    path("", views.new_order, name="new_order"),
    path("orders/new/customer/", views.customer, name="customer"),
    path("orders/new/template/", views.select_template, name="select_template"),
    path("orders/new/card-data/", views.card_data, name="card_data"),
    path("orders/new/design-upload/", views.upload_design, name="design_upload"),
    path("orders/new/confirm/", views.confirm, name="confirm"),
    path("orders/new/quantity-paper/", views.quantity_paper, name="quantity_paper"),
    path("orders/<int:order_id>/price/", views.price, name="price"),
    path(
        "orders/<int:order_id>/price/payment/",
        views.record_payment,
        name="record_payment",
    ),
    path(
        "orders/<int:order_id>/price/preview/",
        views.start_preview,
        name="start_preview",
    ),
    path("orders/<int:order_id>/preview/", views.preview, name="preview"),
    path(
        "orders/<int:order_id>/preview/approve/",
        views.approve_preview,
        name="approve_preview",
    ),
    path(
        "orders/<int:order_id>/preview/revise/",
        views.revise_preview,
        name="revise_preview",
    ),
    path("orders/<int:order_id>/print/", views.print_screen, name="print_screen"),
    path(
        "orders/<int:order_id>/print/file/",
        views.download_print_file,
        name="print_file",
    ),
    path(
        "orders/<int:order_id>/print/default/",
        views.send_to_printer,
        name="print_to_printer",
    ),
    path("orders/<int:order_id>/print/ready/", views.mark_ready, name="mark_ready"),
    path("orders/<int:order_id>/ready/", views.ready, name="ready"),
    path(
        "orders/<int:order_id>/ready/delivered/",
        views.mark_delivered,
        name="mark_delivered",
    ),
    path("orders/<int:order_id>/invoice.pdf", views.invoice_pdf, name="invoice"),
    path("board/", views.board, name="board"),
    path("settings/", views.settings_page, name="settings"),
    path(
        "settings/cards-per-sheet/",
        views.settings_cards_per_sheet,
        name="settings_cards_per_sheet",
    ),
    path(
        "settings/price-example/",
        views.settings_price_example,
        name="settings_price_example",
    ),
    path("services/single/", views.service_single, name="service_single"),
    path("services/multi/", views.service_multi, name="service_multi"),
    path("services/confirm/", views.service_confirm, name="service_confirm"),
    path("services/print/<path:path>/", views.service_print_file, name="service_print_file"),
]
