# PLAN.md: Strauss Fleet Advisor (יועץ הרכב של שטראוס)

> **Status: Phase 0 complete — approved 2026-10-18.** The plan audit (H1, H2, M1–M4, L1–L4) is resolved, Q1–Q5 (§6.3) are answered, and the 2026-10-20 deadline assumption (§7.1) is confirmed. No application code has been written. **Phase 1 starts only after explicit approval.** Each later phase also needs explicit approval before it starts. The proposed defaults in §6.2 stand unless changed. §7.1's schedule gap (56 h estimated vs. ~28 h budgeted) stands as a confirmed risk (R13) — the Phase 1 gate is the first real pace check.

---

## 1. Project Overview and Objectives

**Problem.** Thousands of Strauss employees are entitled to a company car, and they keep asking the same question: *"What happens to my net salary if I switch car, go electric, take the large-family track, or give up the car?"* Today the answer takes three emails and two weeks.

**Objective.** Build a Hebrew (RTL) web app that answers this question in about a minute, with a comparison that is correct, explained and reproducible. It has four parts:

1. **Employee screen.** A chat that starts from salary, salary components and deductions, asks only for what is missing, lets the employee correct data, and shows a comparison table with a two-line plain-language explanation for each alternative.
2. **Agent with tools.** Value-of-use lookup, eligibility check, net calculation, and send-question-to-representative. The LLM orchestrates the conversation. It never computes numbers and never invents eligibility.
3. **Deterministic calculation engine and rules config.** Python code reads every amount and rule from config and data files, so the same inputs and rules always give the same output. A pilot swaps data, not code.
4. **Representative screen.** Lists open questions and takes answers. The employee's conversation then resumes from the same point. All state is persisted in PostgreSQL and survives a page refresh.

**Success definition.**
- All 6 sample employees reproduce the reference results from the `חישובים` sheet exactly after rounding to the shekel: 12 nets, 6 diffs, 12 tax figures, 12 NI+health figures, the electric gross figures and the family share.
- The full employee → representative → resume flow works end to end and survives a refresh.
- Every mandatory requirement in §3 passes its acceptance check.

---

## 2. Source-of-Truth Documents and Data Inventory

| # | File | What it holds | How it was inspected | Findings |
|---|---|---|---|---|
| S1 | `SPEC.md` | Authoritative requirements (Hebrew): challenge, rules table, components, steps, data sources, deliverables, tips, catalogue, occupations, 6 employees, reference narratives | Read in full (301 lines) | Primary source. Its sample script uses illustrative numbers (₪11,480 / ₪11,690 / +₪210) that match no sample employee, so they are **not** acceptance data. |
| S2 | `CLAUDE.md` | Stack (React+TS / FastAPI / PostgreSQL), architecture guidelines, CSV gotchas, net method summary, reference table | Read in full | Consistent with S1, S3 and S4. Requires updating with real commands once the stack exists. |
| S3 | `קובץ הכללים לדוגמה - תקציבים, מסלולים, שיטת הנטו (JSON).json` | Rules config `version: mock-2026-10-12`: budgets, groupOrder, chooseFrom, electric, familyTrack, waiver, unusedBudget, netMethod (brackets, NI, health, pension credit, contributionsBase, participation, rounding), valueOfUse (key, driveField) | Read in full (121 lines) | Missing keys the engine needs: the VoU tax year (2026), a vehicle-type code for catalogue cars, the "simple 250 gross" electric alternative that SPEC says is in the file, and the set of drive codes that count as electric. See §6. |
| S4 | `נתוני האתגר - ... (Excel).xlsx` | Sheets: `קרא אותי`, `כללים ונתונים`, `קטלוג רכבים` (A1:M21), `עיסוקים` (A1:E15), `עובדים לדוגמה` (A1:O7), `חישובים` (A1:P7) | Dumped every cell with openpyxl 3.1.5 (formulas mode) | **No formulas.** All values are hard-coded, so the calculation method was reverse-engineered and verified (§4.6). Codes are stored as text with leading zeros. Non-waivable occupations have `0` maintenance, which must be read as "not applicable", not as ₪0. `קרא אותי` calls the rules file `strauss-rules.json`, but the real filename is Hebrew, so the path must be configurable. Sample employees include fictitious ID numbers, which the app will never collect. |
| S5 | `מאגר שווי שימוש ברכב 2026 - ... (CSV, 77,988 רשומות).csv` | Tax Authority value-of-use DB | Fully parsed with Python `csv` | 19,653,228 bytes, **cp1255** (UTF-8 decode fails at byte 0), CRLF, 77,988 data rows + 1 header, every row has 19 columns, no empty cells after stripping. Tax year column = `2026` in every row. Registration years: 17 distinct values. Vehicle type code ∈ {`1` (72,728 rows), `2` (5,260)}. Drive column ∈ {0,1,2,3}. **The 5-field key (tax year, reg. year, type, manufacturer code, model code) is unique across all rows.** All 20 catalogue cars resolve to exactly one row with vehicle type `1`, and that row's value of use equals the catalogue value. `01014/00003/2025` returns two rows: type 1 = ATTO 3 (3,130) and type 2 = a different vehicle, which confirms that type is part of the key. |
| S6 | Existing code, manifests, tests | None | Directory listing | Greenfield. **The directory is not a git repository yet.** Tooling present: Python 3.11.9, Node 22.13.1, npm 10.9.2, Docker 28.1.1, git 2.49. No local PostgreSQL (`psql` is absent), so the DB runs in Docker. |

**Inspection limitations.** The public gov.il and btl.gov.il sources were not consulted, because SPEC and the rules JSON fully define the method being tested. The Excel workbook has no formulas, so the reference method could only be inferred and then verified numerically.

---

## 3. Requirements Traceability Matrix

Type: **M** = mandatory, **H** = hardening (required for professional quality, after the MVP works), **O** = optional enhancement.
Phase numbers refer to §7. "Ref" means the reference results in §10.

### 3.1 Data and configuration (DATA)

| ID | Requirement | Source | Type | Phase | Approach | Verification and acceptance |
|---|---|---|---|---|---|---|
| DATA-01 | Load the VoU CSV with cp1255 encoding | S1 "מקורות המידע", S2, S5 | M | 2 | Stream-decode cp1255 and parse with `csv`; the path comes from env | Unit test: loads 77,988 rows × 19 cols. A wrong encoding or column count makes startup fail with a clear error |
| DATA-02 | Strip padded fields and keep codes as zero-padded strings | S2, S5 | M | 2 | Strip every field; codes are typed `str` and validated with a regex `^\d+$` (length preserved) | Test: `"01014"` and `"00003"` stay strings and `int()` is never applied to codes |
| DATA-03 | Look up VoU by tax year + reg. year + vehicle type + manufacturer code + model code, never by name alone | S1 rules table, S3 `valueOfUse.key` | M | 2 | In-memory dict keyed by the 5-tuple and built at startup | Tests: ATTO 3 (type 1) = 3,130 and the type 2 row returns a different vehicle. An unknown key raises `VehicleNotFound` and never returns a default |
| DATA-04 | Decode drive codes as 0 petrol / 1 hybrid / 2 plug-in / 3 electric, from config and not from the CSV header | S1 l.67, S3 `driveField` | M | 2 | Map via `valueOfUse.driveField` | Test: MG4 → 3/electric, SPORTAGE HEV → 2/plug-in, NIRO → 1/hybrid |
| DATA-05 | Value of use is the last column, an integer ₪ amount | S2, S5 | M | 2 | Parse to `Decimal` | Test: all 20 catalogue values match |
| DATA-06 | Load the catalogue (20 cars: א–ד plus משפחתי) from the Excel sheet `קטלוג רכבים` | S1 §1, S4 | M | 2 | openpyxl loader into a typed `CatalogueCar` model; IDs CAR-01..CAR-20 | Test: 20 cars; groups 4/4/5/5 + 2 family; every field typed |
| DATA-07 | Cross-check every catalogue car against the CSV; the CSV is authoritative for VoU | S1 "לא מנחשים", S5 | M | 2 | On startup, resolve each car via the 5-key (type from config, §6 A4) and compare VoU | Test: all 20 match. A mismatched fixture stops startup with an error naming the car ID |
| DATA-08 | Load the 14 occupations: group, car mandatory, waiver allowed, maintenance | S1 §2, S4 | M | 2 | Typed loader; maintenance is `None` when waiver is not allowed | Test: 14 rows. The 4 field roles have no waiver. Amounts are 1200/1500/2000/2600/3000 |
| DATA-09 | Rules come from the JSON config, are schema-validated, and their version is recorded | S1 "כללי משחק… כהגדרות", S2, S3 | M | 2 | A pydantic `RulesConfig` model; `config/rules.json` = the supplied JSON plus approved additions (§6) | Test: an invalid config (missing budget, bad bracket order) fails fast. Every calculation result carries `rulesVersion` |
| DATA-10 | A pilot swaps data, not code: no business amounts hard-coded | S1 l.18, l.284; S2 | M | 2–3 | All file paths come from env; all amounts come from config or data | Test: an alternate config (for example, budget ג = 4,800) changes the output without code changes. Pytest `test_no_business_literals` parses every module in `domain/` with `ast` and fails on any numeric literal other than 0, 1 and 100 (100 converts percentages). It runs in every phase gate |
| DATA-11 | Identify the employee's current car by its official key, catalogue first, then the CSV (§4.1) | S1 script "תוצר, דגם, שנת רישום", rules table "שם מסחרי לבד לא מספיק"; S5 (verified: name + year 2025 gives 30 COROLLA CROSS rows, 6 MAZDA 3 rows that all share description `BP`, 4 TUCSON, 4 NIRO, 3 OCTAVIA) | M | 2, 5, 6 | `resolve_current_vehicle()` in `data/` runs the deterministic steps in §4.1: (1) a catalogue pick by CAR-ID when model **and** reg. year match the catalogue row; (2) otherwise `search_vehicles(manufacturer_text, commercial_name, reg_year, type_code?)`, then narrowing by attributes the employee can know (trim/model description, list price, and the payslip's value of use as a filter over CSV rows, Q5(ii)); (3) identity-resolved when one key remains, or **calculation-resolved** when every remaining key agrees on value of use **and** drive code (Q5(i)) — surfaced to the employee/rep as several matching vehicles with one identical calculation, never as a confirmed identity; (4) otherwise the employee is asked, and the last resort is a `vehicle_identification` rep question | Tests on the real CSV: MAZDA 3 2025 picked as CAR-13 → key `00588/00446`, VoU 4,570, with no search. "MAZDA 3 2025" via the CSV → 6 candidates, so the result is ambiguous and nothing is picked. Narrowing by list price 179,900 → `00446`. COROLLA CROSS 2025 at list price 182,990 → `00296`/`00575`/`00646`, all VoU 4,070 and drive 1 → `equivalent_candidates`, shown as "several matching vehicles." Candidates with different VoU or drive code → ambiguous, not equivalent. COROLLA CROSS with reg. year 2024 → no catalogue match, so CSV search (27 rows) |
| DATA-12 | An unmatched or ambiguous vehicle never produces a guessed value | S1 "אף פעם לא מנחשים" | M | 2, 4, 5 | Typed results `VehicleNotFound` / `AmbiguousVehicle(candidates)`. The agent asks the employee first. If the employee cannot narrow it, a `vehicle_identification` rep question is created with the candidate list. The rep's answer is a full key validated against the CSV (UIR-02) | Tests: no match → the employee is asked, then a rep question is created. Ambiguous → a clarification question listing the distinguishing attributes, never a number. A rep answer with a key not in the CSV → 422 |
| DATA-13 | The 6 sample employees serve as test fixtures | S1, S4 | M | 3 | A fixture file generated from the Excel sheet, including the scenario definitions and a fictional employee number per employee for Q2's `rep_contact` tests, clearly labelled fictional | Golden tests in §10 |

### 3.2 Business rules (BR)

| ID | Requirement | Source | Type | Phase | Approach | Verification and acceptance |
|---|---|---|---|---|---|---|
| BR-01 | Monthly budget per group: א 3,500 / ב 3,700 / ג 4,500 / ד 5,200 | S1, S3 `budgets` | M | 3 | Read from config | Test: budget lookup for every group. An unknown group is a validation error |
| BR-02 | Choose from your own group or lower, never higher (ד may pick ג; ג may not pick ד) | S1 rules table, S3 `chooseFrom`, `groupOrder` | M | 3 | `eligibility.check_car(employee_group, car)` using groupOrder indexes | Full 4×4 matrix test, including the SPEC examples. An ineligible car returns a Hebrew reason |
| BR-03 | Family track requires 4 or more children aged up to 23 | S1 §3, S3 `familyTrack.minChildren/childMaxAge` | M | 3 | The employee states the number of children aged ≤ 23 (inclusive, §6 A21) | Boundary tests: 3 → ineligible with a reason; 4 → eligible; E-002 (5) eligible |
| BR-04 | Family cars (CAR-19 CARNIVAL, CAR-20 SANTA FE) are available only on the family track; their cost comes from the catalogue | S1 §3, S3 `familyTrack.cars`, `priceSource` | M | 3 | Cars in `familyTrack.cars` skip the group rule and require family eligibility | Tests: E-002 → CARNIVAL eligible. A non-family employee → ineligible with a reason |
| BR-05 | Family gap = max(0, catalogue cost − own group budget). The employee pays 50% as a net deduction and the employer pays 50% | S1 §3 + rules example, S3 `gapSplitEmployee` | M | 3 | `family_share = max(0, cost − budget) × gapSplitEmployee` | Tests: SPEC example 3,500/6,000 → 1,250. E-002 (ב, 6,000) → 1,150. Group ד + SANTA FE (5,600) → 200. Cost ≤ budget → 0 |
| BR-06 | Electric bonus of exactly +250 net, grossed up, for **drive code 3 only** (your decision). It applies to **every car scenario, the current car included**, because the rule is tied to the car, not to the change | S1 §4 and rules table, S3 `electric` | M | 3 | Exact piecewise-linear gross-up in `Decimal` (§4.4), applied by the single `scenario_net()` (§4.3) to today and to every alternative. Eligible drive codes come from config. The drive code comes from the resolved CSV row, so it also works for a non-catalogue current car | Tests: net(s) − net(s without bonus) = 250 exactly (|ε| < 1e-9) for every electric scenario, today included. Reference gross figures 440/473/440/473 match. Plug-in → no bonus. X15: an electric car today → the diff excludes the bonus (+229, not +479) |
| BR-07 | "Simple" alternative: 250 gross. SPEC says it is in the rules file, but it is not | S1 §4 | M | 3 | The engine supports `electric.method ∈ {gross_up, gross}`. The config default stays `gross_up` | Test: with `method=gross` the bonus is 250 gross and is taxed normally |
| BR-08 | Waiver only when the occupation allows it; car-mandatory roles cannot waive | S1 §2, rules table, S3 `waiver.allowedBy` | M | 3 | `eligibility.check_waiver(occupation)`. The reason text comes from the single template source `explain_he.py` (§4.2) | Tests: מנהל/ת פיתוח → allowed with "העיסוק מאפשר ויתור". נציג/ת מכירות שטח → refused with exactly the §4.2 text "תפקיד שטח - רכב חובה, אין ויתור" |
| BR-09 | Waiver maintenance comes from the occupation table. It is taxable, not pensionable, and has no social components (no study fund) | S1 §2, rules table, S3 `waiver` | M | 3 | Added to the tax and NI bases; excluded from the pension and study-fund bases | E-003 today and E-005 alt reproduce exactly (§10). Including it in the study-fund base breaks E-003 and E-005, which was verified |
| BR-10 | Unused budget is never paid out | S1 rules table, S3 `unusedBudget` | M | 3 | No term in the net formula. The explanation mentions it when the cost is below budget | Test: a cheaper car changes net only through VoU, participation and bonus |
| BR-11 | New-car participation = the catalogue default, shown with the label "ברירת מחדל מהקטלוג" (your decision). It escalates to the rep when the catalogue value is missing or the employee disputes it. Current-car participation comes from the employee | S1 script, S4 catalogue column M; your answer | M | 3, 5 | The engine takes participation as an input; the comparison layer fills it from the catalogue and marks the source (`catalogue_default` / `rep_answer` / `employee`). An unknown value makes the alternative `pending_rep` with a `participation_amount` question | Tests: the 6 references use the catalogue defaults (300/500/250/300/–/500). Disputed or missing → `pending_rep`, no alternative net shown, a rep question created. A rep answer overrides the default and the source label changes |
| BR-12 | Never guess or invent eligibility or values. Missing data → ask the employee or the representative | S1 rules table, tips | M | 3, 5 | Typed `Missing(field)` results flow up. The agent prompt and tools enforce this. Only a structured rep question (UIR-02) can put a scenario into `pending_rep`, so every pending state has a deterministic way out | Tests: every required field missing → an ask, never a number. Bot text contains "חסר לי … שאלתי את הנציג" when escalating |
| BR-13 | The stated group must match the occupation's group. The occupation is a required profile field for **every** scenario. "Unknown occupation" means a value that is **not in the occupation table**; "not provided" is `missing` and is asked | Derived from S1 + S4 (each occupation has a group) | M | 3, 5 | `check_profile_consistency(profile, occupations)` → `consistent` / `missing(occupation)` / `not_in_table` / `mismatch`. On `mismatch` or `not_in_table`, the employee is first shown the table value and asked to confirm or correct. Only if the employee keeps the conflicting value is a `profile_consistency` rep question created (identification per Q2). Until it is resolved, no eligibility verdict is given; today's net is still shown unless it depends on the group budget (a family car today) | Tests: occupation missing → asked, no escalation. מפתח/ת תוכנה stating ג → employee asked; corrects to ב → consistent, no rep question. Keeps ג → a rep question, every alternative `pending_rep`, today shown. Rep answers ב → verdicts computed |
| BR-14 | Must work beyond the script, for example a group ב employee who wants to waive | S1 tips | M | 3, 8 | Covered by BR-08/09 | Tests: מפתח/ת תוכנה (ב) waiver → 1,500. נציג/ת מכירות שטח (ב) waiver → refused |
| BR-15 | The current situation is one of: a company car (resolved per DATA-11), a waiver with maintenance, or no car. A current company car is a **full car scenario**: its key, VoU, drive code, participation, catalogue ID and cost when known, and a family-track flag (true when it is a `familyTrack.cars` member) | S1 E-003, rules table; S4 | M | 3 | A single `Scenario` union (`CarScenario` / `WaiverScenario` / `NoCarScenario`) is used for today **and** for alternatives, and every scenario is computed by the same `scenario_net()` (§4.3). The electric bonus (BR-06) and the family share (BR-05) are therefore applied to today exactly as to an alternative | Tests: E-003 (waiver → car) and E-005 (car → waiver). X15 (electric today), X16 (family car today → +3,522, mirror of E-002), X17 (non-catalogue electric car today resolved from the CSV gets the bonus) |
| BR-16 | Alternatives are catalogue cars or a waiver. Eligibility (BR-02/04) is defined by catalogue groups, so a non-catalogue car has no group and cannot be offered as an alternative | S1 script "הנה הקטלוג בקבוצה שלך", rules table; S3 `chooseFrom`, `familyTrack.cars` | M | 3, 5 | `AlternativePicker` and the `compare` tool accept only CAR-IDs or `waiver`. If an employee asks about a non-catalogue car, the bot explains that and offers the catalogue. If the employee wants a human answer, a non-blocking `free_text` rep question is created | Tests: `compare` with a non-catalogue key → 422. Scripted conversation: a non-catalogue request → explanation plus catalogue, and no net shown |

