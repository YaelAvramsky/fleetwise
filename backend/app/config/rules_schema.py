"""Pydantic schema for config/rules.json (DATA-09).

A pilot swaps this file, not code: every business amount the engine needs
(budgets, the electric bonus, family-track thresholds, tax brackets, NI/health
rates, pension-credit parameters) lives here. The schema validates structure
and internal consistency so a malformed or incomplete config fails at startup
rather than producing a wrong number silently.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, model_validator


class ElectricConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    netBonus: int
    method: Literal["gross_up", "gross"]
    eligibleDriveCodes: list[str]
    note: str = ""


class FamilyTrackConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    minChildren: int
    childMaxAge: int
    cars: list[str]
    priceSource: Literal["catalogue"]
    gapSplitEmployee: float
    note: str = ""


class WaiverConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    allowedBy: Literal["occupation"]
    maintenanceIsTaxable: bool
    maintenanceIsPensionable: bool


class TwoTierRateConfig(BaseModel):
    """Shape shared by nationalInsurance and health: a threshold, a ceiling,
    and a rate below/above the threshold (up to the ceiling)."""

    model_config = ConfigDict(extra="forbid")

    threshold: int
    ceiling: int
    lowRate: float
    highRate: float


class PensionCreditConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rate: float
    maxContributionRate: float
    incomeCeiling: int
    note: str = ""


class ParticipationConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    treatment: Literal["net_deduction"]
    reducesValueOfUse: bool
    note: str = ""


class RoundingConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    during: Literal["none"]
    display: Literal["shekel"]
    note: str = ""


class NetMethodConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    basis: Literal["monthly"]
    taxYear: int
    creditPointValue: int
    brackets: list[tuple[int | None, float]]
    nationalInsurance: TwoTierRateConfig
    health: TwoTierRateConfig
    pensionCredit: PensionCreditConfig
    contributionsBase: Literal["gross"]
    contributionsNote: str = ""
    participation: ParticipationConfig
    rounding: RoundingConfig
    note: str = ""

    @model_validator(mode="after")
    def _brackets_are_well_formed(self) -> NetMethodConfig:
        if not self.brackets:
            raise ValueError("netMethod.brackets must not be empty")

        thresholds = [b[0] for b in self.brackets]
        if any(t is None for t in thresholds[:-1]):
            raise ValueError("Only the last tax bracket may have an open-ended (null) threshold")
        if thresholds[-1] is not None:
            raise ValueError("The last tax bracket must be open-ended (null threshold)")

        finite = [t for t in thresholds[:-1] if t is not None]
        if finite != sorted(finite) or len(finite) != len(set(finite)):
            raise ValueError("Tax bracket thresholds must be strictly ascending")

        rates = [b[1] for b in self.brackets]
        if rates != sorted(rates) or len(rates) != len(set(rates)):
            raise ValueError("Tax bracket rates must be strictly ascending")

        return self


class ValueOfUseConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source: str
    key: list[str]
    driveField: dict[str, str]
    taxYear: int


class CatalogueConfig(BaseModel):
    """A4: the catalogue has no vehicle-type code; it is supplied here because
    it is the same for all 20 catalogue cars (verified against the CSV)."""

    model_config = ConfigDict(extra="forbid")

    vehicleTypeCode: str


class RulesConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: str
    note: str = ""
    budgets: dict[str, int]
    groupOrder: list[str]
    chooseFrom: Literal["own_group_or_lower"]
    electric: ElectricConfig
    familyTrack: FamilyTrackConfig
    waiver: WaiverConfig
    unusedBudget: Literal["not_paid"]
    netMethod: NetMethodConfig
    valueOfUse: ValueOfUseConfig
    catalogue: CatalogueConfig

    @model_validator(mode="after")
    def _budgets_match_group_order(self) -> RulesConfig:
        missing = [g for g in self.groupOrder if g not in self.budgets]
        if missing:
            raise ValueError(f"Missing budget for group(s): {', '.join(missing)}")
        extra = [g for g in self.budgets if g not in self.groupOrder]
        if extra:
            raise ValueError(f"Budget defined for group(s) not in groupOrder: {', '.join(extra)}")
        return self

    @model_validator(mode="after")
    def _electric_drive_codes_are_known(self) -> RulesConfig:
        known = self.valueOfUse.driveField
        unknown = [c for c in self.electric.eligibleDriveCodes if c not in known]
        if unknown:
            raise ValueError(
                f"electric.eligibleDriveCodes references unknown drive code(s): {unknown}"
            )
        return self
