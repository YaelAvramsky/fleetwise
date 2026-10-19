"""Pure domain models. One ``Scenario`` union covers today and every
alternative (BR-15), so the same ``scenario_net()`` computes both.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

ParticipationSource = Literal["employee", "catalogue_default", "rep_answer"]


@dataclass(frozen=True, slots=True)
class EmployeeProfile:
    """Everything ``net_calc.scenario_net`` needs about the employee,
    independent of any car scenario. Percentages are already fractions (for
    example ``Decimal('0.06')`` for 6%) - see ``money.percent_to_decimal``."""

    group: str
    occupation: str
    base_salary: Decimal
    commissions: Decimal
    bonus: Decimal
    pension_rate: Decimal
    study_fund_rate: Decimal
    credit_points: Decimal
    children_up_to_max_age: int

    @property
    def gross(self) -> Decimal:
        return self.base_salary + self.commissions + self.bonus


@dataclass(frozen=True, slots=True)
class CarScenario:
    """A company car, current or an alternative (BR-15). ``monthly_cost`` is
    the catalogue company cost, used for the family-track gap (BR-05) and for
    display against the group budget; it is ``None`` for a non-catalogue
    current car, where only the CSV-resolved value of use and drive code are
    known."""

    label: str
    value_of_use: Decimal
    drive_code: str
    participation: Decimal
    participation_source: ParticipationSource
    is_family_car: bool = False
    monthly_cost: Decimal | None = None
    car_id: str | None = None


@dataclass(frozen=True, slots=True)
class WaiverScenario:
    label: str
    maintenance: Decimal


@dataclass(frozen=True, slots=True)
class NoCarScenario:
    label: str = "ללא רכב"


Scenario = CarScenario | WaiverScenario | NoCarScenario


@dataclass(frozen=True, slots=True)
class NetBreakdown:
    """Every term of §4.3, for today or for one alternative (CALC-12)."""

    gross: Decimal
    value_of_use: Decimal
    maintenance: Decimal
    electric_gross: Decimal
    taxable: Decimal
    tax_raw: Decimal
    credits: Decimal
    income_tax: Decimal
    national_insurance: Decimal
    health: Decimal
    pension: Decimal
    study_fund: Decimal
    participation: Decimal
    family_share: Decimal
    net: Decimal