### 3.3 Net calculation (CALC)

| ID | Requirement | Source | Type | Phase | Approach | Verification and acceptance |
|---|---|---|---|---|---|---|
| CALC-01 | Monthly, non-cumulative calculation using the 2025 tax brackets from config | S1 §5, S3 `netMethod` | M | 3 | `tax_raw(taxable)` over config brackets | Unit tests at every bracket boundary |
| CALC-02 | A credit point is worth 242 ₪ (employee-provided count) | S1, S3 | M | 3 | `credit = points × creditPointValue` | Ref |
| CALC-03 | Pension credit = 35% × min(employee pension amount, 7% × qualifying income), max 232.75. **Q3 confirmed:** qualifying income is a ceiling on the employee's own income, `min(gross, 9,500)`, not a fixed 9,500 | S1, S3 `pensionCredit` (`incomeCeiling`) | M | 3 | `rate × min(pension, maxContributionRate × min(gross, incomeCeiling))`, with every parameter read from config | Ref. Low-salary test: gross 8,000 at 6% → 168 (same under both readings, so it does not distinguish them). Pinning test: gross 8,000 at 7.5% → **196** |
| CALC-04 | NI and health each have two brackets: threshold 7,522, ceiling 50,695, low and high rates | S1, S3 | M | 3 | `min(base, ceiling)` split at the threshold | Tests below threshold, between, and above ceiling. Ref |
| CALC-05 | Employee pension and study fund are computed on the full gross (base + commissions + bonus), **excluding** VoU, maintenance and the electric gross | S1, S3 `contributionsBase`; verified by reproduction | M | 3 | `contrib_base = base + commissions + bonus` | Ref. Including the electric gross in the base breaks E-001/3/4/6, which was verified |
| CALC-06 | Value of use is added to the income-tax base and the NI base, and is not cash | S1, S3 | M | 3 | `taxable = gross + VoU + maintenance + elec_gross` | Ref |
| CALC-07 | Participation is a net-only deduction and does not reduce VoU | S1, S3 `participation` | M | 3 | Subtracted after tax | Ref |
| CALC-08 | Employee pension and study fund are net deductions; pension affects tax only through the credit | S3 note; verified | M | 3 | `net = cash − tax − NI − health − pension − studyFund − participation − familyShare` | Ref |
| CALC-09 | Income tax is never negative (credits are not refundable) | Assumption §6 A10 | M | 3 | `max(0, tax_raw − credits)` | Test with a low salary and many points → tax 0 |
| CALC-10 | No rounding during calculation (`Decimal`); round to the shekel only for display (half-up); **displayed diff = rounded alt net − rounded today net** | S1, S3 `rounding`; verified on E-003 and E-006 | M | 3 | `Decimal` throughout; a single `to_display()` | Tests: E-003 shows −1,938 (raw −1,938.681). E-006 shows +721 (raw +721.700) |
| CALC-11 | Deterministic: same inputs + rules = same output | S1 rules table | M | 3, 4 | Pure functions; the result stores an inputs hash and `rulesVersion` | Test: 1,000 repeated runs give byte-identical JSON. A property test shows input order does not change the result |
| CALC-12 | Full breakdown per scenario, today included: gross, contributions, taxable, tax, credits, NI, health, electric gross, family share, net | S4 `חישובים` columns | M | 3 | `NetBreakdown` model returned by `scenario_net()` for today and for every alternative | The API and UI expose it ("פירוט"). Test: today's breakdown shows the electric gross and the family share when they apply (X15, X16) |
| CALC-13 | Reproduce every reference result | S4 `חישובים`, S2 | M | 3 | Golden tests | All values in §10 match after rounding |

### 3.4 Agent (AGENT)

| ID | Requirement | Source | Type | Phase | Approach | Verification and acceptance |
|---|---|---|---|---|---|---|
| AGENT-01 | Hebrew conversation that starts from salary, components and deductions | S1 "מה צריך לחלץ", script | M | 5 | Hebrew system prompt with gender-neutral phrasing (את/ה) | Scripted-provider test of the opening. Manual Hebrew review |
| AGENT-02 | Ask only for what is missing | S1 | M | 5 | Deterministic `missing_fields(profile, scenario)` that the agent must consult | Test: once salary is given, the next question never re-asks for it |
| AGENT-03 | Tools: VoU lookup, eligibility check, net calculation, ask representative. Supporting tools: vehicle search, catalogue list, profile update | S1 "איג׳נט עם כלים" | M | 5 | Typed tool schemas that delegate to `domain/` and `data/` | Contract tests for each tool: valid input → typed output; invalid → typed error |
| AGENT-04 | The LLM never computes numbers or decides eligibility. Every displayed number and verdict comes from the engine | S1, S2 | M | 5 | The comparison table and explanation are rendered from engine output and templates, not from LLM text. Chat summaries of a comparison (net, diff, eligibility and reason) are inserted from `explain_he` templates. LLM-authored text and `update_profile` inputs pass through the output guard (SEC-07) | Test: the UI table is populated from `ComparisonResult` only. SEC-07 tests pass in Phase 5 |
| AGENT-05 | The prompt forbids guessing | S1 step 4 | M | 5 | Explicit rules in the prompt plus tool-level enforcement | Red-team scripted tests ("just estimate it") → the bot refuses and asks or escalates |
| AGENT-06 | Escalation message "חסר לי X, שאלתי את הנציג". In the meantime, show today's situation; the alternative is marked pending | S1 script, tips | M | 5 | `ask_representative` tool → `RepQuestion` row; the alternative status is `pending_rep` | API test: the question is created and the conversation status becomes `waiting_for_rep` |
| AGENT-07 | Resume from the same point after the rep answers | S1 | M | 4, 5 | The answer is stored as a system event. The deterministic `apply_rep_answer()` (UIR-02) writes the typed answer into the question's target field, and the engine recomputes. Then the LLM writes the follow-up, exactly once per answer (PER-05). The LLM never reads values out of the rep's answer | Test per question kind: answer → the comparison updates even if the LLM is down. Exactly one follow-up message is appended (PER-05 concurrency tests) |
| AGENT-08 | Every scenario type: other car, electric, family track, waiver, and waiver → car | S1 | M | 5 | Scenario union in the engine plus tools | Scripted conversation per sample employee |
| AGENT-09 | Provider-agnostic LLM adapter plus a scripted provider for tests and offline demo (your decision) | Your answer | M | 5 | `LLMPort` protocol. One concrete provider (default: Anthropic Claude, §6 A22). A `ScriptedProvider` replays recorded turns | Tests run without network. The provider is selected with the env var `LLM_PROVIDER`. Extended by Phase 11a (LLM-01..08): Gemini, OpenRouter and Groq through one OpenAI-compatible adapter, selected by env vars only |
| AGENT-10 | Data correction mid-conversation | S1 "תיקון נתונים" | M | 5, 6 | `update_profile` tool plus a deterministic profile edit endpoint. Both trigger a recompute | Test: change base salary → the comparison is recalculated |
| AGENT-11 | Ask for the occupation (needed for every scenario: group check BR-13 and waiver BR-08), the children count (needed only for the family track), and the current situation (resolved per DATA-11) | Derived from BR-03, BR-08, BR-13, DATA-11 | M | 5 | Part of `missing_fields`. The occupation is always required; the children count only when a family car is in scope. The occupation is asked once, with a choice from the table offered | Tests: an EV question with no occupation → asks for it once, with no escalation. A waiver question with an occupation not in the table → the employee is asked to pick from the table |
| AGENT-12 | Answer within about a minute | S1 "עונה בדקה" | H | 9 | Agent-loop step cap, LLM timeout, in-memory CSV index | Measured p95 per turn < 15 s with the live provider |

### 3.5 Employee screen (UIE)

| ID | Requirement | Source | Type | Phase | Approach | Verification and acceptance |
|---|---|---|---|---|---|---|
| UIE-01 | Hebrew RTL chat | S1, S2 | M | 6 | `<html lang="he" dir="rtl">`, logical CSS properties | Vitest + RTL tests. Manual check in Chrome and Edge |
| UIE-02 | Per alternative: car or waiver, eligible and why, cost vs. budget, participations, value of use, electric bonus or maintenance, estimated net, diff vs. today, two-line explanation | S1 "מה מגישות" | M | 6 | `ComparisonTable` driven by `ComparisonResult`. Explanations come from deterministic Hebrew templates | Component test checks every field for each of the 6 references. Ineligible alternatives show their reason |
| UIE-03 | Understandable at a glance: what changed, why, and how much in net | S1 | M | 6 | Diff highlighted with sign and colour plus text (not colour alone). The "why" line lists the changed drivers, as in the `למה` column | Manual review against the `חישובים.למה` texts. Explanations match the reference phrasing pattern |
| UIE-04 | Change car and recalculate | S1 step 5 | M | 6 | `AlternativePicker` (own group or lower, plus family cars if eligible) → the deterministic `/compare` endpoint | Test: picking another car updates the table without an LLM call |
| UIE-05 | Correct data, including the current car | S1 | M | 6 | Editable `ProfileCard` → PATCH profile → recompute. The current car is chosen with `CurrentCarPicker`: catalogue first, then a CSV search with candidate narrowing (DATA-11) | Tests: editing the salary recomputes. Picking CAR-13 sets key `00588/00446`. A CSV search with 6 candidates shows the narrowing fields and saves nothing until the vehicle is resolved |
| UIE-06 | Pending-rep state shown, then auto-updated | S1 script | M | 6 | Poll `GET /conversations/{id}` every 3 s while waiting | E2E (Phase 8) |
| UIE-07 | Show the catalogue for the employee's group and lower | S1 script | M | 6 | `/catalogue?group=` | Test: group ב sees א and ב only (plus family cars if eligible) |
| UIE-08 | Shekel display formatting (₪, thousands separators, sign on diffs) | S1, S3 rounding | M | 6 | `Intl.NumberFormat('he-IL')` on integers already rounded by the backend | Test |
| UIE-09 | Payslip or contract upload | S1 (optional) | O | 11 | Deferred (your decision) | n/a |

### 3.6 Representative screen (UIR)

| ID | Requirement | Source | Type | Phase | Approach | Verification and acceptance |
|---|---|---|---|---|---|---|
| UIR-01 | List open questions | S1 | M | 7 | `/rep` page listing questions with status `open`, oldest first | Test |
| UIR-02 | Answer: a structured value typed by the question kind, plus an optional free-text note (for example "בתוקף מ-1/1"). The answer resumes the conversation deterministically | S1 script, rules table ("החישוב בקוד") | M | 4, 7 | A discriminated pydantic union per `kind` (§5.4): `participation_amount` → `{amount}` (0 ≤ amount ≤ 99,999); `vehicle_identification` → `{regYear, vehicleTypeCode, manufacturerCode, modelCode}`, which must exist in the CSV index; `profile_consistency` → `{group ∈ groupOrder, occupation ∈ occupation table or null}`; `free_text` → note only, required and non-empty. `apply_rep_answer(state, question, answer, lookups)` in `domain/` (the vehicle lookups are passed in, so it stays pure) maps each structured kind to the question's `target` field and marks its source `rep_answer`. A `free_text` answer never changes engine input and never blocks a scenario | API tests per kind: a valid answer → target filled and recomputed. Bad amount, a key not in the CSV, an unknown group or occupation, a payload for the wrong kind, or an empty free-text note → 422. A second answer → 409. Unit tests for `apply_rep_answer` per kind |
| UIR-03 | The employee's conversation continues from the same point | S1 | M | 5, 7 | See AGENT-07 | E2E |
| UIR-04 | State survives a refresh on both screens | S1 | M | 4, 7 | All state lives in Postgres. The client keeps only the conversation ID in the URL | E2E: refresh at each step and nothing is lost |
| UIR-05 | The rep sees only what the question needs: no salary documents, no unnecessary personal data | S1 tips | M | 4, 7 | The question payload is built from an allow-list of fields **per kind**: participation → car and group; vehicle → stated make, model and year plus the candidate list; profile_consistency → stated group, stated occupation and the table group, plus the identifier decided in Q2 | Test: the rep API response has no salary fields; for each kind it contains exactly the allow-listed fields |

### 3.7 Persistence and API (PER, API)

| ID | Requirement | Source | Type | Phase | Approach | Verification and acceptance |
|---|---|---|---|---|---|---|
| PER-01 | Persist conversations, messages, profile and scenario state | S1, S2 | M | 4 | Tables in §5.4 | Integration tests on real Postgres |
| PER-02 | Persist rep questions and answers | S1, S2 | M | 4 | `rep_questions` table | Test |
| PER-03 | Schema migrations | S2 | M | 4 | Alembic; `alembic upgrade head` from empty | Pytest `tests/integration/test_migrations.py` runs upgrade head → downgrade base → upgrade head on a fresh test database, in the Phase 4+ gates |
| PER-04 | Calculation audit: inputs, rules version, outputs | CALC-11 | M | 4 | `calculations` table | Test: stored outputs equal a recomputation from stored inputs |
| PER-05 | At most one agent turn or continuation runs per conversation at a time; exactly one follow-up message per rep answer; read endpoints have no side effects | Derived from AGENT-07, UIR-03, UIE-06 | M | 4, 5 | Per-conversation turn lease taken by an atomic conditional `UPDATE`, with a fencing token checked at commit. UNIQUE `messages.continuation_for`. Retries run only from a sweeper, never from `GET` (§5.5) | Postgres tests with parallel connections: two claims → one winner. A stale token's write is rejected. Two concurrent continuations → one LLM call and one follow-up message. Polling `GET` triggers no LLM call. An employee message while the lease is held → 409 `CONVERSATION_BUSY` |
| API-01 | Documented REST contracts with a typed client | S2 | M | 4 | FastAPI OpenAPI + `docs/API.md`; TS types generated with `openapi-typescript` | `npm run gen:api` yields no diff (types are in sync) |
| API-02 | Validation, a consistent error envelope, correct status codes | S2 | M | 4 | Pydantic; `{error:{code,message,details}}`; 400/404/409/422/503 | Tests per status code |
| API-03 | Health endpoint that also reports data loaded and DB reachable | NFR | M | 1, 4 | `GET /api/health` | Test |

### 3.8 Security, non-functional, deliverables (SEC, NFR, DEL)

| ID | Requirement | Source | Type | Phase | Approach | Verification and acceptance |
|---|---|---|---|---|---|---|
| SEC-01 | Secrets only in env; `.env.example`; nothing committed | S1, S2 | M | 1 | pydantic-settings; `.gitignore` | Pytest `test_no_secrets` (key patterns across the working tree, excluding `.env`, `.venv` and `node_modules`) in every phase gate |
| SEC-02 | Salary documents are never exposed to anyone else; national ID numbers are never collected | S1 tips | M | 4, 5 | No ID field. Data minimisation in rep payloads | Test (UIR-05) |
| SEC-03 | Representative screen access control | Implied by S1 (two roles) | M | 4, 7 | A shared rep access token from env (`REP_ACCESS_TOKEN`) sent as a header. Employee conversations are accessed by an unguessable UUID (§6 A19) | Tests: rep endpoints return 401 without the token |
| SEC-04 | Logs carry no salary or PII; errors stay visible | S2 | H | 9 | Structured logs that record IDs and event types only. Redaction filter (reuses the SEC-08 redactor) | Test: log capture during the golden flow contains no salary numbers |
| SEC-05 | Input limits (message length, numeric ranges), CORS restricted to the frontend origin | S2 | H | 9 | Pydantic constraints; CORS config | Tests |
| SEC-06 | LLM failure, timeout and malformed tool-call handling | NFR | H | 9 | Timeouts, retries capped, a graceful Hebrew fallback message; the deterministic path still works | Fault-injection tests via ScriptedProvider |
| SEC-07 | Output guard: no ungrounded amounts or eligibility verdicts reach the employee, and no ungrounded amounts reach the engine | S1 rules table ("אף פעם לא מנחשים", "החישוב בקוד, לא במודל השפה"), S2, AGENT-04 | M | 5 | (1) Every number in LLM-authored text must appear, after normalising thousands separators, ₪, sign and %, in the employee's messages or in tool results sent to the LLM in this conversation. (2) Eligibility verdict phrases (a Hebrew pattern list kept in the prompts module, for example "את/ה זכאי/ת", "אינך זכאי/ת", "מותר לך לוותר") are rejected in LLM-authored text, because verdicts appear only through engine templates. (3) Every numeric value passed to `update_profile` must appear in the employee's own messages. Otherwise the tool rejects it and the bot asks. Rep answers never pass through `update_profile`; they are applied by the deterministic `apply_rep_answer()` (UIR-02). On a text violation: regenerate once with a correction instruction, then fall back to a deterministic template message. Violations are counted and logged without content | Scripted adversarial tests: an invented amount, an altered reference amount (11,100 instead of 11,032), a verdict with no eligibility result, a verdict contradicting the engine, and a profile value the employee never typed. Each is blocked, and the employee sees the template, not the claim. Grounded echoes pass. Zero false positives across all golden scripted transcripts. Live smoke transcripts are run through the guard and the violation count is reported |
| SEC-08 | Data sent to the external LLM is minimised, disclosed and documented | S1 tips ("מסמכי שכר לא נחשפים לאף אחד אחר"), S2 "protect sensitive data" | M | 5, 6, 10 | (1) The bot collects only what the engine needs (salary components, contribution rates, credit points, group, occupation, children count, current car and participation). It never asks for a name, ID number, phone, email, address or bank details. Per Q2, the employee number is entered only in a dedicated UI field, never in the chat, and is fictional in the demo data (DATA-13). It is stored outside the conversation state (`conversations.rep_contact`), shown only to the rep for the question kinds that need it, and never sent to the LLM. (2) One redactor runs on every employee message before it is stored or sent: ID-like 9-digit numbers, phone numbers and emails become a placeholder. (3) Tools return a compact LLM view (display amounts, statuses, reasons, missing fields). Full breakdowns, audit rows, rep tokens and other conversations are never sent. (4) The employee screen shows a one-line notice that messages are processed by an external AI service and should not include identifying details. (5) `LLM_PROVIDER=scripted` makes no external transfer. Live mode requires a provider account configured not to train on inputs. Retention limits and a data-processing agreement are listed as pilot prerequisites in `SUMMARY.md` (§6 A25) | A recording provider captures every outbound payload in the scripted golden suite: no ID, phone or email patterns, no `rep_contact` value, and no fields outside the LLM view. Redactor unit tests, including negatives (salaries like 18,500 and codes like 01014 stay untouched). Component test for the notice |
| NFR-01 | Accessibility (labels, focus, contrast, not colour-only) and responsive layout | Prompt §5 | H | 9 | Semantic HTML; axe check | Zero serious axe violations on both screens |
| NFR-02 | Reproducible local dev on Windows with a Hebrew user path | S2 | M | 1, 10 | `docker compose` for Postgres; quoted paths; data paths via env | A fresh-clone setup following the README works |
| NFR-03 | Automated tests for the engine, lookup, eligibility and API | S2 | M | 2–8 | pytest, Vitest, Playwright | All green (§8) |
| DEL-01 | Working Hebrew app: employee screen, rep screen, comparison view | S1 | M | 6–8 | | E2E plus demo checklist (§11) |
| DEL-02 | Source code | S1 | M | all | | Handed to you for git operations |
| DEL-03 | Run instructions | S1 | M | 1–10 | README, created in Phase 1 and updated at every gate (§7.1) | Verified on a clean checkout |
| DEL-04 | Sample config with no secrets | S1 | M | 10 | `config/rules.json`, `.env.example` | Review |
| DEL-05 | Short summary: what works, limitations, what a pilot needs | S1 | M | 1–10 | `SUMMARY.md` (Hebrew + English), created in Phase 1 and updated at every gate (§7.1) | Review |
| DEL-06 | `CLAUDE.md` updated with the real commands | S2 | M | 1, 10 | | Review |
| DEL-07 | Guidelines content: full script, rules table, data sources (what exists and what is pending) | S1 l.15 | M | 10 | Documented in `SUMMARY.md` / `docs/` (§6 A18) | Review |

