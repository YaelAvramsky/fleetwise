"""``compute`` directly: stored states the write paths now refuse (a
defensive path that must ask again, never crash on a budget lookup), and a
catalogue the supplied data never produces (A14/X21)."""

from __future__ import annotations

import dataclasses
from decimal import Decimal

from app.api.compute import compute
from app.api.state_schemas import (
    AlternativeChoice,
    ConversationState,
    CurrentCatalogueCar,
    ProfileState,
)
from app.app_data import AppData
from app.domain import explain_he

E001_PROFILE = ProfileState(
    group="ג",
    occupation="מנהל/ת מוצר",
    base_salary=Decimal(18500),
    commissions=Decimal(0),
    bonus=Decimal(0),
    pension_rate_percent=Decimal(6),
    study_fund_rate_percent=Decimal("2.5"),
    credit_points=Decimal("2.75"),
    children_up_to_max_age=2,
)


def test_a_stored_group_outside_the_rules_is_asked_again(app_data: AppData) -> None:
    state = ConversationState(
        profile=ProfileState(
            group="קבוצה ג",
            occupation="מנהל/ת מוצר",
            base_salary=Decimal(18500),
            commissions=Decimal(0),
            bonus=Decimal(0),
            pension_rate_percent=Decimal(6),
            study_fund_rate_percent=Decimal("2.5"),
            credit_points=Decimal("2.75"),
            children_up_to_max_age=5,
        ),
        current=CurrentCatalogueCar(
            car_id="CAR-19", confirmed_reg_year="2025", participation=Decimal(500)
        ),
    )
    result = compute(state, app_data)
    assert result.missing == ["group"]
    assert result.comparison is None
    assert result.group_budget is None


def test_a_regular_car_above_its_budget_is_refused_with_its_reason_x21(
    app_data: AppData,
) -> None:
    over_budget = dataclasses.replace(
        app_data,
        catalogue=[
            dataclasses.replace(car, company_cost=app_data.rules.budgets["ג"] + 1)
            if car.id == "CAR-10"
            else car
            for car in app_data.catalogue
        ],
    )
    state = ConversationState(
        profile=E001_PROFILE,
        current=CurrentCatalogueCar(
            car_id="CAR-09", confirmed_reg_year="2025", participation=Decimal(300)
        ),
        alternatives=[AlternativeChoice(choice="CAR-10")],
    )
    (alt,) = compute(state, over_budget).alternatives
    assert (alt.status, alt.eligible, alt.net_display) == ("ineligible", False, None)
    assert alt.reason == explain_he.CAR_OVER_BUDGET
    assert compute(state, app_data).alternatives[0].net_display == 11693
