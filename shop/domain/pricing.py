"""Pricing domain for contract pricing-v1.

Pure domain code: integer piasters, no I/O, no float on the money path.
"""

from dataclasses import dataclass
from typing import Protocol


class OrderFacts(Protocol):
    @property
    def design_fee_piasters(self) -> int: ...


class PriceRule(Protocol):
    @property
    def margin_percent(self) -> int: ...

    @property
    def rounding_step_piasters(self) -> int: ...

    @property
    def minimum_price_piasters(self) -> int: ...

    @property
    def deposit_percent(self) -> int: ...


@dataclass(frozen=True)
class PriceQuote:
    total_piasters: int
    deposit_piasters: int
    balance_piasters: int
    paper_cost_piasters: int


class NoCurrentImposition(Exception):
    """Pricing needs a positive sheet_count from a current imposition run."""


def ceil_to(value: int, step: int) -> int:
    if step <= 0:
        raise ValueError("step must be positive")
    return -(-value // step) * step


def _ceil_divide(numerator: int, denominator: int) -> int:
    if denominator <= 0:
        raise ValueError("denominator must be positive")
    return -(-numerator // denominator)


def price_order(
    order_facts: OrderFacts,
    rule: PriceRule,
    paper_price_piasters: int,
    sheet_count: int,
) -> PriceQuote:
    if sheet_count <= 0:
        raise NoCurrentImposition("P-10: there is no positive current sheet count")
    if paper_price_piasters < 0 or order_facts.design_fee_piasters < 0:
        raise ValueError("money inputs must not be negative")
    if rule.margin_percent < 0 or rule.rounding_step_piasters <= 0:
        raise ValueError("invalid pricing rule")
    if rule.minimum_price_piasters < 0 or rule.deposit_percent < 0:
        raise ValueError("invalid pricing rule")
    if rule.deposit_percent > 100:
        raise ValueError("deposit percent must not exceed 100")

    paper_cost_piasters = sheet_count * paper_price_piasters
    base_piasters = _ceil_divide(paper_cost_piasters * (100 + rule.margin_percent), 100)
    rounded_piasters = ceil_to(base_piasters, rule.rounding_step_piasters)
    total_piasters = (
        max(rounded_piasters, rule.minimum_price_piasters) + order_facts.design_fee_piasters
    )
    deposit_base_piasters = _ceil_divide(total_piasters * rule.deposit_percent, 100)
    deposit_piasters = ceil_to(deposit_base_piasters, rule.rounding_step_piasters)
    balance_piasters = total_piasters - deposit_piasters
    return PriceQuote(
        total_piasters=total_piasters,
        deposit_piasters=deposit_piasters,
        balance_piasters=balance_piasters,
        paper_cost_piasters=paper_cost_piasters,
    )