---

## 4. Key Business Rules and Data Constraints

### 4.1 Value-of-use lookup
- **Key:** `(taxYear="2026", regYear, vehicleTypeCode, manufacturerCode, modelCode)`, all stripped strings. The key is unique in the CSV (verified).
- **Catalogue cars:** the type code is not in the Excel. All 20 cars resolve to type `"1"`, supplied by config (§6 A4).
- **Current car identification (DATA-11).** These deterministic steps run in order and stop at the first that resolves the car. **A name is only ever used to find candidates, never to choose one.**
  1. **Catalogue pick.** The employee picks a CAR-ID from the full catalogue (all groups and the family cars). This is accepted only if the employee confirms that the registration year equals the catalogue row's year. The key is then the catalogue key plus the type code from config.
  2. **CSV search.** Search by manufacturer text, commercial name and registration year, and optionally the type code. Every candidate carries its full key.
  3. **Narrowing.** Filter by attributes the employee can know: the trim / model description (`תאור דגם`), the list price, and the monthly value of use printed on the payslip, as an exact-match filter over the CSV rows already found (Q5(ii) confirmed). The payslip figure is only ever used to narrow which real CSV rows are candidates — it never substitutes for the CSV value itself, and it still must converge to step 4 or escalate.
  4. **Resolution.** The car is identity-resolved when exactly one key remains. Otherwise, it is **calculation-resolved** when every remaining key agrees on every field the engine actually uses — value of use **and** drive code (Q5(i) confirmed). All remaining keys are stored, the status is `equivalent_candidates`, and this is shown to the employee and the rep as **"several matching vehicles; the calculation is the same for all of them"** — never silently collapsed into one key and never presented as a confirmed identity. If any remaining candidate differs on value of use or drive code, this rule does not apply and the car is ambiguous (step 5). This is still not a guess: every official row that could remain gives the same input to the engine.
  5. **Otherwise** the bot asks for the next distinguishing attribute. If the employee cannot answer, a `vehicle_identification` rep question is created with the candidate list (UIR-02). The car stays `missing` until then; it is never a default value.
  - *Evidence (verified on the CSV):*
    - With reg. year 2025, there are 30 COROLLA CROSS rows. At list price 182,990, three remain (`00296`/`00575`/`00646`), all with VoU 4,070 and drive 1.
    - With reg. year 2025, there are 6 MAZDA 3 rows, all with description `BP`; list price 179,900 isolates `00446`.
    - With reg. year 2024, there are 115 MODEL 3 rows across 2 manufacturer codes.
    - BYD DOLPHIN 2024 at list price 149,990 leaves 3 rows (`00009`/`00012`/`00017`), all with VoU 2,560 and drive 3.
- **Drive code** (column index 10) mapping: 0 petrol, 1 hybrid, 2 plug-in, 3 electric. The header text is misleading.
- **Precedence:** the CSV value is authoritative. The catalogue `שווי שימוש חודשי` is a startup cross-check only.

### 4.2 Eligibility
| Choice | Eligible when | Reason text (template) |
|---|---|---|
| Regular car | `groupIndex(car) ≤ groupIndex(employee)` | "הרכב מהקבוצה שלך או נמוכה ממנה" / ineligible: "הרכב מקבוצה גבוהה מקבוצת הזכאות שלך" |
| Family car (CAR-19/20) | children ≤ 23 ≥ `minChildren` | "מסלול ברוכת ילדים (N ילדים); על הפער מעל התקציב - P% עובד", where P = `gapSplitEmployee` × 100 from config (50 in the supplied config, which matches the reference) / ineligible: "מסלול ברוכת ילדים דורש M ילדים ומעלה עד גיל A", with M and A from config |
| Waiver | occupation `waiverAllowed` | "העיסוק מאפשר ויתור" / ineligible: "תפקיד שטח - רכב חובה, אין ויתור" |
| Any, with the occupation missing | — | status `missing` → ask |
| Any, with a group/occupation mismatch or an occupation not in the table (BR-13) | — | employee asked to confirm or correct; if kept → `pending_rep` (`profile_consistency`) |
| Any, with other missing data | — | status `missing` → ask, or `pending_rep` → escalated through a structured question kind |

All reason and explanation texts live only in `explain_he.py`. Tests compare them against this table and the reference `סיבה` column. Every number in a text is rendered from config or engine output.

### 4.3 Net formula (all `Decimal`, no rounding)
One function, `scenario_net(profile, scenario, rules)`, computes **today and every alternative**. The scenario supplies the following terms. A missing term is 0.

| Scenario | VoU | maintenance | participation | elecGross | familyShare |
|---|---|---|---|---|---|
| `CarScenario` (current or alternative) | resolved CSV value | 0 | employee (today) / catalogue default or rep answer (alternative) | gross-up (§4.4) if `driveCode ∈ electric.eligibleDriveCodes` | formula below if the car is in `familyTrack.cars` |
| `WaiverScenario` | 0 | stated amount (today, A13) / occupation table amount (alternative) | 0 | 0 | 0 |
| `NoCarScenario` | 0 | 0 | 0 | 0 | 0 |

```
gross          = base + commissions + bonus
pension        = gross × pension%                 (net deduction)
studyFund      = gross × studyFund%               (net deduction)
taxable        = gross + VoU + maintenance + elecGross
taxRaw         = Σ brackets(taxable)
QI             = min(gross, 9500)                 (Q3 confirmed: a ceiling, not a fixed amount)
credits        = points × 242 + 0.35 × min(pension, 0.07 × QI)
incomeTax      = max(0, taxRaw − credits)
ni             = min(taxable, 50695) split at 7522 × (1.04% | 7%)
health         = min(taxable, 50695) split at 7522 × (3.23% | 5.17%)
familyShare    = isFamilyCar ? max(0, catalogueCost − groupBudget) × 0.5 : 0
net            = gross + maintenance + elecGross − incomeTax − ni − health − pension − studyFund − participation − familyShare
```
(VoU is taxable but not cash, so it is not in the cash term. Every constant shown here is read from config; the literals are for readability only.)

### 4.4 Electric gross-up (exact)
This applies to every electric `CarScenario`, the current car included (BR-06). `net(G)` is piecewise-linear and strictly increasing in `G`. Solve `net(G) − net(0) = 250` exactly:
1. List breakpoints in taxable income (bracket bounds, NI threshold and ceiling, and the zero-tax point).
2. Walk the segments from `taxable(G=0)` and find the segment where the cumulative net gain reaches 250.
3. Solve linearly in that segment with `Decimal`.

The assert `net(G) − net(0) == 250` must hold to within 1e-9. Expected: G = 439.9085 (31% bracket) and 473.2160 (35% bracket).

### 4.5 Rounding and display
- Compute in `Decimal` with no intermediate rounding.
- Display with `ROUND_HALF_UP` to whole ₪.
- **Diff shown = displayed alt − displayed today**, which is how the reference sheet reports it (verified on E-003 and E-006).
- The API returns both the precise value (string) and the display value (int).

### 4.6 Rules verified by reproduction (independent re-implementation, this session)
Under the formula in §4.3, **all 12 nets, 12 taxes, 12 NI+health totals, 4 electric gross figures and the family share match the `חישובים` sheet exactly.** Two alternative readings were tested and **rejected**:
- (a) maintenance included in the study-fund base breaks E-003 and E-005;
- (b) electric gross included in the pension and study-fund base breaks E-001/3/4/6.

---

## 5. Proposed Architecture and Module Boundaries

### 5.1 Layout (proposed; nothing exists yet)
```
fleetwise/
├─ backend/
│  ├─ pyproject.toml            # pinned deps; ruff, mypy, pytest config
│  ├─ alembic.ini, alembic/     # migrations
│  ├─ app/
│  │  ├─ main.py                # app factory, CORS, error handlers, lifespan (loads data once)
│  │  ├─ settings.py            # pydantic-settings (env)
│  │  ├─ config/                # rules_schema.py (RulesConfig), loader.py
│  │  ├─ data/                  # vou_csv.py (index+search), vehicle_resolution.py (§4.1 steps),
│  │  │                         #   catalogue.py, occupations.py (Excel)
│  │  ├─ domain/                # PURE, no I/O: money.py, models.py (Scenario union), eligibility.py,
│  │  │                         #   net_calc.py (scenario_net), gross_up.py, comparison.py, explain_he.py,
│  │  │                         #   missing.py, rep_answers.py (answer models + apply_rep_answer)
│  │  ├─ agent/                 # llm_port.py, llm_factory.py, providers/{anthropic_provider,
│  │  │                         #   openai_compatible,scripted}.py,
│  │  │                         #   tools.py, orchestrator.py, prompts/system_he.md
│  │  ├─ persistence/           # db.py, orm.py, repositories.py
│  │  └─ api/                   # schemas.py, errors.py, routers/{conversations,rep,catalogue,vehicles,health}.py
│  └─ tests/                    # unit/, integration/, api/, agent/, fixtures/ (sample employees, scripts)
├─ frontend/                    # Vite + React 18 + TypeScript (strict)
│  ├─ src/api/                  # generated types + thin fetch client
│  ├─ src/pages/                # EmployeeChatPage, RepDashboardPage
│  ├─ src/components/           # ChatPanel, ProfileCard, CurrentCarPicker, ComparisonTable, AlternativePicker,
│  │                            #   PendingBadge, QuestionList, AnswerForm, VehicleKeyPicker
│  └─ e2e/                      # Playwright
├─ config/rules.json            # supplied JSON + approved additions (§6)
├─ docker-compose.yml           # postgres only
├─ .env.example
├─ docs/API.md, README.md, SUMMARY.md
└─ (supplied data files stay at the repo root, referenced via env paths)
```

