from shop.domain.order_status import (
    STATUSES,
    TRANSITIONS,
    OrderStatus,
    can_transition,
    next_statuses,
)


def test_s1_statuses_are_exactly_the_eight_contract_states() -> None:
    expected = {
        "draft",
        "preview",
        "revision",
        "approved",
        "in_production",
        "ready",
        "delivered",
        "canceled",
    }
    assert expected == STATUSES
    assert {status.value for status in OrderStatus} == STATUSES


def test_s2_every_allowed_transition_matches_contract_and_actor() -> None:
    expected = {
        ("draft", "preview"): (
            "operator",
            "data complete, customer confirmed name and date on screen, design file uploaded",
        ),
        ("preview", "revision"): ("operator", "a written note on the version"),
        ("revision", "preview"): ("operator", "a new preview version with a new number"),
        ("preview", "approved"): ("customer", "an approval recorded on the current version"),
        ("approved", "in_production"): (
            "system",
            "the print file generated from that same approved version. No deposit condition (C0)",
        ),
        ("in_production", "ready"): ("operator", "printing finished"),
        ("ready", "delivered"): ("operator", "the balance collected or recorded as a debt"),
        ("draft", "canceled"): ("owner", "a written reason"),
        ("preview", "canceled"): ("owner", "a written reason"),
        ("revision", "canceled"): ("owner", "a written reason"),
        ("approved", "canceled"): ("owner", "a written reason"),
        ("in_production", "canceled"): ("owner", "a written reason"),
        ("ready", "canceled"): ("owner", "a written reason"),
    }
    assert set(TRANSITIONS) == set(expected)
    for transition, actor_and_condition in expected.items():
        assert TRANSITIONS[transition] == actor_and_condition
        assert can_transition(transition[0], transition[1], actor_and_condition[0])


def test_s2_wrong_actor_and_illegal_transitions_are_refused() -> None:
    assert not can_transition(OrderStatus.DRAFT, OrderStatus.PREVIEW, "customer")
    assert not can_transition(OrderStatus.READY, OrderStatus.DRAFT, "operator")
    assert not can_transition(OrderStatus.DELIVERED, OrderStatus.CANCELED, "owner")
    assert not can_transition(OrderStatus.CANCELED, OrderStatus.PREVIEW, "operator")
    assert not can_transition("unknown", OrderStatus.PREVIEW, "operator")


def test_s2_no_deposit_gate_on_approved_to_in_production() -> None:
    actor, condition = TRANSITIONS[(OrderStatus.APPROVED, OrderStatus.IN_PRODUCTION)]
    assert actor == "system"
    assert "No deposit condition" in condition


def test_next_statuses_returns_allowed_targets() -> None:
    assert next_statuses(OrderStatus.DRAFT) == {"preview", "canceled"}
    assert next_statuses(OrderStatus.PREVIEW) == {"revision", "approved", "canceled"}
    assert next_statuses(OrderStatus.REVISION) == {"preview", "canceled"}
    assert next_statuses(OrderStatus.APPROVED) == {"in_production", "canceled"}
    assert next_statuses(OrderStatus.IN_PRODUCTION) == {"ready", "canceled"}
    assert next_statuses(OrderStatus.READY) == {"delivered", "canceled"}
    assert next_statuses(OrderStatus.DELIVERED) == set()
    assert next_statuses(OrderStatus.CANCELED) == set()
