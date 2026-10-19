"""DATA-13: the 6 sample employees from the Excel sheets ``עובדים לדוגמה`` and
``חישובים``, as engine test fixtures. The Excel also carries a fictional
national-ID-style employee number per row for the Q2 rep-contact flow; that
column is not reproduced here since the engine never reads it.

Scenario numbers (value of use, participation, drive code) are taken from the
catalogue (CAR-01..CAR-20, see ``app/data/catalogue.py``), cross-checked
against the Tax Authority CSV at Phase 2. Expected net/tax/NI+health/electric
figures are copied verbatim from the ``חישובים`` sheet (PLAN.md §10).
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from app.domain.models import CarScenario, EmployeeProfile, Scenario, WaiverScenario
from app.domain.money import percent_to_decimal


@dataclass(frozen=True, slots=True)
class GoldenCase:
    id: str
    name: str
    profile: EmployeeProfile
    today: Scenario
    alternative: Scenario
    net_today_display: int
    net_alt_display: int
    diff_display: int
    tax_today: int
    tax_alt: int
    ni_health_today: int
    ni_health_alt: int
    electric_gross_display: int
    family_share_display: int


def _profile(
    *,
    group: str,
    occupation: str,
    base_salary: int,
    commissions: int,
    bonus: int,
    pension_percent: str,
    study_fund_percent: str,
    credit_points: str,
    children: int,
) -> EmployeeProfile:
    return EmployeeProfile(
        group=group,
        occupation=occupation,
        base_salary=Decimal(base_salary),
        commissions=Decimal(commissions),
        bonus=Decimal(bonus),
        pension_rate=percent_to_decimal(Decimal(pension_percent)),
        study_fund_rate=percent_to_decimal(Decimal(study_fund_percent)),
        credit_points=Decimal(credit_points),
        children_up_to_max_age=children,
    )


GOLDEN_CASES: list[GoldenCase] = [
    GoldenCase(
        id="E-001",
        name="נועה לוי",
        profile=_profile(
            group="ג",
            occupation="מנהל/ת מוצר",
            base_salary=18500,
            commissions=0,
            bonus=0,
            pension_percent="6",
            study_fund_percent="2.5",
            credit_points="2.75",
            children=2,
        ),
        today=CarScenario(
            label="COROLLA CROSS (2025)",
            value_of_use=Decimal(4070),
            drive_code="1",
            participation=Decimal(300),
            participation_source="employee",
            car_id="CAR-09",
        ),
        alternative=CarScenario(
            label="ATTO 3 (2025)",
            value_of_use=Decimal(3130),
            drive_code="3",
            participation=Decimal(300),
            participation_source="catalogue_default",
            car_id="CAR-10",
        ),
        net_today_display=11032,
        net_alt_display=11693,
        diff_display=661,
        tax_today=3443,
        tax_alt=3283,
        ni_health_today=2153,
        ni_health_alt=2092,
        electric_gross_display=440,
        family_share_display=0,
    ),
    GoldenCase(
        id="E-002",
        name="דוד כהן",
        profile=_profile(
            group="ב",
            occupation="נציג/ת מכירות שטח",
            base_salary=9800,
            commissions=2400,
            bonus=0,
            pension_percent="6",
            study_fund_percent="0",
            credit_points="2.25",
            children=5,
        ),
        today=CarScenario(
            label="NIRO (2025)",
            value_of_use=Decimal(2950),
            drive_code="1",
            participation=Decimal(250),
            participation_source="employee",
            car_id="CAR-05",
        ),
        alternative=CarScenario(
            label="CARNIVAL (2025)",
            value_of_use=Decimal(8120),
            drive_code="0",
            participation=Decimal(500),
            participation_source="catalogue_default",
            is_family_car=True,
            monthly_cost=Decimal(6000),
            car_id="CAR-19",
        ),
        net_today_display=8600,
        net_alt_display=5078,
        diff_display=-3522,
        tax_today=1369,
        tax_alt=2861,
        ni_health_today=1250,
        ni_health_alt=1879,
        electric_gross_display=0,
        family_share_display=1150,
    ),
    GoldenCase(
        id="E-003",
        name="רחל פרידמן",
        profile=_profile(
            group="ב",
            occupation="מפתח/ת תוכנה",
            base_salary=21000,
            commissions=0,
            bonus=0,
            pension_percent="6.5",
            study_fund_percent="2.5",
            credit_points="2.75",
            children=0,
        ),
        today=WaiverScenario(
            label="ויתור - אחזקת רכב 1,500 ₪",
            maintenance=Decimal(1500),
        ),
        alternative=CarScenario(
            label="MG4 (2025)",
            value_of_use=Decimal(2430),
            drive_code="3",
            participation=Decimal(250),
            participation_source="catalogue_default",
            car_id="CAR-06",
        ),
        net_today_display=15047,
        net_alt_display=13109,
        diff_display=-1938,
        tax_today=3419,
        tax_alt=3910,
        ni_health_today=2144,
        ni_health_alt=2315,
        electric_gross_display=473,
        family_share_display=0,
    ),
    GoldenCase(
        id="E-004",
        name="יוסי מזרחי",
        profile=_profile(
            group="ג",
            occupation="מנהל/ת אזור מכירות",
            base_salary=16000,
            commissions=3000,
            bonus=0,
            pension_percent="6",
            study_fund_percent="2.5",
            credit_points="2.25",
            children=3,
        ),
        today=CarScenario(
            label="TUCSON (2025)",
            value_of_use=Decimal(4790),
            drive_code="0",
            participation=Decimal(400),
            participation_source="employee",
            car_id="CAR-12",
        ),
        alternative=CarScenario(
            label="EV3 (2025)",
            value_of_use=Decimal(2930),
            drive_code="3",
            participation=Decimal(300),
            participation_source="catalogue_default",
            car_id="CAR-11",
        ),
        net_today_display=10693,
        net_alt_display=11900,
        diff_display=1207,
        tax_today=3991,
        tax_alt=3497,
        ni_health_today=2301,
        ni_health_alt=2128,
        electric_gross_display=440,
        family_share_display=0,
    ),
    GoldenCase(
        id="E-005",
        name="מיכל אברהם",
        profile=_profile(
            group="ג",
            occupation="מנהל/ת פיתוח",
            base_salary=27000,
            commissions=0,
            bonus=0,
            pension_percent="7",
            study_fund_percent="2.5",
            credit_points="2.75",
            children=1,
        ),
        today=CarScenario(
            label="MAZDA 3 (2025)",
            value_of_use=Decimal(4570),
            drive_code="0",
            participation=Decimal(350),
            participation_source="employee",
            car_id="CAR-13",
        ),
        alternative=WaiverScenario(
            label="ויתור - אחזקת רכב 2,000 ₪",
            maintenance=Decimal(2000),
        ),
        net_today_display=14244,
        net_alt_display=17806,
        diff_display=3562,
        tax_today=6593,
        tax_alt=5694,
        ni_health_today=3248,
        ni_health_alt=2935,
        electric_gross_display=0,
        family_share_display=0,
    ),
    GoldenCase(
        id="E-006",
        name="אלי שמעון",
        profile=_profile(
            group="ד",
            occupation="מנהל/ת מחלקה",
            base_salary=32000,
            commissions=0,
            bonus=2000,
            pension_percent="6",
            study_fund_percent="2.5",
            credit_points="2.25",
            children=4,
        ),
        today=CarScenario(
            label="OCTAVIA (2025)",
            value_of_use=Decimal(5150),
            drive_code="0",
            participation=Decimal(500),
            participation_source="employee",
            car_id="CAR-15",
        ),
        alternative=CarScenario(
            label="MODEL 3 (2025)",
            value_of_use=Decimal(4150),
            drive_code="3",
            participation=Decimal(500),
            participation_source="catalogue_default",
            car_id="CAR-14",
        ),
        net_today_display=17073,
        net_alt_display=17794,
        diff_display=721,
        tax_today=9367,
        tax_alt=9183,
        ni_health_today=4170,
        ni_health_alt=4106,
        electric_gross_display=473,
        family_share_display=0,
    ),
]
