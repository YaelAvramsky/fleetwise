# FleetWise REST API

This is the authoritative contract for the backend built in this phase. It supersedes the
proposed shape in `PLAN.md` §5.3 wherever they differ (that section says so explicitly). The
machine-readable version is `docs/openapi.json`, regenerated and diff-checked against this
document's implementation on every `scripts\check.ps1 -Phase 4+` run (`python -m
app.export_openapi` + `npm run gen:api`); TypeScript types for the frontend are generated from it
into `frontend/src/api/types.generated.ts`.

No endpoint in this document calls an LLM. The conversational agent (Phase 5) is a separate layer
that calls these same deterministic endpoints and the `domain/` engine through its own tools; it
does not introduce new HTTP routes for computing numbers.

## Conventions

- **Error envelope** (every non-2xx response): `{"error": {"code": "<SCREAMING_SNAKE_CASE>", "message": "<Hebrew>", "details": {...}}}`.
- **Money values**: rendered inline as plain numbers (`netDisplay`, `diffDisplay`) or, in the
  detailed breakdown, as `{"value": "<exact decimal string>", "display": <rounded int>}` — the
  frontend should show `display` and never re-round `value` itself.
- **Casing**: camelCase on the wire everywhere, including the nested profile/current-situation/
  alternative objects (`app/api/state_schemas.py` uses a pydantic `alias_generator` so the
  Python/persistence layer can stay snake_case internally).
- **IDs**: conversation and rep-question IDs are UUIDv4, used directly in URLs. There is no
  enumerable integer ID anywhere (SEC-03: the conversation ID doubles as the employee's
  unguessable access token).
- **Auth**: `/api/rep/*` requires the header `X-Rep-Token: <REP_ACCESS_TOKEN>` (SEC-03). Every
  other endpoint is unauthenticated — the conversation UUID is the access control.

## Conversations

### `POST /api/conversations`

Creates an empty conversation. 201, body: `ConversationResponse` (see below) with every field
empty/missing.

### `GET /api/conversations/{id}`

Read-only, no side effects (PER-05) — polling this endpoint never triggers computation beyond a
pure re-derivation from stored state. 200 or 404 `CONVERSATION_NOT_FOUND`.

`ConversationResponse`:

```jsonc
{
  "id": "uuid",
  "status": "active" | "waiting_for_rep",       // derived fresh every read from open blocking rep questions (free_text never blocks)
  "stateVersion": 0,                              // optimistic-lock version (PER-05)
  "busy": false,                                  // reserved for Phase 5's turn lease; always false until then
  "profile": { "group": null, "occupation": null, "baseSalary": null, "commissions": null,
               "bonus": null, "pensionRatePercent": null, "studyFundRatePercent": null,
               "creditPoints": null, "childrenUpToMaxAge": null },
  "current": null,                                // or one of the four shapes under "Current situation" below
  "alternatives": [],                              // [{ "choice": "CAR-10", "participationOverride": null }, ...]
  "missingFields": ["occupation", "currentSituation", ...],   // BR-12: what the employee/agent must still supply
  "profileConsistency": { "status": "consistent" | "missing" | "not_in_table" | "mismatch",
                           "tableGroup": "ג" | null },          // BR-13
  "today": null,                                   // or { "netDisplay": 11032, "breakdown": { ... } } once computable
  "alternativeResults": [],                        // one entry per requested alternative, see below
  "openQuestions": [ { "id": "uuid", "kind": "...", "questionText": "...", "status": "open", "createdAt": "..." } ]
}
```

`today.breakdown` (CALC-12, every field is a money value):
`gross, valueOfUse, maintenance, electricGross, taxable, taxRaw, credits, incomeTax,
nationalInsurance, health, pension, studyFund, participation, familyShare, net`.

`alternativeResults[]` entries:

```jsonc
{
  "choice": "CAR-10",
  "label": "ATTO 3 (2025)" | null,          // null only when the choice itself is unresolved (should not happen once compare() succeeded)
  "eligible": true | false | null,           // null only while required profile fields are still missing
  "reason": "הרכב מהקבוצה שלך או נמוכה ממנה",
  "netDisplay": 11693 | null,                 // null when ineligible (BR-12: never a number for a choice the employee cannot make)
  "diffDisplay": 661 | null,
  "explanation": "שווי שימוש 4,070 → 3,130 ₪ · +250 ₪ נטו החזר חשמל (מגולם)" | null
}
```

#### Current situation shapes

One of, discriminated by `kind`:

| kind | Fields | Meaning |
|---|---|---|
| `catalogueCar` | `carId`, `confirmedRegYear`, `participation?` | DATA-11 step 1: a catalogue pick, accepted only if `confirmedRegYear` matches the catalogue row |
| `resolvedVehicle` | `regYear`, `vehicleTypeCode`, `manufacturerCode`, `modelCode`, `participation?` | A non-catalogue car already identity-resolved to one CSV row via `/api/vehicles/search` |
| `waiver` | `maintenance` | A stated car-waiver maintenance amount (today only; an alternative waiver always uses the occupation table amount, BR-09) |
| `noCar` | — | No company car and no waiver |

`participation` omitted/`null` on a car means "not yet stated" — surfaces as `currentParticipation`
in `missingFields` and blocks `today` from being computed.

### `PATCH /api/conversations/{id}/profile`

Partial update (UIE-05, AGENT-10). Body:

```jsonc
{ "profile": { /* any subset of ProfileState fields */ } | null,
  "current": { /* one full CurrentSituation shape */ } | null,
  "clearCurrent": false }
