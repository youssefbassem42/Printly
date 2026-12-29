from dataclasses import dataclass

import pytest

from shop.domain.pricing import NoCurrentImposition, PriceQuote, ceil_to, price_order


@dataclass(frozen=True)
class Facts:
    design_fee_piasters: int = 0


@dataclass(frozen=True)
class Rule:
    margin_percent: int = 0
    rounding_step_piasters: int = 500
    minimum_price_piasters: int = 0
    deposit_percent: int = 0


def test_p2_worked_example_equation() -> None:
    quote = price_order(
        order_facts=Facts(design_fee_piasters=200),
        rule=Rule(
            margin_percent=40,
            rounding_step_piasters=100,
            minimum_price_piasters=0,
            deposit_percent=50,
        ),
        paper_price_piasters=1500,
        sheet_count=3,
    )
    assert quote == PriceQuote(
        total_piasters=6500,
        deposit_piasters=3300,
        balance_piasters=3200,
        paper_cost_piasters=4500,
    )


def test_p3_margin_is_on_cost_not_on_price() -> None:
    quote = price_order(
        order_facts=Facts(),
        rule=Rule(margin_percent=40, rounding_step_piasters=100),
        paper_price_piasters=1500,
        sheet_count=1,
    )
    assert quote.total_piasters == 2100
    assert quote.total_piasters != 2500


def test_p5_rounding_step_rounds_up() -> None:
    quote = price_order(
        order_facts=Facts(),
        rule=Rule(margin_percent=0, rounding_step_piasters=500),
        paper_price_piasters=1200,
        sheet_count=1,
    )
    assert quote.paper_cost_piasters == 1200
    assert quote.total_piasters == 1500


def test_p6_minimum_price_applies_after_rounding() -> None:
    quote = price_order(
        order_facts=Facts(design_fee_piasters=250),
        rule=Rule(
            margin_percent=0,
            rounding_step_piasters=500,
            minimum_price_piasters=600,
        ),
        paper_price_piasters=100,
        sheet_count=1,
    )
    assert quote.total_piasters == 850


def test_p4_zero_deposit_is_allowed() -> None:
    quote = price_order(
        order_facts=Facts(),
        rule=Rule(margin_percent=40, rounding_step_piasters=100, deposit_percent=0),
        paper_price_piasters=1500,
        sheet_count=1,
    )
    assert quote.total_piasters == 2100
    assert quote.deposit_piasters == 0
    assert quote.balance_piasters == 2100


def test_deposit_rounds_up_to_rule_step() -> None:
    quote = price_order(
        order_facts=Facts(),
        rule=Rule(margin_percent=40, rounding_step_piasters=100, deposit_percent=50),
        paper_price_piasters=1500,
        sheet_count=1,
    )
    assert quote.total_piasters == 2100
    assert quote.deposit_piasters == 1100
    assert quote.balance_piasters == 1000


def test_deposit_rounding_uses_non_500_step() -> None:
    quote = price_order(
        order_facts=Facts(),
        rule=Rule(margin_percent=0, rounding_step_piasters=300, deposit_percent=50),
        paper_price_piasters=1500,
        sheet_count=1,
    )
    assert quote.total_piasters == 1500
    assert quote.deposit_piasters == 900
    assert quote.balance_piasters == 600


def test_total_equals_deposit_plus_balance() -> None:
    quote = price_order(
        order_facts=Facts(design_fee_piasters=333),
        rule=Rule(
            margin_percent=27,
            rounding_step_piasters=500,
            minimum_price_piasters=1000,
            deposit_percent=33,
        ),
        paper_price_piasters=1234,
        sheet_count=2,
    )
    assert quote.total_piasters == quote.deposit_piasters + quote.balance_piasters


@pytest.mark.parametrize(
    ("value", "step", "expected"),
    [
        (0, 500, 0),
        (1, 500, 500),
        (500, 500, 500),
        (501, 500, 1000),
        (1234, 100, 1300),
    ],
)
def test_ceil_to_is_integer_ceiling(value: int, step: int, expected: int) -> None:
    assert ceil_to(value, step) == expected


def test_ceil_to_rejects_non_positive_step() -> None:
    with pytest.raises(ValueError):
        ceil_to(100, 0)


@pytest.mark.parametrize("sheet_count", [0, -1])
def test_p10_no_sheet_count_raises_no_current_imposition(sheet_count: int) -> None:
    with pytest.raises(NoCurrentImposition):
        price_order(
            order_facts=Facts(),
            rule=Rule(margin_percent=40, rounding_step_piasters=500),
            paper_price_piasters=1500,
            sheet_count=sheet_count,
        )