### 5.2 Responsibilities
- **domain/**: all calculations and rules. Pure functions over typed inputs and the `RulesConfig`. 100% unit-testable with no DB, files or LLM.
- **data/**: parse and validate external files once at startup and expose read-only lookups. The CSV stays in memory (78k rows, about 20 MB). A DB import is not justified for read-only reference data.
- **agent/**: conversation orchestration only. Tools call `domain/` and `data/`. It owns no numbers.
- **persistence/**: SQLAlchemy 2.0 ORM plus repositories. Transactions per request.
- **api/**: HTTP contracts, validation, error mapping and auth. No business logic.
- **frontend**: presentation. Renders backend-computed values. Does no calculations.

### 5.3 API contracts (proposed; final contracts are documented in `docs/API.md` in Phase 4)
| Method | Path | Purpose |
|---|---|---|
| POST | `/api/conversations` | Start a conversation → `{id}` |
| GET | `/api/conversations/{id}` | Full state: messages, profile, scenarios, latest comparison, open questions, status, `busy` flag. Read-only, with no side effects (PER-05) |
| POST | `/api/conversations/{id}/messages` | Employee message → agent turn → updated state. 409 `CONVERSATION_BUSY` while a turn or continuation holds the lease |
| PATCH | `/api/conversations/{id}/profile` | Deterministic data correction, including the current situation (a CAR-ID with confirmed reg. year, a resolved CSV key set, a waiver, or no car) → recompute |
| POST | `/api/conversations/{id}/compare` | Set or replace alternatives (CAR-IDs or `waiver` only, BR-16) → deterministic recompute (no LLM) |
| PUT | `/api/conversations/{id}/rep-contact` | The employee number for rep identification (Q2; fictional in demo data). Stored outside `state`, never returned to the LLM, write-only for the employee |
| GET | `/api/catalogue` | The full catalogue (used to pick the current car) |
| GET | `/api/catalogue?group=&familyEligible=` | Allowed catalogue cars (alternatives) |
| GET | `/api/occupations` | Occupation list |
| GET | `/api/vehicles/value-of-use?regYear&typeCode&manufacturerCode&modelCode` | Exact lookup |
| GET | `/api/vehicles/search?q=&regYear=&typeCode=&modelDescription=&listPrice=&valueOfUse=` | Candidate search with narrowing → `{status: resolved \| equivalent_candidates \| ambiguous \| not_found, candidates[], distinguishingAttributes[]}` |
| GET | `/api/rep/questions?status=open` | Rep: list (token required) |
| GET | `/api/rep/questions/{id}` | Rep: detail (allow-listed context per kind) |
| POST | `/api/rep/questions/{id}/answer` | Rep: `{kind, answer: <kind-specific>, note?}` → validated, applied by `apply_rep_answer()`, recomputed, resume. 422 for an invalid or wrong-kind payload; 409 if already answered |
| GET | `/api/health` | Liveness, data loaded, DB reachable |

Error envelope: `{"error": {"code": "VEHICLE_NOT_FOUND", "message": "<Hebrew>", "details": {...}}}`.
Money values in responses: `{"value": "11031.819", "display": 11032}`.

### 5.4 Database schema (PostgreSQL, Alembic)
| Table | Key columns | Constraints and indexes |
|---|---|---|
| `conversations` | `id uuid PK`, `status` (`active` / `waiting_for_rep` / `closed`), `state jsonb` (profile + scenarios, validated by pydantic), `rep_contact jsonb NULL` (the employee number, Q2; never in the LLM view), `state_version int`, `pending_continuation bool`, `continuation_attempts int NOT NULL DEFAULT 0`, `turn_lease_token uuid NULL`, `turn_lease_until timestamptz NULL`, timestamps | CHECK on status; optimistic lock on `state_version`; lease taken only by an atomic conditional `UPDATE` (§5.5). Status is `waiting_for_rep` while at least one **blocking** question (any kind except `free_text`) is open |
| `messages` | `id`, `conversation_id FK`, `seq int`, `role` (`user` / `assistant` / `tool` / `event`), `content jsonb`, `continuation_for uuid NULL FK → rep_questions`, `created_at` | UNIQUE(`conversation_id`, `seq`); UNIQUE(`continuation_for`) (NULLs allowed); index on (`conversation_id`, `seq`) |
| `rep_questions` | `id uuid`, `conversation_id FK`, `kind` (`participation_amount` / `vehicle_identification` / `profile_consistency` / `free_text`), `target jsonb NULL` (set by code at creation: which scenario and field the answer fills, for example `{"scenario": "alt:CAR-10", "field": "participation"}` or `{"scenario": "today", "field": "vehicle"}`; NULL for `free_text`), `context jsonb` (allow-listed per kind), `question_text`, `status` (`open` / `answered` / `cancelled`), `answer jsonb NULL` (validated by the kind's pydantic model before writing), `answer_note text NULL`, `answered_at` | Index on (`status`, `created_at`). CHECK: kind in the enum; `target` is NULL ⇔ kind = `free_text`; answered ⇒ `answered_at` is set and (`kind = 'free_text'` and `answer_note` is not empty, or `answer` is not NULL). Answered only by a conditional `UPDATE … WHERE status='open'` |
| `calculations` | `id`, `conversation_id FK`, `rules_version`, `inputs_hash`, `inputs jsonb`, `outputs jsonb`, `created_at` | Index on `conversation_id` |

### 5.5 Agent turn and resume (reliability design)
1. Employee message → acquire the turn lease (step 4), or return 409 `CONVERSATION_BUSY` without storing anything → redact (SEC-08) → persist → orchestrator loop (max N tool steps, per-call LLM timeout shorter than the lease) → each tool call and result is persisted → output guard (SEC-07) → final assistant text persisted and lease released in one fenced transaction.
2. `ask_representative(kind, target)`: the tool only accepts a kind and target that the deterministic layer reported as blocked: `missing`/disputed participation, `AmbiguousVehicle`/`VehicleNotFound` after the employee could not narrow it, or a kept group/occupation conflict (BR-13). It then creates the `rep_questions` row with an allow-listed context. When the kind needs identification (`profile_consistency`, `vehicle_identification`) and `rep_contact` is missing, the tool returns `missing(rep_contact)`, and the UI shows the employee-number field (Q2). For a blocking kind, the status becomes `waiting_for_rep` and the target scenario becomes `pending_rep`; today's comparison is still shown. A `free_text` question is non-blocking and changes no status.
3. Rep answers (one transaction): the body is validated against the kind's model (422 otherwise). A conditional `UPDATE … WHERE status='open'` marks the question `answered` (0 rows → 409). `apply_rep_answer()` writes the typed value into the `target` field with source `rep_answer` (a vehicle answer resolves VoU and drive code from the CSV index). An `event` message is appended, a **deterministic recompute** is stored, the status is recalculated from the remaining open blocking questions, and `pending_continuation=true` is set. For `free_text`, no engine input changes; the note is shown verbatim to the employee, marked as the rep's answer.
4. **Turn lease (PER-05).** All agent work on a conversation, whether an employee turn or a continuation, first takes the lease with one atomic `UPDATE conversations SET turn_lease_token=:new, turn_lease_until=now()+:lease WHERE id=:id AND (turn_lease_until IS NULL OR turn_lease_until < now())`. Only the caller that gets a row back proceeds. The final writes are made in one transaction conditioned on `turn_lease_token=:mine`, so a worker whose lease expired cannot write late. The follow-up message carries `continuation_for = <rep question id>`, and its UNIQUE constraint guarantees at most one follow-up per answer even if everything else fails.
5. **Continuation and retry.** Right after the answer commits, a background task attempts the continuation: take the lease → LLM follow-up → output guard → in one fenced transaction, append the message, clear `pending_continuation` and release the lease. On failure, `continuation_attempts` is incremented and the lease released. Retries come only from an in-process sweeper (every ~10 s, and once at startup) that picks up conversations with `pending_continuation` and no live lease. After the maximum attempts, the sweeper writes a deterministic Hebrew template follow-up instead, so the conversation never stalls. The updated comparison is visible from step 3 in every case. `GET` endpoints never trigger work. Lease duration, sweep interval and maximum attempts are env settings (defaults 90 s / 10 s / 3, §6 A26).
6. The employee page polls (read-only) while status is `waiting_for_rep`, `pending_continuation` is set, or the conversation is `busy`. Message input is disabled while `busy`.

### 5.6 Tooling choices (each one justified)
| Choice | Why |
|---|---|
| FastAPI, pydantic v2, SQLAlchemy 2.0, Alembic | Required stack plus the standard migration tool. Already installed globally; pinned in a venv |
| openpyxl | Reads the Excel data so a pilot can swap the file |
| pytest (+ hypothesis for engine properties) | Golden and property tests for the money engine |
| ruff + mypy (strict on `domain/`) | Type safety and lint |
| Vite + React 18 + TS strict, Vitest + React Testing Library | Required stack; fast and minimal |
| openapi-typescript | Keeps the TS types in sync with the backend contract |
| Playwright (1 browser) | The only practical way to prove refresh-survival and rep → resume end to end |
| Docker Compose (Postgres only) | No local Postgres on this machine. Docker 28 is present |

Not used: no state-management library, no Redis or queue (a FastAPI background task plus a DB flag is enough), no ORM-level caching, no auth server.

---

## 6. Dependencies, Assumptions, Ambiguities, and Open Questions

### 6.1 Decisions already made by you (this session)
| # | Topic | Decision |
|---|---|---|
| D1 | LLM | Provider-agnostic `LLMPort` plus a `ScriptedProvider` for tests and offline demo |
| D2 | New-car participation | Use the catalogue default, labelled "ברירת מחדל מהקטלוג" (this matches all 6 references). Escalate to the rep only when the value is missing, the car is outside the catalogue, or the employee disputes it. While escalated, the alternative is `pending_rep` and today's situation is still shown. *Note from the audit:* alternatives must be catalogue cars (BR-16), so in practice the "outside the catalogue" case is a non-blocking `free_text` question, not a participation question. Your decision is otherwise unchanged |
| D3 | Plug-in bonus | Electric bonus only for drive code 3. The set of codes lives in config |
| D4 | Payslip upload | Optional enhancement (Phase 11) |

### 6.2 Proposed defaults that need your approval
| # | Conflict, gap or ambiguity | Evidence | Proposed resolution |
|---|---|---|---|
| A1 | The spec script asks the rep for participation, but the reference results use catalogue defaults | S1 script vs. S4 | Resolved by D2. The references use catalogue defaults (300/500/250/300/–/500). The script's escalation path is still built and tested, triggered by a disputed or missing participation |
| A3 | SPEC says the "simple 250 gross" option is in the rules file. It is not | S1 §4 vs. S3 | Engine supports `electric.method: "gross_up" \| "gross"`; the config default stays `gross_up` |
| A4 | The catalogue has no vehicle-type code; the CSV key needs one | S4, S5 | Add `catalogue.vehicleTypeCode: "1"` to `config/rules.json` (verified for all 20 cars) |
| A5 | Config has no VoU tax year (tax tables are 2025; VoU is 2026) | S3, S5 | Add `valueOfUse.taxYear: 2026`. The 2025 tables / 2026 VoU mismatch is intentional per SPEC |
| A6 | Config has no list of electric drive codes | D3 | Add `electric.eligibleDriveCodes: ["3"]` |
| A7 | Config file handling | — | Keep the supplied JSON untouched as a reference. `config/rules.json` = a copy plus A3–A6 additions, each documented in README |
| A9 | Rounding mode is not stated | No reference value falls near .5 | `ROUND_HALF_UP` |
| A10 | Negative income tax | Not covered by the samples | Floor at 0 (credits are non-refundable) |
| A11 | Stated group ≠ occupation group, or an occupation not in the table | S4 | Per BR-13: first ask the employee to confirm or correct; escalate (`profile_consistency`) only if the conflict is kept. No eligibility verdict until resolved. How the rep identifies the employee is Q2 |
| A12 | Current car not in the catalogue (older car, other model) | S1 script, S5 | The deterministic resolution in §4.1 (catalogue → CSV search → narrowing → the Q5 equivalence rule → ask → `vehicle_identification` rep question). Current participation comes from the employee |
| A13 | Today's maintenance amount stated by the employee differs from the occupation table | — | "Today" uses the stated amount (it is on their payslip). The mismatch is shown and sent to the rep as a non-blocking `free_text` question. The waiver *alternative* uses the table amount |
| A14 | A regular car costs more than the group budget (not in the current data) | S4 (all costs ≤ budget, verified) | The rules do not say what happens to that gap, so it is not guessed. Startup validation logs a warning naming the car, `/api/health` lists it, and the car is not offered as an alternative. Documented in `SUMMARY.md` as a pilot rule gap |
| A27 | Current car on the family track or electric | S1 rules table; audit H1 | The same `scenario_net()` applies the family share and the electric bonus to today (BR-05/06/15). The family share today uses the employee's current group budget |
| A15 | The SPEC script's numbers (11,480 / 11,690 / +210 / "‑310") | S1 | Treated as illustrative and not used as acceptance data |
| A18 | SPEC l.15 ("בקובץ ההנחיות: התסריט המלא, טבלת הכללים, מקורות המידע...") is an instruction for what **we** submit in our own guidelines file, not a reference to a missing input document | S1 | Satisfied by DEL-07: cover the script, rules table and data sources (available vs. pending) in `SUMMARY.md`/docs |
| A19 | Authentication is not specified | — | Shared rep token in env. Employee access via an unguessable conversation UUID. Documented as a pilot gap (SSO and RBAC) |
| A20 | The repo is not git-initialized; you run all git and GitHub operations | env | I will provide exact git commands at each phase boundary and never run them myself |
| A21 | "עד גיל 23": inclusive or exclusive? | S1, S3 | Inclusive (≤ 23). The bot asks for the count of children aged 23 or under |
| A22 | Which concrete LLM provider sits behind the adapter? | D1 | Default: Anthropic Claude (`anthropic` SDK 0.122 already installed; model from env, for example `claude-sonnet-5-5`). Needs an `ANTHROPIC_API_KEY` for live mode; the scripted provider works without one. Data handling follows SEC-08. **Extended 2026-10-21 (Phase 11a):** Anthropic stays one option; `gemini`, `openrouter` and `groq` are added behind the same port |
| A23 | Variable commissions ("about 1,000") | S1 script | Used as the stated monthly amount; the explanation notes it is an estimate |
| A24 | Excel `קרא אותי` names the file `strauss-rules.json` | S4 | All file paths are configurable via env; defaults point to the real filenames |
| A25 | In live mode, typed salary data reaches the external LLM provider. This is inherent, because the spec requires a chat that collects salary | S1, SEC-08 | Allowed for the hackathon (the demo data is fictitious) under SEC-08. Before any real employee data: a provider data-processing agreement, no training on inputs, a retention limit, and your sign-off. Proposed notice: "השיחה מעובדת על ידי שירות AI חיצוני. אין להזין שם, תעודת זהות או פרטי קשר." |
| A26 | Continuation timing values | PER-05 | Lease 90 s, sweep every 10 s, maximum 3 attempts. These are env settings, not business rules |

### 6.3 Decisions resolved after the audit (2026-10-18)
These were business or schedule questions the sources did not answer. All five are now decided; nothing below is still open. The "Decided" column is your exact answer, and "Plan impact" is what changed because of it.

| # | Exact question | Your decision | Plan impact |
|---|---|---|---|
| Q1 | What is the submission deadline, and about how many focused working hours are available? | The final is 2026-10-21. No exact submission time is specified. Plan for about 4 days of solo development with AI tools, prioritising a reliable end-to-end MVP | §7.1 is rebuilt around this: a 32–40 h working budget against a 56 h full-scope estimate, a known 16–24 h gap flagged **now**, not discovered later, and Phase 9 (hardening, H-type) named as the default first trim if the gap is confirmed |
| Q2 | What identifier may the rep receive to look up a specific employee? | (a): an employee number, in a separate field outside the chat, never sent to the LLM. Use a fictional identifier for the demo. The rep sees only what resolves the question | Confirmed as designed: `rep_contact`, write-only for the employee, shown only to the rep on the two kinds that need it (`profile_consistency`, `vehicle_identification`), excluded from the LLM view and from `GET /conversations/{id}`. The demo fixtures (DATA-13) get a fictional employee number per sample employee, clearly marked as fictional in `SUMMARY.md` |
| Q3 | Is the pension credit's 9,500 a fixed amount or a ceiling on the employee's own income? | A ceiling: `0.35 × min(pension, 0.07 × min(gross, 9,500))`, max 232.75/month | Confirmed. `QI = min(gross, 9,500)` everywhere in §4.3 and CALC-03. The pinning test (X18) has one correct value, 196, not two candidate values |
| Q4 | Do you approve the F1–F5 fallback list? | Approved, on the condition that each fallback is activated only with your explicit approval after a checkpoint shows deadline risk, and only after I explain its impact on required functionality | Unchanged from the proposal, now with the condition written into the checkpoint process itself (§7.1): I report the gap and the specific functionality each candidate fallback would reduce, you choose which (if any) to activate, and I do not activate one on my own judgement |
| Q5 | How to handle a non-catalogue current car with several matching CSV rows? | (i) Yes, conditionally: resolved for calculation purposes only when every remaining row agrees on **every field the calculation uses** (value of use and drive code). The exact vehicle identity stays unresolved and that uncertainty is shown, never hidden. A difference in any calculation-relevant field means asking the employee or escalating. (ii) Yes: the payslip's stated value of use may narrow candidates, but only as a filter over real CSV rows, never as a substitute for the CSV, and it must still resolve to agreement or escalate | §4.1 step 4 now states explicitly that `equivalent_candidates` is surfaced to the employee as "several matching vehicles; the calculation is the same for all of them," never silently collapsed into one key or treated as identity confirmation. Step 3's payslip-VoU filter is unchanged in mechanism (it was already CSV-only) but is now explicitly named as supporting evidence, not a value in itself |

### 6.3.1 Day-0 schedule flag (from Q1)
§7.1's full-scope estimate is **56 h**. Your stated budget is about 4 days of solo, AI-assisted work, which I am planning against as **32–40 h** (8–10 focused h/day), not 56 h. That is a **16–24 h gap, known before Phase 1 starts**, not a risk that might appear later. I am flagging it now rather than at the Phase 3 checkpoint, because waiting would mean reporting a known problem late. See §7.1 for the concrete plan: what the MVP (Phases 1–8, 50 h) requires, which phase is the designated first trim, and when I will come back to you with real pace data instead of this Day-0 estimate.

### 6.4 External dependencies
- Docker Desktop must be running for Postgres.
- An LLM API key is needed for live conversation (Anthropic, Gemini, OpenRouter or Groq, per `LLM_PROVIDER`). The default `LLM_PROVIDER=scripted` needs none; the automated tests are pinned to it whatever `.env` says (LLM-07). A configured live provider never falls back to scripted (LLM-02).
- npm and PyPI access for installing packages (Phase 1).

---

## 7. Phased Implementation Roadmap

**Ordering rationale.** Correct numbers come first (Phases 2–3), because everything else displays them. Persistence (Phase 4) is moved **ahead** of the frontend, unlike the suggested order, because the agent's resume semantics, the rep flow and refresh-survival all depend on DB state, and the frontend needs stable API contracts. The rep UI (Phase 7) comes after the employee UI because it reuses the same API client and is smaller.

Every phase ends with an **automated verification gate (§14)**, which is one documented command per phase, and needs your explicit approval before the next phase starts. Manual checks such as walk-throughs and demos are extra evidence, never the gate. At each boundary I report the commands run, their actual output, and any deviation.

### 7.1 Schedule and deadline protection

**Deadline (Q1).** The final is 2026-10-21. Today is 2026-10-18. No exact submission time is given, so I am treating **end of day 2026-10-20** as the internal target, with 2026-10-21 held as buffer for the final itself, not as a build day. **Please confirm or correct this assumption** — if the real deadline is later on the 21st, say so and I will recompute the budget below.

**Budget (Q1).** Your instruction was "about 4 days of solo development with AI tools." Two readings give different numbers, and the gap between them matters enough to show both rather than pick one silently:
- **Idealised:** 4 full days × 8–10 focused h/day = **32–40 h**.
- **Calendar-realistic:** today (2026-10-18) is already partly spent on this plan review, so it is a partial day (~4–6 h left); 2026-10-19 and 2026-10-20 are the only full days before the 2026-10-20 target above. That is **3 working days, not 4** → roughly **20–26 h**.

I am planning against **~28 h** as the working assumption (the middle of the two readings), and treating 40 h as an upside case if you can give more hours or if 2026-10-21 morning turns out to be usable too.

**The gap.** The full-scope estimate below is **56 h**. Against a ~28 h budget that is a **28 h gap — about half the plan**. Even against the optimistic 40 h case, the gap is 16 h. This is a known problem **before Phase 1 starts**, not a risk discovered mid-build, and it is bigger than the F1–F5 fallbacks (Q4) can close on their own: F1–F5 together recover roughly **8–10 h** (they trim reliability machinery and test breadth, not a phase's core work). If the lower end of the budget holds, closing the gap will require trimming inside the phases below, not just the fallback list — and any cut beyond F1–F5 needs your explicit, fresh approval; it is not pre-authorised by Q4.

| Phase | Estimate (h) | Cumulative (h) | Demo-able after this phase |
|---|---:|---:|---|
| 1 Foundations | 3 | 3 | — |
| 2 Config and data | 5 | 8 | — |
| 3 Engine | 7 | 15 | Engine CLI and tests reproduce §10 |
| 4 Persistence and API | 8 | 23 | API via OpenAPI UI |
| 5 Agent | 11 | 34 | Scripted conversation via API |
| 6 Employee screen | 7 | 41 | **Employee chat plus comparison (core demo)** |
| 7 Rep screen | 4 | 45 | **Full employee → rep → resume demo** |
| 8 E2E | 5 | 50 | Proven end to end |
| 9 Hardening | 4 | 54 | — |
| 10 Docs finalisation | 2 | 56 | All deliverables |

MVP alone (Phases 1–8) is 50 h — already above even the optimistic 40 h case. Phases 9–10 (+6 h) are not the only flex; they are just the *first* one, because Phase 9 is the plan's only H-type (non-mandatory) phase.

**Trim order, if a checkpoint confirms the gap is real** (worst cut last, and each step only with your go-ahead and a stated impact, per Q4):
1. Phase 9 fallback **F5** (hardening reduced to SEC-05/SEC-06; axe, latency measurement and deep log-redaction tests documented as unverified limitations, not performed). Saves ~2–3 h. Impact: NFR-01/SEC-04 become documented gaps, not failures — no SPEC deliverable is dropped.
2. Phase 8 fallback **F4** (fewer per-scenario Playwright E2Es; the dropped scenarios stay covered at the API/agent level, just not through the browser). Saves ~2–3 h. Impact: less end-to-end proof for the dropped scenarios, same correctness evidence.
3. Phase 5 fallbacks **F1–F3** (single-attempt continuation, no guard regeneration step, SEC-08 payload check on the golden flow only). Saves ~3–4 h combined. Impact: less resilience under LLM failure and a narrower adversarial-payload check; the deterministic recompute and the core guard behaviour are unaffected.
4. **If still short:** this means the MVP itself (Phases 1–8) needs a scope cut, not just these fallbacks. I will stop at the first checkpoint that shows this, name the specific cut I'd propose (for example, fewer non-reference exploratory tests in §10's X-series, or combining Phase 6/7 UI work more tightly), and wait for your decision. The never-cut list below stays fixed regardless.

Rules that protect the mandatory deliverables:
- **Documents are never left to the end.** `README.md` (setup, run, test commands) and `SUMMARY.md` (works / limitations / pilot needs / data sources, including the fictional employee numbers from Q2 and this schedule assumption) are created in Phase 1 and updated at every gate (§14). Phase 10 only finalises and dry-runs them.
- **Checkpoints.** Because the gap is already visible at Day 0, the **Phase 1 gate itself is the first checkpoint** (cheap: ~3 h in, and it gives real elapsed-time data instead of this estimate). Phases 3, 5 and 7 remain checkpoints too. At each one I compare actual vs. estimated hours and report the updated projection against the 2026-10-20 target; if it's at risk, I propose the next unused trim from the order above and apply it only with your go-ahead.
- **Never cut:** the engine and the §10 golden tests, eligibility rules, the CSV lookup, the rep flow with deterministic resume, refresh survival, the Hebrew UI fields of UIE-02, or the DEL-01..07 deliverables.

### Phase 0: Plan approval *(current)*
Deliverable: `PLAN.md`. Gate met: Q1–Q5 are answered (§6.3) and the 2026-10-20 deadline assumption (§7.1) is confirmed. **Phase 0 is complete.**

### Phase 1: Foundations
- **Goal:** a runnable skeleton with quality tooling; no business logic.
- **Tasks (in order):**
  1. `.gitignore`, `.env.example`, `README.md` and `SUMMARY.md` skeletons.
  2. `docker-compose.yml` with `postgres:16` and a healthcheck. It uses a named volume, not a bind mount, so the Hebrew path is never passed to Docker.
  3. `backend/pyproject.toml` (pinned deps, ruff, mypy, pytest); `app/main.py` and `settings.py`; `GET /api/health` (static for now); `tests/unit/test_no_business_literals.py` (DATA-10); `tests/test_no_secrets.py`, which scans the working tree, excluding `.env`, `.venv` and `node_modules`, for key patterns such as `sk-ant-`, `ANTHROPIC_API_KEY=` followed by a value, and private-key headers.
  4. `frontend/` Vite React-TS (strict), ESLint, Vitest (`"test": "vitest run"`, non-watch), RTL `index.html`.
  5. `scripts/check.ps1`: the single gate command. It runs each check below in order, stops on the first non-zero `$LASTEXITCODE`, and takes `-Phase N` to include the suites that phase adds (§14). Paths are built from `$PSScriptRoot` with `Join-Path`, so the Hebrew path is always quoted.
  6. Update `CLAUDE.md` with the real commands.
  7. Give you git init and commit instructions.
- **Commands (Windows PowerShell 5.1, the shell on this machine).** PowerShell 5.1 has no `&&`, so these are run one per line. The venv's `python.exe` is called directly instead of `Activate.ps1`, so nothing depends on the execution policy (verified: `LocalMachine = RemoteSigned`). Run from the repo root:
  ```powershell
  docker compose up -d db
  python -m venv backend\.venv
  .\backend\.venv\Scripts\python.exe -m pip install -e ".\backend[dev]"
  .\backend\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --app-dir backend
  npm --prefix frontend install
  npm --prefix frontend run dev
  powershell -NoProfile -File scripts\check.ps1 -Phase 1
  ```
  `check.ps1 -Phase 1` runs `python -m ruff check backend`, `python -m mypy backend\app`, `python -m pytest backend\tests`, `npm --prefix frontend run typecheck`, `npm --prefix frontend run lint` and `npm --prefix frontend test`. Each command is executed and its output reported in this phase, so the README and CLAUDE.md contain only commands that ran on this machine.
- **Acceptance:** `scripts\check.ps1 -Phase 1` exits 0. It covers lint, typecheck, the empty test suites, the literal scan and the secret scan. `GET /api/health` returns 200; `docker compose ps` shows the DB as healthy; a Vitest test asserts `<html dir="rtl" lang="he">`.
- **Covers:** SEC-01, NFR-02, API-03 (partial), DATA-10 (literal-scan test), DEL-06, plus the README/SUMMARY skeletons (DEL-03/05, maintained from here on).
- **Risks:** Hebrew-path quoting on Windows; Docker not running. Next-phase prerequisites: green toolchain and your approval.

### Phase 2: Configuration and data access
- **Goal:** validated rules and every external data file loaded into typed, read-only lookups.
- **Tasks:**
  1. `RulesConfig` pydantic schema plus `config/rules.json` with the approved additions.
  2. `vou_csv.py`: cp1255 load, strip, 5-key index, column-count and row validation, `search()` with narrowing filters.
  3. `vehicle_resolution.py`: the §4.1 resolution steps → `resolved` (single key) / `equivalent_candidates` (Q5(i): calculation-equivalent, identity uncertainty preserved and surfaced) / `ambiguous(distinguishingAttributes)` / `not_found`.
  4. `catalogue.py` and `occupations.py` (openpyxl; codes kept as strings).
  5. Startup cross-validation: catalogue ↔ CSV, every catalogue group exists in the budgets, family cars exist, and regular cars above their group budget are flagged (A14).
  6. Wire the loaders into the FastAPI lifespan; health reports `dataLoaded` and any A14 warnings.
- **Tests:**
  - Load counts; ATTO 3 vs. type 2; all 20 VoU values; drive mapping; leading zeros; missing key → typed error; bad config / encoding / columns → fail fast; alternate config fixture.
  - Resolution on the real CSV (DATA-11):
    - CAR-13 with year 2025 → `00446`.
    - CAR-09 with year 2024 → not a catalogue match.
    - MAZDA 3 2025 → ambiguous (6), with `listPrice` among the distinguishing attributes; narrowing by 179,900 → `00446`.
    - COROLLA CROSS 2025, price 182,990 → `equivalent_candidates` (`00296`, `00575`, `00646`; VoU 4,070, drive 1).
    - BYD DOLPHIN 2024, price 149,990 → `equivalent_candidates` (VoU 2,560, drive 3).
    - Narrowing by a payslip VoU of 4,570 on MAZDA 3 2025 → `00446` (Q5(ii): the payslip value only filters real CSV rows).
    - An unknown name → `not_found`.
  - A14: a fixture with a regular car above budget → warning, and the car is not offered.
- **Acceptance:** `scripts\check.ps1 -Phase 2` exits 0; startup measured under 5 s.
- **Covers:** DATA-01..12, DATA-10 (data side).
- **Risks:** memory and time for the CSV (measured); Excel layout changes in a pilot (validated headers).

### Phase 3: Calculation and eligibility engine (the core)
- **Goal:** a pure, deterministic engine that reproduces every reference value.
- **Tasks:**
  1. `money.py` (Decimal context, `to_display`).
  2. `models.py`: EmployeeProfile; the `Scenario` union (`CarScenario` / `WaiverScenario` / `NoCarScenario`), used for **both** today and alternatives (BR-15); NetBreakdown; ComparisonResult.
  3. `net_calc.py`: one `scenario_net()` (§4.3) for every scenario. The pension-credit QI is `min(gross, incomeCeiling)` (Q3).
  4. `gross_up.py` (§4.4, both methods), applied to any electric `CarScenario`.
  5. `eligibility.py` (§4.2; BR-13 `check_profile_consistency`; BR-16 catalogue-only alternatives).
  6. `comparison.py` (today vs. N alternatives; statuses `ok` / `ineligible` / `missing` / `pending_rep`; display diff rule).
  7. `explain_he.py`: the only source of reason and explanation texts. Two-line templates modelled on the `חישובים.למה` / `סיבה` columns, with every number rendered from config or engine output (L4).
  8. `missing.py` (required fields per scenario; the occupation is always required).
  9. `rep_answers.py`: pydantic answer models per kind and a pure `apply_rep_answer(state, question, answer, lookups)` (UIR-02). Vehicle lookups are passed in, so the module stays pure.
  10. Sample-employee fixtures.
- **Tests:**
  - Golden tests for all of §10.
  - Today-scenario tests X15–X17 (§10): an electric car today, a family car today, and a non-catalogue electric car today.
  - Bracket, NI and ceiling boundaries; tax floor; pension-credit low salary; the Q3 pinning test (gross 8,000 at 7.5% → 196).
  - Gross-up exactness, including across a bracket boundary, for today and alternative scenarios.
  - `method=gross`.
  - Eligibility matrix (4×4 groups, family 3/4 children, waiver for every occupation); BR-13 states (`missing` / `not_in_table` / `mismatch` / `consistent`); BR-16 (non-catalogue alternative rejected).
  - Reason texts equal §4.2 exactly; the family text renders P from `gapSplitEmployee` (a fixture with 0.4 gives "40%").
  - `apply_rep_answer` per kind: the correct target is filled with source `rep_answer`; `free_text` changes no input.
  - BR-14 group ב waiver; pending participation; determinism (repeat and hash).
  - hypothesis properties: net is monotone non-increasing in VoU, and elec gain is always 250 for every scenario.
- **Acceptance:** `scripts\check.ps1 -Phase 3` exits 0. That covers: 100% of the reference values match; X15–X17 pass; branch coverage of `domain/` ≥ 95% (`pytest --cov=app/domain --cov-branch --cov-fail-under=95`); `mypy --strict backend\app\domain` is clean; the literal scan passes.
- **Covers:** BR-01..16, CALC-01..13, DATA-13, UIR-02 (domain side).
- **Risks:** a discrepancy with the reference is a **stop-and-report** event, never adjust expected values.

### Phase 4: Persistence and REST API (deterministic paths)
- **Goal:** state survives restarts; every non-LLM endpoint works and is documented.
- **Tasks:**
  1. ORM plus the first Alembic migration (§5.4).
  2. Repositories with optimistic locking, the turn-lease primitives (acquire, fenced commit, release), and the conditional rep-answer update (PER-05).
  3. Routers: conversations (create, get, profile PATCH including the current situation, compare), catalogue, occupations, vehicles (lookup and search with narrowing), rep (list, get, typed answer with token auth). `rep-contact` is included (Q2).
  4. Error envelope and handlers.
  5. Calculation audit rows.
  6. `docs/API.md`; OpenAPI export.
- **Tests:**
  - API tests on real Postgres (test DB via compose) covering every endpoint and the 401/404/409/422 paths.
  - `tests/integration/test_migrations.py` (up → down → up).
  - Typed rep answers per kind:
    - valid → target filled, recomputed, status recalculated;
    - wrong-kind payload, a negative amount, a key not in the CSV, an unknown group or occupation, or an empty free-text note → 422;
    - double answer → 409;
    - a `free_text` answer leaves the comparison unchanged and the status `active`.
  - The rep payload per kind contains exactly its allow-listed fields and no salary fields. `rep_contact` (Q2) appears only for the two kinds that need it and never in `GET /conversations/{id}`.
  - `compare` with a non-catalogue key → 422 (BR-16).
  - PER-05 concurrency tests with parallel DB connections: a claim race has one winner; a stale-token write is rejected; a duplicate `continuation_for` is rejected; two simultaneous rep answers give one 200 and one 409.
- **Acceptance:** `scripts\check.ps1 -Phase 4` exits 0 (includes the Postgres-backed suites and `npm --prefix frontend run gen:api` with no diff against the committed types). OpenAPI contains every endpoint; a refresh (re-GET) returns identical state (test).
- **Covers:** PER-01..05 (PER-05 primitives), API-01..03, UIR-02/04/05 (backend), AGENT-07 (deterministic part), DATA-12 (rep side), SEC-02/03.

### Phase 5: Agent and tools
- **Goal:** a Hebrew conversational agent that collects only missing data, calls tools, escalates, and resumes.
- **Tasks:**
  1. `LLMPort` protocol.
  2. `ScriptedProvider`.
  3. Concrete provider (A22) behind env flags.
  4. Tool definitions and handlers (lookup VoU, resolve current vehicle, list catalogue, check eligibility, update profile, compare, ask representative). `ask_representative` accepts only a deterministically blocked kind and target (§5.5 step 2).
  5. Orchestrator loop with step cap and persistence of each step.
  6. Hebrew system prompt (no guessing, no arithmetic, gender-neutral, concise).
  7. Output guard (SEC-07), and `explain_he` templates for comparison summaries in chat.
  8. Message redactor and compact LLM view of tool results (SEC-08).
  9. Resume flow (§5.5): fenced continuation, sweeper, attempt cap with a template fallback (PER-05).
  10. `POST /messages` wired, including 409 `CONVERSATION_BUSY`.
- **Tests:**
  - Scripted end-to-end conversations for all 6 employees plus a group-ב waiver and a field-role waiver refusal.
  - Missing-field questioning order; the occupation is asked once for a car scenario, with no escalation.
  - Current car: "MAZDA 3" offered as CAR-13 first; a non-catalogue car goes through narrowing questions, and the bot never states a VoU before the car is resolved.
  - Group/occupation mismatch: the employee is asked first; a correction → no rep question; kept → a `profile_consistency` question.
  - A non-catalogue alternative → explanation plus catalogue, with no net (BR-16).
  - `ask_representative` called with a kind or target that is not blocked → the tool rejects it.
  - "Please just estimate" refusal.
  - Escalation creates a question and a `waiting_for_rep` status (a `free_text` question does not).
  - Rep answer per structured kind → deterministic recompute → follow-up message; the recompute still happens when the provider fails.
  - SEC-07 adversarial tests, and zero false positives on the golden transcripts.
  - SEC-08 outbound-payload tests with a recording provider, and redactor tests.
  - PER-05 continuation tests: two concurrent continuations → one LLM call and one follow-up; polling `GET` triggers no LLM call; employee message during a continuation → 409; provider fails 3 times → template follow-up; an expired lease with `pending_continuation` set → the sweeper completes it.
  - Manual live smoke test with a real key: transcript reviewed by you.
- **Acceptance:** `scripts\check.ps1 -Phase 5` exits 0, running the scripted suite with no network. No ungrounded amount or verdict phrase reaches the employee in any scripted test. Extra evidence, not the gate: a live smoke for E-001 yields the correct table (the numbers come from the engine), with the guard's violation count reported.
- **Covers:** AGENT-01..11, BR-11/12/13/16 (agent side), UIR-03 (backend), DATA-11/12 (agent side), SEC-07, SEC-08 (backend), PER-05.
- **Risks:**
  - LLM mis-extracting numbers from Hebrew free text. Mitigation: the SEC-07 grounding check on `update_profile`, the ProfileCard confirmation in Phase 6, and the extracted values echoed back.
  - Guard false positives on legitimate text. Mitigation: normalisation, plus the zero-false-positive check on the golden transcripts.
  - Residual risk: a grounded number attributed to the wrong car is not caught by the guard. This is why comparison summaries come from templates.

### Phase 6: Employee screen
- **Goal:** a usable Hebrew RTL employee experience.
- **Tasks:**
  1. Generated API types and a fetch client.
  2. `EmployeeChatPage` (conversation ID in the URL).
  3. `ChatPanel`.
  4. `ProfileCard` (view and correct) with `CurrentCarPicker`: catalogue first, then CSV search with narrowing fields (DATA-11).
  5. `ComparisonTable` (every UIE-02 field, statuses, two-line explanation, expandable breakdown, with today's electric bonus or family share shown when present).
  6. `AlternativePicker` (allowed catalogue plus waiver).
  7. `PendingBadge` and polling.
  8. Hebrew strings in one module.
  9. Privacy notice line (SEC-08) and busy handling: input disabled while `busy`; a 409 shows a "רגע, אני עוד עונה" message.
  10. An employee-number field (Q2) with its consent line, shown only when the backend reports `missing(rep_contact)`.
- **Tests:**
  - Component tests rendering each reference comparison from fixtures, plus X15 (today's electric bonus visible).
  - Pending state; ineligible reasons; formatting; notice rendered; busy state.
  - `CurrentCarPicker`: CAR-13 saves the key; 6 candidates show the narrowing fields and save nothing; `equivalent_candidates` saves and displays "several matching vehicles; the calculation is the same for all of them" rather than one key (Q5(i)).
  - The employee-number field (Q2) appears only on `missing(rep_contact)` and is never echoed into the chat.
- **Acceptance:** `scripts\check.ps1 -Phase 6` exits 0 (Vitest, typecheck, lint). Extra evidence, not the gate: a manual walk-through of E-001 in the browser matches §10.
- **Covers:** UIE-01..08, DATA-11 (UI), SEC-08 (UI), PER-05 (UI).
- **Implementation notes (2026-10-20), deviations from the task list above:**
  - *Backend contract extension (additive, no engine change).* The Phase 4 `alternativeResults` lacked UIE-02's cost vs. budget, participation and its source, value of use and the electric/maintenance amounts, so the UI could only show them by computing them itself (forbidden by §5.2). Each scenario now carries `facts`, a `status` (§3.2 BR-11/BR-13 states) and its `breakdown`; the conversation carries `groupBudget`, `familyTrackEligible` and `repContactRequired`; open questions carry their target `scenario`. Documented in `docs/API.md`.
  - *BR-11 gap partly closed.* An alternative targeted by an open participation question is now `pending_rep` with no net in the REST response (Phase 5 had documented this as a gap). The agent's own `compare` tool view is unchanged.
  - *BR-13 stricter.* An unconfirmed group/occupation conflict now returns `eligible: null` (no verdict) instead of `false`; one Phase 4 test assertion was updated accordingly.
  - *Q5(i) storage.* `resolved_vehicle` gained `equivalentKeys`, so an `equivalent_candidates` current car keeps all its keys (validated: same value of use and drive code) instead of being collapsed to one.
  - *UI fixtures are generated.* `backend/tests/api/test_ui_fixtures.py` builds the component-test fixtures through the real API and fails on drift, rather than hand-written JSON.
  - *Gate.* `check.ps1 -Phase 6` adds `npm run build`.

### Phase 7: Representative screen and continuity
- **Goal:** the rep answers in the UI and the employee's view resumes, including after a refresh.
- **Tasks:**
  1. `RepDashboardPage` (token entry kept in sessionStorage).
  2. `QuestionList` (open first, oldest first, auto-refresh).
  3. `AnswerForm` with a kind-specific input and a note field:
     - amount for `participation_amount`;
     - `VehicleKeyPicker` over the candidate list and the CSV search for `vehicle_identification`;
     - group and occupation selects for `profile_consistency`;
     - note only for `free_text`.
  4. Answered-state display.
  5. Employee page reacts to the answer.
- **Tests:**
  - Component tests (Vitest + RTL, API mocked):
    - `QuestionList` shows only open questions, oldest first, and refreshes on its interval (fake timers).
    - For each kind, `AnswerForm` renders the right input. It blocks a negative or empty amount, blocks submitting with no vehicle picked, offers only `groupOrder` groups and table occupations, and requires a non-empty note for `free_text`.
    - A server 422 is shown in Hebrew next to the field.
    - A 401 clears the token and shows the token prompt.
    - A 409 shows "השאלה כבר נענתה" and refreshes the list.
    - The answered state is displayed.
    - The context panel renders only the allow-listed fields it receives.
  - Backend integration (pytest, Postgres, scripted provider) for each structured kind: create the question → answer through the rep API → the employee's `GET /conversations/{id}` shows the updated comparison, the source label `rep_answer`, and exactly one follow-up message. A second GET (a refresh) returns identical state.
- **Acceptance:** `scripts\check.ps1 -Phase 7` exits 0 (Vitest, typecheck, lint, and the integration suite). Extra evidence, not the gate: a manual two-tab demo.
- **Covers:** UIR-01..05, UIE-06.
- **Implementation notes (2026-10-20), deviations and gaps closed:**
  - *Component split.* `RepDashboardPage` (token prompt, tabs, URL `?q=`), `QuestionList`, `RepQuestionPanel` (detail, 401/409 handling, answered state), `QuestionContext`, `AnswerForm`, `VehicleKeyPicker`. No router library: `/rep` is chosen by path. The list has an "answered" tab besides the open list.
  - *Rep-answer event (§5.5 step 3).* The answer endpoint now appends an `event` row `{type: "rep_answer", questionId, kind, text}` in the answer's own transaction; `text` comes from `describe_rep_answer()` in `domain/rep_answers.py`. Before this, a `free_text` note never reached the employee (X20 was unmet); the employee chat now shows the rep's words, and the employee page also polls while any question (including `free_text`) is open.
  - *Source labels (UIR-02 "source rep_answer").* Today's participation answered by the rep was reported as `employee`. Added server-owned `participationSource` (current car), `identificationSource` (resolved vehicle) and `groupSource` (profile). Employee/agent writes go through `carry_*` helpers in `state_schemas.py`: client-sent sources are ignored, and a rep label survives only while its value is unchanged. The fields are optional in the OpenAPI schema (no `default`), because openapi-typescript would otherwise make them required on input.
  - *UIR-05 contexts.* `participation_amount` now carries `carLabel` and `group`; `vehicle_identification` carries `statedName`, `statedRegYear`, `candidateCount` and up to 25 `candidates` (the rep picker needs them).
  - *Agent bug fixed: cross-turn vehicle escalation.* `ask_representative(vehicle_identification)` accepted only a failed search from the same turn, but the scripted flow (and §5.5 step 2, "after the employee could not narrow it") escalates in a later turn, so it was always rejected with `NOT_BLOCKED`. The orchestrator now replays persisted tool rows (`failed_vehicle_search_from_history`) to seed the blockage until a later resolution or current-situation write supersedes it.
  - *Contract additions.* Rep detail: `scenario`, `answer`, `answerNote`; rep list: `scenario`, `answeredAt`, and `status` validated (422 on an unknown value); new `GET /api/groups` (`groupOrder` + budgets) for the group select.
  - *Tests.* `backend/tests/api/test_rep_resume_flow.py` is the plan's per-kind integration suite (through the real agent with the scripted provider). It lives under `tests/api/` to reuse that directory's `client` fixture. The UI fixture generator gained a `repAnswered` case built through the real rep API.

### Phase 8: End-to-end validation and scenario verification
- **Goal:** proof that the whole system meets the spec.
- **Tasks:**
  1. Playwright golden flow with the ScriptedProvider: employee chat → escalation (employee disputes the catalogue participation, as in the SPEC script) → rep answers in a second page → employee sees the updated table. Refresh at each step. With two employee tabs polling during the rep answer, exactly one follow-up message appears.
  2. One E2E per scenario type: car → EV, family, waiver → car, car → waiver, ineligible higher group, field-role waiver refusal, and EV today → EV (X15). Also one where the scripted provider emits a fabricated amount and the employee sees the template fallback, not the number.
  3. One E2E for a `vehicle_identification` escalation: an ambiguous current car → the rep picks a key in `VehicleKeyPicker` → the employee's table updates, and survives a refresh.
  4. Full regression run.
  5. Hebrew UX review checklist.
- **Acceptance:** `scripts\check.ps1 -Phase 8` exits 0. It runs every earlier suite plus `npx --prefix frontend playwright test`, which asserts the 6 reference values in the UI. The §11 checklist is ticked with evidence. The Hebrew UX checklist is extra evidence, not the gate.
- **Covers:** DEL-01, BR-14, UIR-03/04, NFR-03.
- **Implementation notes (2026-10-21), deviations and defects found:**
  - *Harness.* `frontend/playwright.config.ts` starts two servers on their own ports (8100/5180, never the dev servers): `backend/tests/e2e/server.py` (the real app on a dedicated `fleetwise_e2e` database, migrated and emptied on every run, rep token from `E2E_REP_TOKEN`) and a production build served by `vite preview` with the same `/api` proxy. One worker, no retries: the backend, the database and the rep's question list are shared, and a retry would hide flakiness. The gate runs `npm --prefix frontend run test:e2e` (a `playwright test` script) instead of `npx --prefix frontend playwright test`, because npm sets the working directory the config needs.
  - *Fabricated-amount E2E.* The shipped ScriptedProvider never fabricates, so the E2E server installs a test-only wrapper (`backend/tests/e2e/provider.py`, unit-tested in `test_e2e_provider.py`) that, on one fixed employee phrase, answers with an ungrounded amount, on the guard's retry too. Everything else is delegated to the ScriptedProvider unchanged, and production code paths are untouched.
  - *Assertions.* Every expected amount, reason and "למה" line is written out from SPEC.md, not read from the app. UI labels come from `strings.he.ts`. The API is read only for things the screen does not show (question IDs, the count of `continuationFor` rows) and is never used to change state.
  - *Defect 1 (fixed, regression tests in `tests/agent/test_scripted_provider.py`).* `ScriptedProvider._compose_reply` built its reply from the latest `compare` result in the whole history before looking at the current turn. After an escalation the advisor therefore repeated the disputed alternative's net in the chat (X9/BR-11 violation in the offline demo) and never said the rep was asked; after a CSV search or a `MISSING_REP_CONTACT` rejection it re-asked "what is your car". The reply now follows the current turn's latest tool call. The narrowing question also showed English attribute identifiers (`listPrice`), which are now Hebrew.
  - *Defect 2 (fixed, Vitest tests in `CurrentCarPicker.test.tsx`).* After the rep identified a non-catalogue car, today still needed the employee's participation (never defaulted), but the screen had no way to enter it: "שינוי" restarts identification and would drop the rep's identification. `CurrentCarPicker` now shows a participation-only field when today's car is settled and its participation is missing. It PATCHes the same car, so `identificationSource: rep_answer` is kept (the backend rule from Phase 7).
  - *Scope of task 2.* The car → EV, family, waiver → car and car → waiver scenario types are the six reference employees (`reference-employees.spec.ts`), so they are not duplicated. `scenarios.spec.ts` adds the ineligible higher group (X1), the field-role waiver refusal (X4), EV today → EV (X15), the fabricated amount (SEC-07) and recomputing from the alternative picker.
  - *Hebrew UX review.* `docs/HEBREW_UX_CHECKLIST.md`, extra evidence only (not the gate).

### Phase 9: Hardening
- **Tasks:** SEC-04 log redaction; SEC-05 limits and CORS; SEC-06 LLM fault handling; NFR-01 accessibility (axe) and responsive layout; AGENT-12 latency measurement; startup diagnostics; consistent Hebrew error messages.
  - *UX findings from Phase 8 (`docs/HEBREW_UX_CHECKLIST.md`):*
    1. Format profile-card numbers consistently: `18,500` instead of `18500.0`, `6` instead of `6.0`.
    2. Format monetary amounts in the advisor chat consistently, with thousands separators: `11,032 ₪` instead of `11032 ₪`.
    3. Replace internal car IDs such as `CAR-10` in rep-facing question titles with user-friendly car names, e.g. `ATTO 3 (2025)`.
- **Acceptance:** `scripts\check.ps1 -Phase 9` exits 0. It includes the SEC-04/05/06 tests and a Playwright + `@axe-core/playwright` test that fails on any serious or critical violation on both screens at 375 px and 1440 px. p95 turn latency is measured with the live provider and reported (AGENT-12 is H, so it is reported, not gated). The gate also includes tests for the three Phase 8 UX findings:
  1. The profile card shows every amount, rate and count in display format (for example `18,500`, `0`, `6`, `2.75`), never as a raw decimal string like `18500.0`.
  2. Every monetary amount in advisor chat text uses thousands separators (for example `11,032 ₪`, `+661 ₪`), matching the comparison table, and the SEC-07 guard still accepts the grounded, formatted amounts.
  3. No rep-facing question title or context shows an internal car ID such as `CAR-10`; the rep sees the car name (for example `ATTO 3 (2025)`).

  The three items in `docs/HEBREW_UX_CHECKLIST.md` are then ticked.
- **Implementation notes (2026-10-21), decisions and defects found:**
  - *SEC-04.* `app/logging_config.py`: the app's own lines are IDs, counts and event types only (`agent_turn`, `agent_llm_error`, `agent_tool_rejected`, `continuation_attempt`, `unhandled_error`, `database_unavailable`, `startup_*`). A `RedactingFilter` on every handler (uvicorn's included) reuses the SEC-08 redactor, keeps UUIDs intact, and prints a traceback's frames (file, line, function) without the exception message or source lines. *Defect (pre-existing, fixed):* `alembic/env.py`'s `fileConfig` disabled every existing logger whenever migrations ran in-process (the test suite, the E2E server), so app logs there were silently lost. *Defect (found by the live latency run, fixed):* the redactor replaced 9-digit runs inside conversation UUIDs.
  - *SEC-05.* Field bounds in `api/state_schemas.py`/`api/schemas.py`/the vehicle routes (sanity limits, not business rules, so outside `domain/` and the DATA-10 scan); a whitespace-only message is rejected; `BodySizeLimitMiddleware` (413 on a declared `Content-Length` above `MAX_REQUEST_BODY_BYTES`; chunked bodies are a documented pilot item for the reverse proxy); CORS limited to the listed origins, methods and headers, no credentials, `*` refused at startup. *Security defect (fixed):* with `REP_ACCESS_TOKEN=` blank (as `.env.example` ships it), an empty `X-Rep-Token` header matched. A blank token now stops startup, an empty header is always refused, and the comparison is constant-time.
  - *SEC-06.* Distinct Hebrew replies for an LLM failure/timeout/empty reply (`LLM_UNAVAILABLE_TEXT`; previously the guard's text was reused), the time budget and the step cap. *Defect (fixed):* a tool argument of the wrong shape raised out of the handler, failed the request and left the turn lease held, so the conversation answered 409 for 90 s. `execute_tool` now returns `INVALID_ARGUMENTS` (with the field names) to the model, and `post_message` releases the lease on any failure. The previously untested "provider fails until the template follow-up" path now has a test.
  - *AGENT-12.* `AGENT_TURN_BUDGET_SECONDS` (default 60): no LLM call starts after it. Startup checks timeout < budget and budget + timeout < lease. `backend/tests/perf/latency.py` measures turns through the real app. *Live result (Gemini `gemini-2.5-flash`, free tier, 18 turns, 8 s pause between turns):* p50 2.8 s, p95 14.2 s, max 14.2 s, but 12 of 18 turns were the outage fallback (HTTP 429 quota), and no conversation reached its reference net. Over the 6 answered turns: p95 = max = 12.4 s. Reported, not gated, and not a valid healthy-provider figure; a paid-account re-run is a pilot item.
  - *Startup diagnostics.* `app/startup_diagnostics.py`: fail-fast settings checks, warnings for an unreachable or unmigrated database (named by host:port/db, never the password) and for the development rep token, and a `startup_ready` summary line with the data-load time.
  - *Errors.* One Hebrew envelope for 404/405/413/500/503 (`NOT_FOUND`, `METHOD_NOT_ALLOWED`, `PAYLOAD_TOO_LARGE`, `INTERNAL_ERROR`, `DATABASE_UNAVAILABLE`); previously Starlette's English defaults. The 401 text now uses the screen's own term ("קוד הגישה לנציג").
  - *NFR-01.* `frontend/e2e/accessibility.spec.ts` (`@axe-core/playwright` 4.14): WCAG 2.1 A/AA, serious or critical fails, both screens empty and populated, at 375 px and 1440 px, plus the dark theme at 1440 px (beyond the plan), and no sideways page scroll. One violation was found and fixed: the scrollable chat log was not keyboard-focusable. It disputes EV3, not ATTO 3, because `rep-escalation.spec.ts` finds its own question by title in the shared database.
  - *UX findings.* Chat amounts are regrouped by `agent/amount_format.py` after the guard, so the guard's input is unchanged; the system prompt asks for the same format. The rep context no longer carries `choice`.
  - *Gate.* No new `check.ps1` step: the new tests run in the existing pytest and Playwright steps. The OpenAPI export changed (input bounds), so the no-diff step passes only once the regenerated `docs/openapi.json` is staged.

### Phase 10: Documentation and deliverables
- **Tasks:**
  1. README with setup from a clean clone, running, tests, env vars, and data-file swap instructions.
  2. `docs/API.md` in sync with OpenAPI.
  3. `SUMMARY.md`: what works, limitations, pilot needs, script, rules table, data sources available vs. pending, and the LLM data flow with pilot privacy prerequisites (SEC-08).
  4. Final `CLAUDE.md`.
  5. Sample `.env.example` and `config/rules.json` with no secrets.
  6. Git handoff instructions.
- **Acceptance:** `scripts\check.ps1 -Phase 10` exits 0. This is the full suite, including `test_no_secrets` and `gen:api` with no diff. In addition, a clean-copy dry run: the repo is copied, without `.venv`, `node_modules` or `.env`, to a fresh folder under the same Hebrew-named parent, and the README commands are executed in order there until `check.ps1` passes. The output is reported.
- **Implementation notes (2026-10-21), decisions and defects found:**
  - *README.* Rewritten for a reader starting from a clean clone: setup in order (clone → Postgres → venv → npm → Playwright → `.env` with a chosen `REP_ACCESS_TOKEN` → migrations → gate), running, a demo table with the tested chat phrasings for all six reference employees and the escalation, every env var, rules-config additions, data-file swap with what startup validates, the LLM provider, the gate's steps and what each suite covers, logs, troubleshooting (new: the empty-token startup error, a port-5433 conflict between two copies, busy E2E ports). The per-phase history moved out; it stays in this file and in git.
  - *API.md (task 2).* Seven HTTP error codes the API returns were undocumented: `CORRUPT_CONVERSATION_STATE`, `REG_YEAR_MISMATCH`, `CATALOGUE_CAR_NOT_IN_CSV`, `REP_QUESTION_NOT_FOUND`, `INVALID_ANSWER`, `INVALID_QUESTION_TARGET` and the framework fallback `HTTP_ERROR`. They are now documented, with per-endpoint error tables for PATCH and the rep answer. *New check:* `backend/tests/test_api_docs_sync.py` fails if `docs/API.md` and `docs/openapi.json` list different endpoints, or if `app/api` raises an error code `API.md` does not name (the scan has its own guard test so it cannot pass vacuously). It runs inside the existing pytest step; no new `check.ps1` step.
  - *SUMMARY.md and DEL-07 (task 3).* SUMMARY is now the short deliverable SPEC asks for, in Hebrew and English: what works, the LLM data flow and the pilot privacy prerequisites (SEC-08, A25), limitations, what a pilot needs. *Deviation (structure only):* the script, the rules table, data sources (available vs. pending) and the deliverables index are in a new `docs/GUIDELINES.md` (Hebrew), matching SPEC's own split between "קובץ ההנחיות" and "סיכום קצר" (A18 allows `SUMMARY.md`/docs); SUMMARY links to it.
  - *Defect (clean-checkout, fixed).* `.env.example` ships `REP_ACCESS_TOKEN=` empty (Phase 9: an empty token stops startup, and a 10+ character value would trip the SEC-01 scan). Following the README therefore means choosing a code, but 25 tests in `test_rep_api.py` hard-coded `dev-rep-token` and every other API test read the token from `.env`: any chosen code broke the suite. `tests/conftest.py` now pins `settings.rep_access_token = "test-rep-token"` next to the LLM pin, `test_rep_api.py` uses `REP_HEADERS`, and `test_api_hardening.py` asserts the pin.
  - *Defect (rep → resume, fixed).* Found while checking SUMMARY's limitation on the agent's `compare` tool: it rebuilt the alternative list without `participationOverride`, so after a rep answered 350 for ATTO 3, asking about ATTO 3 again in chat silently restored the catalogue 300 (11,693 instead of 11,643) and dropped the `rep_answer` label (UIR-02, BR-11). The frontend already preserved overrides (`viewModel.ts`); the tool now does the same. Regression test `test_re_asking_about_a_car_keeps_the_rep_answered_participation` (`tests/api/test_rep_resume_flow.py`), confirmed failing without the fix.
  - *Config (task 5).* `config/rules.json` differs from the supplied JSON only by the three documented additions and the two `note` texts that mention them (checked by a key-by-key diff); no secrets. `.env.example`: every key empty or a non-secret default; its `REP_ACCESS_TOKEN` comment now says to choose a code.
  - *CLAUDE.md (task 4).* Status, the `.env` setup step and the `-Phase 10` gate command.
  - *Clean-copy dry run, defects found (fixed in README and CLAUDE.md).* (1) `npm --prefix frontend install` reads `package.json` at the repo root and fails (ENOENT); it was never re-run from scratch because `node_modules` already existed. Replaced by `npm ci --prefix frontend` (exact lockfile versions). (2) A new venv starts with pip 24.0, which cannot verify PyPI behind this machine's TLS interceptor, even with the NetFree bundle from `pip.ini` or an export of the Windows roots. `curl` (Schannel) reaches PyPI. Setup now upgrades pip first, and Troubleshooting gives a hash-checked way to install a newer pip from a curl-downloaded wheel; pip 26 verifies through the Windows store. The Phase 1 setup lines earlier in this file are history and were left as written.
  - *Defect (found by your live Gemini run after the gate, fixed).* Phase 9's `RedactingFilter` set `record.args = None` on every record; uvicorn's `AccessFormatter` unpacks `args`, so every request printed a `--- Logging error --- TypeError` traceback (the requests themselves succeeded), burying the `agent_llm_error` lines. The tests used the test client, which never formats uvicorn access lines, and the dry run's log was only grepped for startup lines. The filter now redacts each argument and keeps them when they render to exactly the fully redacted message (otherwise it flattens as before). Regression tests with uvicorn's real `AccessFormatter` (`tests/unit/test_logging_config.py`), confirmed failing before the fix; also checked against a real uvicorn process (access lines print, a 9-digit number in a path is still redacted).
  - *Live Gemini findings (your run, after the gate).* (1) `gemini-2.5-flash` now answers HTTP 404 "no longer available to new users" although `/models` still lists it; `gemini-3.5-flash` answers with tool calls and a thought signature (one minimal call each); README and `.env.example` now suggest it. (2) *Defect, SEC-07 false positive (fixed):* the guard read ordered-list markers ("1. עיסוק", "2. שכר בסיס") as invented numbers, so every numbered reply became the guard template; the scripted provider never writes lists, so the golden suites never showed it. `check_output_text` now ignores a 1–2 digit marker at a line start followed by `.`/`)` and a space; amounts inside the item, and numbers mid-line, are still checked (three tests in `tests/unit/test_guard.py`, the first two confirmed failing before the fix). (3) Gemini wrote Markdown (`**`), which the chat shows literally; the system prompt now asks for plain text with "- " lists. Replaying your two messages live: both turns reach the employee (`guard_retry_ok`). (4) *Decision (yours, option A), implemented:* the first attempt was often rejected for `23`, the prompt's own "ילדים עד גיל 23" (`familyTrack.childMaxAge`), costing a retry call per turn. `guard.rules_grounded_numbers` now adds that one configured value to the grounding set in both the turn (`orchestrator.py`) and the follow-up (`continuation.py`); every other number still needs the employee or a tool. Tests: unit (only that value; age + 1 still rejected) and two API tests (a turn with no retry call; a follow-up shown verbatim), all three confirmed failing without the change. Live replay: the first turn answered with no violation and no retry (`outcome=reply`, 2 calls); the second hit the free-tier quota (429). A suggested `0` ("או 0") can still cost a retry; zero is not whitelisted, because "הפרש 0 ₪" could be a false claim.
  - *UX fixes from your live Gemini conversation (2026-10-21), traced through the conversation's stored tool rows.* (1) `update_profile` stored "מנהלת מוצר" as typed, so BR-13 said "not in the table" and the employee was asked about the group and escalated. `app/data/occupations.py` now matches the table's two gender forms exactly (`match_occupation_name`); the tool and the scripted provider store the table's name; any other text is unchanged. (2) The model called `check_eligibility` for ATTO 3 while BR-13 was blocked; that tool saves nothing, so after the rep answered the table had no alternative. A blocked check now keeps the asked-about choice in `alternatives` (`_remember_alternative`); an answered check still changes nothing. (3) After `MISSING_REP_CONTACT`, storing the number only showed "ask again in the chat". `PUT .../rep-contact` now re-runs the held `ask_representative` call through the same tool under the turn lease (no LLM) and appends a fixed confirmation; it is sent only if still blocked. New duplicate guard: `ask_representative` refuses a question already open or already created this turn (`ALREADY_ASKED`), because the employee may also ask in the chat. (4) The "saved, ask in the chat" notice stayed forever. It now appears only when nothing was sent, reads "מספר העובד נשמר.", and clears on the next message. Tests: occupation matching (all 14 rows, negatives), tool tests (remember, dedupe), API tests (auto-send, nothing waiting, conflict fixed first, the chat-level occupation flow), Vitest (helper, notice), and `vehicle-identification.spec.ts` updated to the new flow (no second chat message). The auto-send API test and the regression tests were confirmed failing without the change.
  - *Outcome.* `check.ps1 -Phase 10` exits 0 in the working repo: ruff, mypy, pytest 402 passed / 2 skipped (the exact-+250 test on the two non-electric references), domain coverage ≥ 95 %, tsc, ESLint, Vitest 85/85, build, OpenAPI no diff, Playwright 16/16. Clean-copy dry run: the repo was copied (with `.git`, without `.venv`, `node_modules`, `.env` or build caches) to `AI האקתון\fleetwise-dryrun`; with the original Postgres container stopped for port 5433, the Setup commands ran in order (with the two fixes above; the clone step replaced by the copy), with a fresh database volume and a self-chosen `REP_ACCESS_TOKEN`. `check.ps1 -Phase 10` exited 0 there with the same counts. Then `uvicorn` from the copy reported `startup_ready` with no warnings; `/api/health` showed 77,988 rows, 20 cars, 14 occupations and the database reachable; the chosen rep code gave 200 and `dev-rep-token` 401; the README's E-001 messages over HTTP gave 11,032 → 11,693 (+661). The Troubleshooting pip snippet was run verbatim (hash `True`, install exit 0). The copy, its container and its volume were then removed, and the original database restarted.

### Phase 11: Optional enhancements
See §13. Starts only after Phases 1–10 pass and you approve.

### Phase 11a: Multi-provider LLM support *(approved deviation, 2026-10-21)*
- **Deviation.** §13 item 8 ("a second concrete LLM provider") is pulled ahead of Phases 8–10 at your explicit request (2026-10-21). It is backend-only and changes no API contract, DB schema or frontend code, so Phases 8–10 proceed afterwards unchanged. Estimate: 4–6 h.
- **Goal.** Switch the live LLM between vendors by environment variables only (`LLM_PROVIDER`, `LLM_MODEL`, the vendor's API key), with no code change.
- **Review findings (state before this phase).**
  - Already provider-agnostic and preserved unchanged: `LLMPort`/`LLMMessage`/`ToolCall`/`ToolSpec`/`LLMError` (`agent/llm_port.py`); the orchestrator and continuation loops, which depend only on the port and fall back to Hebrew templates on `LLMError` (SEC-06); the output guard (SEC-07); redaction (SEC-08); `TOOL_SPECS` (plain JSON Schema accepted by every target vendor); the deterministic engine; `ScriptedProvider`.
  - Gap 1: `llm_factory.py` silently built the scripted provider for any `LLM_PROVIDER` other than `anthropic` (including `gemini` or a typo).
  - Gap 2: provider config was validated lazily, on the first chat message, not at startup.
  - Gap 3: the test suite did not pin the provider, and `check.ps1` runs pytest from the repo root, so `.env` is read — `LLM_PROVIDER=gemini` in `.env` would make the API suites call a live vendor.
  - Gap 4: API keys were plain `str` (visible in `repr(settings)`); no `LLM_MODEL`; the timeout was hardcoded; provider failures were not logged, so a wrong model name looked only like the Hebrew fallback.
  - Gap 5: `test_no_secrets.py` knew only Anthropic key patterns.
  - SPEC.md names no LLM vendor, so there is no SPEC conflict; A22 is extended, not replaced. SEC-08/A25: Gemini's free tier may use prompts for training — acceptable only for the fictional demo data, documented per provider in SUMMARY.
- **Design.** Gemini (`https://generativelanguage.googleapis.com/v1beta/openai`), OpenRouter (`https://openrouter.ai/api/v1`) and Groq (`https://api.groq.com/openai/v1`) all expose an OpenAI-compatible Chat Completions endpoint with function calling and Bearer auth, so **one new adapter**, `agent/providers/openai_compatible.py`, covers all three. It uses `httpx` (already installed at 0.28.1 as a dependency of `anthropic`; now declared directly), not the `openai` SDK: no new download (PyPI TLS issue, README "Troubleshooting"), and the SDK would drop Gemini's non-standard `extra_content`. The native Gemini API was rejected because it carries the key in the URL query string.
  - Message mapping: system/user/assistant text map directly; an assistant tool call becomes `tool_calls[0]` with JSON-string `arguments`; a tool result becomes `role: tool` with `tool_call_id`. `tools` is omitted when empty (continuation). No message `name` field is sent (Groq rejects `messages[].name`). No `temperature` (parity with Anthropic).
  - Response: the first tool call wins (AGENT-03 single-call contract, parity with Anthropic); invalid or non-object `arguments`, no choices, or neither text nor tool call raise `LLMError`; a missing call id is generated.
  - Gemini 3 thought signatures: Gemini returns a signature in `tool_calls[i].extra_content` and rejects (400) a follow-up request that omits it. `ToolCall` gains one optional field, `provider_extra` (default `None`, excluded from equality), which the adapter fills and echoes back. The orchestrator already re-sends the same `ToolCall` object within a turn, so it needs no change. It is never persisted (signatures are validated for the current turn only).
  - Reliability: timeout `LLM_TIMEOUT_SECONDS` (default 20, now also used by Anthropic); at most 2 retries, only on HTTP 429/500/502/503/504 and connection errors, backoff 0.5 s then 1 s, `Retry-After` honoured only up to 5 s; read timeouts and other 4xx are not retried, so one call stays near one timeout, well under the 90 s turn lease (AGENT-12).
  - Errors and secrets: `LLMError` text and the `logger.warning` line carry only provider, model, HTTP status or exception type, and attempt — never the body, headers or key. Keys are `SecretStr` in settings.
  - Factory: a registry of OpenAI-compatible vendors (name → base URL and key env var) plus the existing `anthropic` and `scripted` branches. `LLM_PROVIDER` is trimmed and lower-cased. An unknown name, a missing or blank key, or a missing `LLM_MODEL` raises `LLMConfigError` naming the env var; **no fallback to scripted**. Anthropic uses `LLM_MODEL` if set, else `ANTHROPIC_MODEL` (backward compatible). `LLM_MODEL` is required for the new vendors (no vendor model IDs hardcoded in code — they go stale). The app's lifespan builds the provider eagerly, so misconfiguration stops startup, and logs the active provider and model (never the key).
  - No change to: API contracts (`docs/API.md`), DB and migrations, frontend, guard, redaction, tools, engine, rules config.
- **Switching (env vars only; restart required — the provider is built once per process).**

  | Provider | Env vars |
  |---|---|
  | Scripted (default) | `LLM_PROVIDER=scripted` |
  | Anthropic | `LLM_PROVIDER=anthropic`, `ANTHROPIC_API_KEY`, optional `LLM_MODEL` (else `ANTHROPIC_MODEL`) |
  | Gemini | `LLM_PROVIDER=gemini`, `LLM_MODEL` (e.g. `gemini-2.5-flash`), `GEMINI_API_KEY` |
  | OpenRouter | `LLM_PROVIDER=openrouter`, `LLM_MODEL` (a tool-capable model id), `OPENROUTER_API_KEY` |
  | Groq | `LLM_PROVIDER=groq`, `LLM_MODEL` (e.g. `openai/gpt-oss-120b`), `GROQ_API_KEY` |
  | Any other OpenAI-compatible endpoint *(added after Phase 10 at your request)* | `LLM_PROVIDER=openai_compatible`, `OPENAI_COMPATIBLE_BASE_URL` (`https`, or `http` for localhost only), `LLM_MODEL`, `OPENAI_COMPATIBLE_API_KEY` |

  Exceptions: the model must support tool calling; Hebrew quality and tool-following vary by model (numbers and verdicts stay guarded by the engine and SEC-07); Gemini thinking models count reasoning tokens toward `LLM_MAX_TOKENS` (default 1024); a vendor that is not OpenAI-compatible still needs a new adapter.
- **Requirements (traceability).**

  | ID | Requirement | Satisfies | Acceptance test |
  |---|---|---|---|
  | LLM-01 | Switch provider through environment variables only | Goal, AGENT-09, D1 | `tests/agent/test_llm_factory.py`: each provider builds the right adapter, base URL and model |
  | LLM-02 | Unknown provider or missing key/model fails at startup; never falls back | SEC-06, your rule | factory error tests; lifespan test |
  | LLM-03 | Gemini/OpenRouter/Groq tool calling maps onto the unchanged port | AGENT-03, AGENT-09 | `tests/agent/test_openai_compatible_provider.py` mapping tests; orchestrator integration through `POST /messages` |
  | LLM-04 | Gemini thought signatures preserved within a turn | AGENT-09 | `extra_content` round-trip test; Gemini live smoke |
  | LLM-05 | Timeout, bounded retry, 429 handling; malformed reply → `LLMError` → Hebrew template | SEC-06, AGENT-12 | retry, timeout and malformed-reply tests |
  | LLM-06 | Keys never logged, printed or committed; masked in reprs | SEC-01, SEC-04 | caplog and repr tests; `test_no_secrets` patterns for Google, Groq and OpenRouter keys |
  | LLM-07 | Automated tests never call a live provider, whatever `.env` says | SEC-08 (5), AGENT-09 | conftest pin plus its test |
  | LLM-08 | Guard, redaction and the deterministic engine apply unchanged to every provider | AGENT-04, SEC-07, SEC-08 | orchestrator integration incl. a fabricated-amount reply → template; all §10 goldens still green |
- **Tasks (each followed by ruff, mypy and the affected pytest).**
  1. This PLAN.md section.
  2. Settings (`LLM_MODEL`, `LLM_TIMEOUT_SECONDS`, `LLM_MAX_TOKENS`, `GEMINI_API_KEY`, `OPENROUTER_API_KEY`, `GROQ_API_KEY`; keys as `SecretStr`), the `ToolCall.provider_extra` field, the factory registry with `LLMConfigError`; factory tests; the conftest pin.
  3. `OpenAICompatibleProvider` and its offline tests (`httpx.MockTransport`, injected sleep); `httpx==0.28.1` in runtime dependencies.
  4. Eager provider build and log line in the `main.py` lifespan; Anthropic timeout from settings.
  5. Orchestrator integration test (Postgres) through the new adapter; `test_no_secrets` patterns.
  6. Full gate `scripts\check.ps1 -Phase 7` (every suite so far).
  7. Gemini live smoke (approved by you): fictional E-001 conversation, env vars set for the process only, key never printed. OpenRouter and Groq are verified with mocked HTTP only.
  8. Docs: `.env.example`, README "Agent / LLM provider", SUMMARY (providers, what was and was not verified, per-provider data handling), CLAUDE.md status. `docs/API.md` unchanged (no contract change).
- **Acceptance.** `check.ps1 -Phase 7` exits 0 with the new tests included; `LLM_PROVIDER=foo` refuses to start; with `LLM_PROVIDER=gemini` in `.env`, pytest still makes no network call; no key appears in logs, errors, reprs or the tree; a fabricated amount through the new adapter shows the template; the Gemini live smoke result is reported as observed.
- **Rollback.** Additive: `LLM_PROVIDER=scripted` or `anthropic` restores the previous behaviour with no code change; reverting the PR needs no DB or API migration.
- **Covers:** AGENT-09 (extended), D1, A22 (extended), SEC-01/04/06/07/08 (provider side), LLM-01..08.
- **Outcome (2026-10-21).**
  - `check.ps1 -Phase 7` exits 0, with the new adapter, factory, startup and integration tests included.
  - Gemini live smoke: real tool calls and Hebrew replies worked; the Gemini 3 thought signature round trip was confirmed live (4 of 4 echoed, no 400); the free tier's 429 was handled (retries, logged, Hebrew fallback).
  - Not reached live: the full E-001 numbers. With `gemini-2.5-flash` the model searched the Tax Authority CSV instead of the catalogue; the `gemini-3.5-flash` run that did pick CAR-09 hit the quota on the next turn. These are model and prompt behaviour; the numbers through the same adapter and loop are proven by the mocked integration test.
  - Dev-machine note: live calls need `SSL_CERT_FILE` because of TLS interception (README "Troubleshooting").
  - Not changed (outside this phase's scope): prompt tuning for catalogue matching.
- **Prompt fix from your live `openai_compatible` conversation (2026-10-22).** The employee said only "רכב חשמלי"; once the salary data arrived, the model called `compare` with ATTO 3 and EV3 on its own and never asked which car (SPEC script: "איזה רכב חשמלי מעניין אותך - הנה הקטלוג בקבוצה שלך ... העובד עונה ובוחר"). It also left out the lower-group electric cars. Prompt rule 4 now says the employee chooses: for a kind-only request, call `list_catalogue`, show every matching car (own group or lower; electric means drive "חשמלי" only) and ask; `compare` takes only choices the employee made, and an empty list stays allowed for today's net and the missing fields. The `compare` tool description says the same. Not enforced in the tool: matching free Hebrew text ("אטו 3", "את הראשון", "כן") against catalogue names would reject real choices. The scripted provider already compares only a car the employee named, so no golden changed. A live re-run is needed to confirm the model follows the rule.

### Compliance audit (2026-10-22)
A full review of the code, data and docs against SPEC.md and this plan, after Phase 10 and 11a. Method: every module read against its requirement IDs; the engine cross-checked against an independent re-implementation of SPEC §5 (12,000 random profile × catalogue/waiver scenarios, worst difference 2e-45, the electric gain exactly +250 in every electric case); each fix pinned by a regression test that was run against the unmodified `HEAD` code (exported with `git archive`) and failed there. Defects found and fixed:
- **Config flags ignored (DATA-09/10).** `waiver.maintenanceIsTaxable`, `waiver.maintenanceIsPensionable` and `netMethod.participation.reducesValueOfUse` were validated as booleans but never read, so a pilot changing them got the old numbers silently. `net_calc.scenario_net` now applies all three (the supplied values reproduce every reference result unchanged).
- **BR-13, a rep confirmation could not resolve the conflict.** A rep answering `profile_consistency` with the employee's stated group (different from the table's) set `groupSource: rep_answer`, but the check still said `mismatch`, so every verdict stayed withheld for good. `check_profile_consistency(..., confirmed_by_rep=)` now treats a rep-answered pair as consistent (only while that pair is unchanged). For an occupation outside the table, a rep answer without an occupation is refused (422 `OCCUPATION_REQUIRED`; the rep form says so too), since only a table occupation can settle it.
- **BR-13, today's net from an unconfirmed group.** With a family car today, today's net (its gap share is over the *group* budget) was shown while the group was disputed. It is now withheld until the conflict is resolved, as this plan states.
- **Unknown group (500).** The profile `group` was never checked against `groupOrder`: a family car today plus a group such as "קבוצה ג" raised `KeyError` in the budget lookup. PATCH now refuses it (422 `UNKNOWN_GROUP`), `update_profile` normalises "קבוצה ג'" to "ג" and refuses anything else, and a stored bad value is reported as missing `group`.
- **A14/X21 not implemented.** A regular car above its group budget was only a startup warning; it was still listed and computed as eligible, although this plan and SUMMARY said it is not offered. It is now left out of alternative listings and refused with its reason.
- **BR-11 in the follow-up and the agent.** The post-answer follow-up text and the agent's `compare` tool computed without the open questions, so with two disputed cars, answering one made the bot state the other's catalogue-default net, which the screen withholds (the latter was a documented limitation in SUMMARY). Both now use the screen's own computation (`compute_with_open_questions`).
- **UIR-02, client-set "rep" participation.** `POST /compare` stored a client-sent `participationOverride`, shown as the representative's answer. It is now ignored on input; the stored rep answer follows its choice. Repeated choices are refused (they broke the table's column keys).
- **AGENT-07, a follow-up could be lost.** When two answers on one conversation overlapped, the first follow-up cleared `pending_continuation` for the whole conversation, and the second (whose own attempt had given way on the lease) was never retried. The flag now stays set while another answered question has no follow-up, and the attempt count restarts per question.
- **BR-02 in `list_catalogue`.** The tool accepted a model-supplied `maxGroup` above the employee's group. It is now capped.
- **BR-07 wording.** Under `electric.method: gross` the explanation still promised "+250 ₪ נטו … (מגולם)". It now says "+250 ₪ ברוטו … (חייב במס)"; the table's bonus cell no longer says "(מגולם)" (the explanation line does, for the gross-up).
- **UIE-03, the explanation named changes that did not happen.** It added "+250 ₪ נטו החזר חשמל" whenever the alternative was electric, so electric today → electric (X15, diff +229) read as a 250 gain; it said nothing when an electric car was given up, when there was no car today (no value of use or maintenance added), or when a waiver amount changed; and "(חייבת במס)" was fixed text. The explanation now names only what differs (including a lost bonus and a changed family-gap share), and the tax wording follows `maintenanceIsTaxable`. The table's maintenance cell no longer hardcodes it either. The six reference explanations are unchanged (UI fixtures regenerated: only X15 changed).
- **Data validation.** The CSV index claimed to refuse duplicate keys but did not; an occupation that allows a waiver with an empty amount loaded as ₪0; occupation groups and `familyTrack.cars` (vs the catalogue's `משפחתי` group, which other code paths use) were never cross-checked. All four now stop startup.
- **SEC-05, vehicle search.** An empty or one-letter search returned up to all 77,988 rows; more than 50 equivalent candidates made the follow-up PATCH fail. The response now lists at most 200 rows plus `candidateCount`, and matching ignores case and extra spaces.
- **DATA-10 in the prompt.** The system prompt and the scripted provider wrote the family-track age (23) as text; they now take `familyTrack.childMaxAge` from the rules, matching the SEC-07 guard.
- **Efficiency.** Every conversation response loaded all rep questions of all conversations; it now loads the conversation's open ones.
- **Added coverage (passed before and after).** The six reference rows read straight from the workbook's `עובדים לדוגמה`/`חישובים` sheets and run through `compute` (every column, including the reason and the `למה` text, plus the waiver amounts against the occupation table); a group ב employee with a car waiving it, by chat (SPEC tip), checked against independently computed nets.

### Intake-flow audit (2026-10-22)
The conversational flow, which the compliance audit had verified only with the scripted provider. Each SPEC-script step was mapped to its tool and test; misbehaving-model tests queue the exact calls a bad model makes (`tests/api/test_intake_flow.py`), and five live scenarios ran against `openai_compatible` / `gpt-6-sol`. Regression tests were run against the unmodified `HEAD` code and failed there. Defects found and fixed:
- **The model chose cars for the employee (the known bug).** PR #14 fixed it in the prompt only. Now `compare` refuses any car the employee's own messages do not name by its catalogue model name and that is not already in the saved alternatives (`NOT_CHOSEN_BY_EMPLOYEE`, nothing saved), and `check_eligibility` keeps only a named car for later. Matching (`data/catalogue.cars_named_in`) is case/space-insensitive and longest-name-first ("COROLLA CROSS" is not also "COROLLA").
- **The model could assume today's situation.** `set_current_situation` accepted a catalogue car, registration year or "no car" the employee never stated, and any CSV key. Now it refuses them (`NOT_STATED_BY_EMPLOYEE`; a `resolved_vehicle` key must have come from a `resolve_current_vehicle` search in this conversation, `VEHICLE_NOT_RESOLVED`).
- **"No commissions" could never be entered (live).** "אין עמלות ואין בונוס" made the model send 0, which the grounding check refused (0 is not in the text), and its "confirm 0 ₪" reply was then stopped by the guard: no live conversation could be computed. An explicit "אין / בלי / ללא <field>" now grounds exactly that 0, for the stored value and the reply.
- **A catalogue car sent to the CSV search (live).** "COROLLA CROSS 2025" was searched in the CSV (30 trims) and the employee asked for a model code or escalated. The search result now carries `catalogueMatch` (the CSV verdict stays as it is - the employee may have said the car is not the catalogue one), and a saved catalogue key is stored as the catalogue car, keeping its cost and family-track rule.
- **The catalogue before the group (live).** `list_catalogue` listed every group while the group was unknown; it now waits for the group (`MISSING_GROUP`). It also takes `electricOnly` (CSV drive code, so a plug-in is never listed as electric).
- **The default scripted provider skipped the SPEC script's catalogue step** and turned a bare "מסלול ברוכת ילדים" into CARNIVAL. It now asks for what is missing, then lists the matching cars of the employee's group and lower, and asks which to check.
- **A named car answered with the catalogue (your live run, after the fixes above).** "BYD Atto 3 החשמלי" got the electric list and "which one?". The server would have accepted ATTO 3; the model never asked to compare, because the prompt wording added in this audit ("show the list and ask, by the model name as listed") did not say what to do when a specific car is named, and "החשמלי" read as a kind. The same wording asked for the car's make twice. Fixed: the prompt says a car named by its model is the choice, to compare at once, and that a catalogue car needs only its model and registration year; `list_catalogue` now reports `alreadyChosen` when this turn's message names a catalogue car; `compare` accepts a catalogue model name ("BYD Atto 3") as its id, since models passed the name, failed with INVALID_ARGUMENTS and spent a lookup. Your conversation replayed live three times: every run compared ATTO 3 (11,032 → 11,693, +661) and asked only for the registration year.
- **Not enforceable in code (prompt only):** the model claiming a value was "recorded" when no tool saved it (seen live before the fixes); the prompt now forbids it.

**Roadmap tiers.** MVP = Phases 1–8 (every M requirement). Hardening = Phase 9 (H items) plus Phase 10. Optional = Phase 11.

---

## 8. Testing and Verification Strategy

Commands are for Windows PowerShell 5.1 and run from the repo root. `$py` stands for `.\backend\.venv\Scripts\python.exe`. All of them are wrapped by `scripts\check.ps1 -Phase N`, which is the gate (§14).

| Level | Tool | Scope | Command |
|---|---|---|---|
| Unit: data/config | pytest | Loaders, lookup, vehicle resolution, validation | `& $py -m pytest backend\tests\unit\data backend\tests\unit\config` |
| Unit: engine | pytest + hypothesis | Golden §10, X-scenarios, boundaries, eligibility, rep-answer mapping, properties, literal scan | `& $py -m pytest backend\tests\unit\domain backend\tests\unit\test_no_business_literals.py` |
| Agent | pytest + ScriptedProvider | Tool contracts, conversations, escalation, resume, fault injection | `& $py -m pytest backend\tests\agent` |
| API / integration | pytest + httpx + Postgres (compose) | Endpoints, status codes, typed rep answers, persistence, migrations | `& $py -m pytest backend\tests\api backend\tests\integration` |
| Frontend | Vitest + RTL | Components, formatting, RTL | `npm --prefix frontend test` |
| E2E | Playwright (+ axe in Phase 9) | Golden flows, refresh survival, accessibility | `npx --prefix frontend playwright test` |
| Static | ruff, mypy, tsc, eslint | Type and lint | `& $py -m ruff check backend`; `& $py -m mypy backend\app`; `npm --prefix frontend run typecheck`; `npm --prefix frontend run lint` |
| Repo hygiene | pytest | Secret scan, OpenAPI types in sync | `& $py -m pytest backend\tests\test_no_secrets.py`; `npm --prefix frontend run gen:api` followed by a no-diff check in `check.ps1` |

Rules:
- Golden expected values are **never** edited to make a test pass. A mismatch is investigated and reported.
- Tests never call a live LLM.
- Every bug found gets a regression test.
- Results are reported with the actual command output.

---

## 9. Security, Privacy, and Reliability Checklist
- [ ] No secrets in the repo; `.env.example` only; keys come from env (SEC-01)
- [ ] No national ID collected; rep sees an allow-listed context per question kind only (SEC-02, UIR-05). The employee number (Q2, fictional in demo data) is entered outside the chat, stored only in `rep_contact`, and never sent to the LLM (SEC-08)
- [ ] Rep endpoints require a token; conversation IDs are UUIDv4 (SEC-03)
- [x] Logs carry IDs and events only, no salary amounts or message text (SEC-04) *(Phase 9: `tests/api/test_log_redaction.py`, `tests/unit/test_logging_config.py`)*
- [x] Message length and numeric range validation; CORS limited to the frontend origin (SEC-05) *(Phase 9: `tests/api/test_api_hardening.py`)*
- [x] LLM timeout, retry cap and a graceful fallback; the deterministic recompute does not depend on the LLM (SEC-06) *(Phase 9: `tests/api/test_llm_fault_handling.py`)*
- [ ] Output guard: no ungrounded amounts or eligibility verdicts in assistant text, and no ungrounded profile values (SEC-07)
- [ ] The LLM receives only redacted messages and compact tool views; the notice is shown; scripted mode makes no external transfer (SEC-08)
- [ ] Data files validated at startup, failing fast with a clear message (DATA-01/07/09)
- [ ] Optimistic locking on conversation state; an idempotent rep answer (409); one agent turn per conversation at a time and exactly one follow-up per rep answer (PER-05)
- [ ] If upload is ever built: in-memory processing, nothing stored, never shown to the rep (UIE-09). Whether a payslip may be sent to the external LLM needs your approval first (SEC-08)
- [ ] Pilot gaps documented: SSO and RBAC, audit retention policy, real payroll integration

---

## 10. Sample Scenarios and Numerical Acceptance Tests

Inputs come from `עובדים לדוגמה`. Participation for alternatives is the catalogue default (D2), which equals the values the reference sheet uses. **Acceptance: every "display" value equals the `חישובים` sheet.** Raw values are from this session's independent reproduction and are for debugging only.

| ID | Today → Alternative | Net today (raw → display) | Net alt (raw → display) | Diff display (ref) | Tax today / alt | NI+H today / alt | Elec gross (raw → display) | Family share |
|---|---|---|---|---|---|---|---|---|
| E-001 | COROLLA CROSS (VoU 4070, part 300) → ATTO 3 (3130, 300) | 11031.819 → **11032** | 11692.817 → **11693** | **+661** | 3443 / 3283 | 2153 / 2092 | 439.9085 → **440** | 0 |
| E-002 | NIRO (2950, 250) → CARNIVAL family (8120, 500) | 8599.733 → **8600** | 5077.844 → **5078** | **−3522** | 1369 / 2861 | 1250 / 1879 | 0 | **1150** |
| E-003 | Waiver 1500 → MG4 (2430, 250) | 15047.338 → **15047** | 13108.657 → **13109** | **−1938** (raw −1938.681) | 3419 / 3910 | 2144 / 2315 | 473.2160 → **473** | 0 |
| E-004 | TUCSON (4790, 400) → EV3 (2930, 300) | 10692.845 → **10693** | 11899.807 → **11900** | **+1207** | 3991 / 3497 | 2301 / 2128 | 439.9085 → **440** | 0 |
| E-005 | MAZDA 3 (4570, 350) → waiver 2000 | 14244.019 → **14244** | 17806.288 → **17806** | **+3562** | 6593 / 5694 | 3248 / 2935 | 0 | 0 |
| E-006 | OCTAVIA (5150, 500) → MODEL 3 (4150, 500) | 17072.533 → **17073** | 17794.233 → **17794** | **+721** (raw +721.700) | 9367 / 9183 | 4170 / 4106 | 473.2160 → **473** | 0 |

Additional required checks:
- Electric net gain is exactly 250 (|ε| < 1e-9) for E-001/3/4/6.
- Eligibility texts equal the `סיבה` column.
- The two-line explanation contains the drivers from the `למה` column, for example "שווי שימוש 4,070 → 3,130 ₪ · +250 ₪ נטו החזר חשמל (מגולם)".

Additional scenario tests (non-reference, rule-derived):

| # | Scenario | Expected |
|---|---|---|
| X1 | ג employee picks a ד car | Ineligible, with reason |
| X2 | ד employee picks a ג car | Eligible; unused budget not paid |
| X3 | Group ב מפתח/ת תוכנה waives | Eligible, maintenance 1,500 |
| X4 | Group ב נציג/ת מכירות שטח waives | Ineligible: car mandatory |
| X5 | 3 children asks for CARNIVAL | Ineligible: needs 4+ |
| X6 | Group ד, 4 children → SANTA FE | Family share (5600 − 5200) × 0.5 = 200 |
| X7 | SPEC example: budget 3,500, cost 6,000 | Employee 1,250 |
| X8 | SPORTAGE HEV (plug-in) | No electric bonus |
| X9 | Employee disputes the catalogue participation | `pending_rep`, no alternative net shown, today's net shown. Rep answers `{amount: 350}` → recomputed with source `rep_answer` |
| X10 | Car `01014/00003` type 2 requested as catalogue ATTO 3 | Never conflated |
| X11 | Unknown vehicle key | Ask, then escalate (`vehicle_identification`); never a number. Rep answers a valid key → today recomputed from that CSV row |
| X12 | `method=gross` config | +250 gross, taxed |
| X13 | Income above the NI ceiling (for example gross 60,000) | NI capped |
| X14 | Stated group conflicts with occupation | Employee asked first; if kept → `profile_consistency` rep question, no verdict. Rep answers `{group}` → verdicts computed |
| X15 | E-001 profile, **today KONA EV** (CAR-08, VoU 2,960, part 250, drive 3) → MG4 (2,430, 250) | Today 11,816 (elec gross 439.9085), alt 12,045, **diff +229**. Without the today bonus the diff would wrongly be +479 (verified, H1) |
| X16 | E-002 profile, **today CARNIVAL on the family track** (8,120, part 500, family share 1,150) → NIRO (2,950, 250) | Today 5,078, alt 8,600, **diff +3,522**, the mirror of E-002. Without today's family share, today would wrongly be 6,228 (verified, H1) |
| X17 | Non-catalogue electric car today: BYD DOLPHIN 2024, list price 149,990 → 3 equivalent CSV rows (VoU 2,560, drive 3) | `equivalent_candidates`, shown as "several matching vehicles" (Q5(i)); today includes an electric gross with a gain of exactly 250, computed identically from any of the 3 rows |
| X18 | Pension credit at gross 8,000, pension 7.5% | **196** (Q3 confirmed: QI = min(gross, 9,500)) |
| X19 | Non-catalogue car requested as an alternative | Not computed; explanation plus catalogue (BR-16); `compare` API → 422 |
| X20 | `free_text` rep answer | Note shown to the employee; comparison and status unchanged |
| X21 | Config fixture with a regular car costing more than its group budget | Startup warning, listed in health, and not offered as an alternative (A14) |

---

## 11. Final Acceptance Criteria and Deliverables
Status after Phase 10 (2026-10-21). A box is ticked only where a passing automated check or a recorded run is the evidence.

- [x] All M requirements in §3 pass their checks, with evidence (command output) recorded per phase *(Phase 10: `check.ps1 -Phase 10` exit 0, in the repo and in a clean copy)*
- [x] §10 reference table reproduced exactly, in tests and visibly in the UI *(engine goldens, `test_messages_api.py`, `e2e/reference-employees.spec.ts`)*
- [x] Employee → rep → resume flow works and survives a refresh (Playwright, green), and every structured question kind resumes deterministically from its typed answer *(`e2e/rep-escalation.spec.ts`, `e2e/vehicle-identification.spec.ts`; all three structured kinds in `tests/api/test_rep_resume_flow.py`)*
- [x] Today's net uses the same calculation as every alternative (electric bonus and family share included, X15–X17) *(engine X15–X17 tests; X15 also in `e2e/scenarios.spec.ts`)*
- [x] Each alternative shows every UIE-02 field with a two-line Hebrew explanation *(`e2e/reference-employees.spec.ts` checks every row for all six)*
- [x] Hebrew RTL on both screens; no layout breakage at 375 px and 1440 px *(`src/test/index-html.test.ts`; `e2e/accessibility.spec.ts` checks axe and no sideways scroll at both widths)*
- [x] Source code, README run instructions verified from a clean checkout, `config/rules.json` and `.env.example` with no secrets, `docs/API.md`, `SUMMARY.md` (works / limitations / pilot needs) and `docs/GUIDELINES.md` (script, rules table, data sources) *(Phase 10 dry run; `test_no_secrets.py`; `test_api_docs_sync.py`)*
- [x] `CLAUDE.md` updated with the real commands *(the commands verified in the dry run)*
- [x] Git instructions handed to you; no git operations performed by me

---

## 12. Risk Register and Mitigation Plan

| # | Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|---|
| R1 | LLM states a wrong number or eligibility verdict in prose | M | H | Comparison summaries come from engine templates; output guard on amounts and verdicts (SEC-07, Phase 5); prompt rules |
| R2 | LLM mis-extracts or invents salary inputs from Hebrew text | M | H | Typed `update_profile` with validation and the SEC-07 grounding check; ProfileCard shows the values for the employee to confirm and correct |
| R3 | Engine deviates from the reference on new inputs | L | H | Formula verified on all 12 cases; property tests; boundary tests |
| R4 | CSV ambiguity or wrong vehicle chosen | H (verified: up to 115 rows per name and year) | H | Full 5-key; catalogue first; narrowing by attributes the employee knows; the Q5 equivalence rule, which surfaces identity uncertainty rather than hiding it; a `vehicle_identification` rep question with a validated key; never pick by name; tests on the real ambiguous sets (DATA-11) |
| R5 | Spec ambiguity resolved wrongly (A3–A27, Q2–Q5) | M | M | Your approval of §6.2 and answers to §6.3 before the blocked phase; every assumption documented in SUMMARY |
| R13 | Hackathon deadline reached before all mandatory deliverables are done | **Confirmed, not just likely** (§7.1: 56 h estimated vs. ~28 h budgeted from Q1) | H | The Phase 1 gate as an early pace checkpoint, then Phases 3/5/7; README and SUMMARY maintained from Phase 1; the Q4 fallback order (F5 → F4 → F1–F3, ~8–10 h); if that is not enough, an explicit MVP-scope decision from you at the first checkpoint that shows it; a never-cut list |
| R14 | Rep cannot answer an escalation, so the conversation stays pending | M | M | Only deterministically blocked, structured kinds are created (§5.5); allow-listed context per kind; identifier per Q2; typed answers with deterministic resume |
| R6 | No LLM key at demo time | M | M | ScriptedProvider demo mode; or any one of four live vendors by env vars (Phase 11a) |
| R15 | Gemini's OpenAI-compatible layer (beta) differs from its docs (thought signatures, `content: null`, tool messages) | M | M | `extra_content` round-trip; Gemini live smoke in Phase 11a; on failure, report and propose a native Gemini adapter as a separate, approved change |
| R16 | A switched-to model is weak at Hebrew or tool calling, or lacks tool support | M | M | Step cap and SEC-07 guard bound the damage; the provider error is logged (no content); README lists tool support as a requirement |
| R17 | Free-tier rate limits (429) or free-tier training on inputs | M | M | Bounded retry honouring short `Retry-After`, then the Hebrew fallback; per-provider data-handling note in SUMMARY; paid/no-training account and DPA before real data (A25) |
| R18 | A live key in `.env` makes the test suite call a vendor | M | H | Tests pinned to `LLM_PROVIDER=scripted` in `tests/conftest.py`, with a test (LLM-07) |
| R7 | Docker or Postgres unavailable on the judge's machine | L | M | README prerequisites; compose healthcheck; clear startup errors |
| R8 | Hebrew Windows path issues | M | L | Paths always via env, quoted; pathlib; tests on this machine |
| R9 | Race between rep answer, continuation and employee message | M | M | Turn lease with fencing, conditional rep-answer update, 409s (PER-05) |
| R10 | Rep answer lost, or followed up twice, when the continuation fails or races | M | H | Deterministic recompute committed with the answer; sweeper retries under the lease; UNIQUE `continuation_for`; template follow-up after the attempt cap (PER-05) |
| R11 | Scope creep (upload, analytics) | M | M | Phase 11 gate |
| R12 | Personal data leak via logs, the rep screen, or the external LLM provider | M | H | Redaction, allow-lists, compact LLM view, the notice, tests (SEC-02/04/08); provider prerequisites before real data (A25) |

---

## 13. Optional Enhancements: Deferred Until Mandatory Requirements Pass
1. **Payslip or contract upload** (UIE-09): in-memory parse plus LLM extraction, employee confirmation of every extracted value, nothing persisted, rep never sees it. Whether a payslip may be sent to the external LLM at all needs your approval before Phase 11 (SEC-08).
2. Demo personas: one-click load of the 6 sample employees.
3. SSE or WebSocket push instead of polling.
4. Side-by-side multi-alternative view with sorting ("best net").
5. Rep-answer reuse: suggest prior answers for the same car.
6. Export of the comparison (PDF or print view).
7. Admin view of the loaded config and data versions.
8. A second concrete LLM provider behind the adapter. **Pulled forward as Phase 11a (approved 2026-10-21): Gemini, OpenRouter and Groq.**

---

## 14. Phase Approval and Completion Checklist

Each phase is complete only when **all** of the following hold. I report each item with evidence and then stop for your approval:

- [ ] All tasks and acceptance criteria for the phase are met
- [ ] **The phase's gate command exits 0** (actual output included). Each phase's gate re-runs every earlier suite, so regressions are caught
- [ ] Relevant business rules and edge cases are verified (IDs listed)
- [ ] No unresolved critical defect or unexplained failure; any blocker reported, not skipped
- [ ] Compliant with SPEC.md and this plan; deviations listed with reasons
- [ ] Every §6.3 decision that blocks the **next** phase is answered
- [ ] `CLAUDE.md`, `README.md`, `SUMMARY.md` and `docs/API.md` updated for what changed in this phase
- [ ] Actual vs. estimated hours reported (§7.1); at the Phase 3/5/7 checkpoints, the deadline projection is reported too
- [ ] Git commands for you to run are provided
- [ ] **Your explicit approval received** before the next phase

| Phase | Gate command (PowerShell, repo root) | What the gate adds | Status |
|---|---|---|---|
| 0 | — | Plan approved; Q1–Q5 answered (§6.3); deadline confirmed | ✅ complete 2026-10-18 |
| 1 | `powershell -NoProfile -File scripts\check.ps1 -Phase 1` | ruff, mypy, pytest (empty suites, literal scan, secret scan), tsc, eslint, Vitest RTL test; health 200 and DB healthy | ✅ complete |
| 2 | `… check.ps1 -Phase 2` | Data/config tests, vehicle resolution on the real CSV, 20/20 catalogue ↔ CSV | ✅ complete |
| 3 | `… check.ps1 -Phase 3` | §10 + X-scenarios, `--cov-fail-under=95` on `domain/`, `mypy --strict` on `domain/` | ✅ complete |
| 4 | `… check.ps1 -Phase 4` | Postgres API and integration tests, typed rep answers, migrations up/down, PER-05 concurrency, `gen:api` no diff | ✅ complete |
| 5 | `… check.ps1 -Phase 5` | Scripted agent suite, SEC-07 guard, SEC-08 payloads, PER-05 continuation (live smoke = extra evidence) | ✅ complete |
| 6 | `… check.ps1 -Phase 6` | Employee UI component tests (E-001 walk-through = extra evidence) | ✅ complete |
| 7 | `… check.ps1 -Phase 7` | Rep UI component tests and the rep → employee integration suite (two-tab demo = extra evidence) | ✅ complete |
| 8 | `… check.ps1 -Phase 8` | Playwright E2E, including refresh and the vehicle escalation | ✅ complete |
| 9 | `… check.ps1 -Phase 9` | Hardening tests, axe at 375/1440 px | ✅ complete |
| 10 | `… check.ps1 -Phase 10` + clean-copy dry run | Full suite plus README dry run | ✅ gate and dry run passed 2026-10-21; awaiting your approval |
| 11 | Per enhancement | Optional; only on request | ☐ |
| 11a | `… check.ps1 -Phase 7` | Multi-provider LLM (LLM-01..08) offline tests in the existing suites; Gemini live smoke = extra evidence | ✅ complete 2026-10-21 |