```

`profile` is merged field-by-field onto the stored profile (an explicit `null` on a field clears
it; an omitted field is left alone). `current` fully replaces the stored current situation (it is
a discriminated union, so partial merges across kinds make no sense). `clearCurrent: true` resets
it to unset.

Every candidate state is run through the same validation/computation path as `GET` *before* it is
saved, so an invalid `carId`, a `regYear` mismatch against the catalogue, or a CSV key that does
not exist all fail with 422 and nothing is persisted. 200 with the recomputed `ConversationResponse`
on success, 404 `CONVERSATION_NOT_FOUND`, 409 `STATE_VERSION_CONFLICT` on a concurrent write race
(PER-05 optimistic lock).

### `POST /api/conversations/{id}/compare`

Replaces the alternative list wholesale (BR-16: each entry is a catalogue `CAR-xx` id or the
literal `"waiver"` — anything else is a 422 `UNKNOWN_CATALOGUE_CAR` or a schema-level 422 before it
even reaches the engine). Body: `{ "alternatives": [{ "choice": "CAR-10", "participationOverride": null }, ...] }`.
200 with the recomputed comparison, 404, 409 (same as PATCH).

### `PUT /api/conversations/{id}/rep-contact`

Write-only (Q2, SEC-08): stores the employee number for the representative screen. Never echoed
back by this endpoint, by `GET /api/conversations/{id}`, or anywhere an LLM could read it. Body:
`{ "employeeNumber": "123456789" }`. 204, or 404.

## Catalogue, occupations, vehicles

These never touch the database — they only read the startup-loaded, read-only `AppData`.

### `GET /api/catalogue?group=&familyEligible=`

Without `group`: the full 20-car catalogue. With `group`: only cars in that group or lower
(BR-02); add `familyEligible=true` to also include the two family-track cars (BR-04). Each row:
`id, group, manufacturerName, modelName, modelDescription, regYear, drive, listPrice, valueOfUse,
companyCost, employeeParticipationDefault, isFamilyCar`.

### `GET /api/occupations`

The 14-row table: `name, group, carMandatory, waiverAllowed, maintenanceAmount` (`null` when
`waiverAllowed` is false — DATA-08: that is "not applicable", not ₪0).

### `GET /api/vehicles/value-of-use?regYear=&typeCode=&manufacturerCode=&modelCode=`

The exact DATA-03 lookup (tax year is read from config, not a query param). 200 with the full CSV
row, or 404 `VEHICLE_NOT_FOUND`.

### `GET /api/vehicles/search?q=&regYear=&typeCode=&modelDescription=&listPrice=&valueOfUse=`

DATA-11 steps 2-4: `q` searches both manufacturer name and commercial name (OR'd); the rest narrow
an already-found candidate set by exact match. Response:

```jsonc
{ "status": "resolved" | "equivalent_candidates" | "ambiguous" | "not_found",
  "candidates": [ { "regYear", "vehicleTypeCode", "manufacturerCode", "manufacturerName",
                     "modelCode", "modelDescription", "commercialName", "driveCode",
                     "listPrice", "valueOfUse" }, ... ],
  "distinguishingAttributes": ["listPrice", "valueOfUse"] }   // only populated when "ambiguous"
```

`equivalent_candidates` (Q5(i)) means several CSV rows remain but all agree on every
calculation-relevant field (value of use and drive code) — the UI should present this as "several
matching vehicles, same calculation," never silently collapse it into one confirmed identity.

## Representative screen

Every route below requires `X-Rep-Token`; its absence or mismatch is 401 `UNAUTHORIZED`.

`ask_representative` (the tool that creates a `RepQuestion` row) is part of the agent built in
Phase 5. This phase's contract is: whatever creates a row with a given `kind` and `target`, these
endpoints answer it deterministically and correctly, and the representative never sees more than
UIR-05's allow-list.

### `GET /api/rep/questions?status=open`

Lists questions (default `status=open`). Each: `id, kind, questionText, status, createdAt`.

### `GET /api/rep/questions/{id}`

Full detail: `id, conversationId, kind, context, questionText, status, createdAt, answeredAt,
repContact`. `context` is whatever allow-listed fields the question was created with (UIR-05) —
this endpoint never joins in anything else (no salary data). `repContact` (Q2's employee number)
is populated *only* for `kind` in `{profile_consistency, vehicle_identification}` — `null` for
`participation_amount` and `free_text` even if the employee set one.

### `POST /api/rep/questions/{id}/answer`

Body: `{ "kind": "<must match the question's own kind>", "answer": { ...kind-specific... }, "note": "optional free text" }`.

| kind | `answer` shape |
|---|---|
| `participation_amount` | `{ "amount": "300" }` (`0 ≤ amount ≤ 99999`) |
| `vehicle_identification` | `{ "regYear", "vehicleTypeCode", "manufacturerCode", "modelCode" }` — must resolve in the CSV |
| `profile_consistency` | `{ "group": "ג", "occupation": "מנהל/ת מוצר" | null }` — `group` must be in `groupOrder`, `occupation` (if given) must be in the table |
| `free_text` | `{ "note": "..." }` (non-empty); never changes any engine input |

On success (200): the question is marked `answered` (a second attempt is 409
`REP_QUESTION_ALREADY_ANSWERED` — exactly one of two concurrent answers wins this race, PER-05),
and — unless the kind is `free_text` — the conversation's state is updated at the question's
`target` and recomputed in the same request. 422 for a wrong-kind payload (`WRONG_QUESTION_KIND`),
an out-of-range amount, an unknown CSV key (`VEHICLE_NOT_FOUND`), an unknown group
(`UNKNOWN_GROUP`) or occupation (`UNKNOWN_OCCUPATION`), or an empty free-text note. 404 if the
question does not exist.

## Health

### `GET /api/health`

`{ "status": "ok", "dataLoaded": bool, "dbReachable": bool, "rulesVersion", "vehicleCount",
"catalogueCount", "occupationCount", "warnings": [...] }`. Never fails the request itself if the
DB is down — `dbReachable: false` is a normal response, not a 503, so a monitoring probe gets a
clean signal either way.

## What is deliberately not here yet (Phase 5+)

- `POST /api/conversations/{id}/messages` (the employee chat turn) — needs the LLM orchestrator.
- An endpoint to *create* a rep question (`ask_representative`) — it is a tool the agent calls
  internally, gated on a deterministically-detected blocked state, not a public HTTP action.
- Any endpoint that reveals the turn lease / continuation machinery to a client — PER-05's
  primitives (`acquire_turn_lease`, `release_turn_lease`, the conditional rep-answer update) exist
  in `app/persistence/repositories.py` and are tested directly (`tests/integration/
  test_per05_concurrency.py`), but nothing public exercises them yet because nothing public holds
  a turn open yet.
