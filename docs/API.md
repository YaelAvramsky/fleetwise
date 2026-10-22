# FleetWise REST API

This is the authoritative contract between the frontend and the backend. It supersedes the
proposed shape in `PLAN.md` §5.3 wherever they differ (that section says so explicitly). The
machine-readable version is `docs/openapi.json`. Every `scripts\check.ps1` run (phase 4 and
later) regenerates it from the app with `python -m app.export_openapi`, generates the frontend's
TypeScript types from it with `npm run gen:api` (`frontend/src/api/types.generated.ts`), and fails
if either file differs from the committed one. `backend/tests/test_api_docs_sync.py` fails if this
document and `openapi.json` list different endpoints, or if a route can return an error code this
document does not name.

Only one endpoint calls an LLM: `POST /api/conversations/{id}/messages`. It computes no number
itself: every tool the agent calls ends in the same `domain/`/`data/` code the other endpoints use
(AGENT-04). Every other endpoint is purely deterministic.

## Conventions

- **Error envelope** (every non-2xx response): `{"error": {"code": "<SCREAMING_SNAKE_CASE>", "message": "<Hebrew>", "details": {...}}}`.
  This includes failures no route raises itself:

  | Status | Code | When |
  |---|---|---|
  | 404 | `NOT_FOUND` | unknown path |
  | 405 | `METHOD_NOT_ALLOWED` | unsupported method (the `Allow` header lists the supported ones) |
  | other 4xx | `HTTP_ERROR` | any other status the framework itself raises (none is expected from the routes below) |
  | 413 | `PAYLOAD_TOO_LARGE` | declared `Content-Length` above `MAX_REQUEST_BODY_BYTES` (default 65,536); `details.maxBytes` |
  | 422 | `VALIDATION_ERROR` | body or query outside its schema, including the input bounds below |
  | 500 | `INTERNAL_ERROR` | any unexpected exception; the message never includes the exception text (SEC-04) |
  | 503 | `DATABASE_UNAVAILABLE` | the database cannot be reached |
- **Input bounds (SEC-05)**, sanity limits rather than business rules: chat message 1-4,000
  characters after trimming (whitespace-only is rejected); base salary, commissions and bonus ≤
  1,000,000; credit points ≤ 50; children ≤ 30; participation and maintenance ≤ 99,999 (the rep
  answer's own bound); group/occupation ≤ 100 characters; vehicle-key fields ≤ 16 characters; at
  most 25 alternatives and 50 equivalent keys; rep note ≤ 2,000 characters; vehicle search `q` and
  `modelDescription` ≤ 100 characters, `listPrice` 0-10,000,000, `valueOfUse` 0-100,000.
- **CORS (SEC-05)**: only the origins in `CORS_ORIGINS` (a `*` stops startup), only `GET`, `POST`,
  `PATCH` and `PUT`, only the `Content-Type` and `X-Rep-Token` headers, and no credentials (no
  cookies are used).
- **Money values**: rendered inline as plain numbers (`netDisplay`, `diffDisplay`) or, in the
  detailed breakdown, as `{"value": "<exact decimal string>", "display": <rounded int>}` — the
  frontend should show `display` and never re-round `value` itself.
- **Casing**: camelCase on the wire everywhere, including the nested profile/current-situation/
  alternative objects (`app/api/state_schemas.py` uses a pydantic `alias_generator` so the
  Python/persistence layer can stay snake_case internally).
- **IDs**: conversation and rep-question IDs are UUIDv4, used directly in URLs. There is no
  enumerable integer ID anywhere (SEC-03: the conversation ID doubles as the employee's
  unguessable access token).
- **Auth**: `/api/rep/*` requires the header `X-Rep-Token: <REP_ACCESS_TOKEN>` (SEC-03), compared
  in constant time; an empty header is always refused, and an empty `REP_ACCESS_TOKEN` stops
  startup. Every other endpoint is unauthenticated — the conversation UUID is the access control.

## Conversations

### `POST /api/conversations`

Creates an empty conversation. 201, body: `ConversationResponse` (see below) with every field
empty/missing.

### `GET /api/conversations/{id}`

Read-only, no side effects (PER-05) — polling this endpoint never triggers computation beyond a
pure re-derivation from stored state. 200 or 404 `CONVERSATION_NOT_FOUND`.

Every conversation endpoint re-validates the stored state before using it. A stored state that no
longer passes validation gives 422 `CORRUPT_CONVERSATION_STATE`. This is defensive: every write
goes through the same validation, so it is not expected in practice.

`ConversationResponse`:

```jsonc
{
  "id": "uuid",
  "status": "active" | "waiting_for_rep",       // derived fresh every read from open blocking rep questions (free_text never blocks)
  "stateVersion": 0,                              // optimistic-lock version (PER-05)
  "busy": false,                                  // a turn/continuation holds the lease (PER-05)
  "profile": { "group": null, "occupation": null, "groupSource": "employee", "baseSalary": null, "commissions": null,
               "bonus": null, "pensionRatePercent": null, "studyFundRatePercent": null,
               "creditPoints": null, "childrenUpToMaxAge": null },
  "current": null,                                // or one of the four shapes under "Current situation" below
  "alternatives": [],                              // [{ "choice": "CAR-10", "participationOverride": null }, ...]
  "missingFields": ["occupation", "currentSituation", ...],   // BR-12: what the employee/agent must still supply
  "profileConsistency": { "status": "consistent" | "missing" | "not_in_table" | "mismatch",
                           "tableGroup": "ג" | null },          // BR-13
  "groupBudget": 4500 | null,                      // the stated group's budget from rules.json (UIE-02 "cost vs. budget")
  "familyTrackEligible": true | false | null,      // engine verdict on the children count; null until it is stated
  "repContactRequired": false,                     // Q2: true once the agent could not escalate without an employee number, until one is stored
  "today": null,                                   // or { "netDisplay", "breakdown", "facts" } once computable
  "alternativeResults": [],                        // one entry per requested alternative, see below
  "openQuestions": [ { "id": "uuid", "kind": "...", "questionText": "...", "status": "open",
                       "createdAt": "...", "scenario": "today" | "alt:CAR-10" | null } ],
  "messages": []                                   // the full transcript (Phase 5), see "Messages" below
}
```

`profileConsistency.status` is `consistent` also when the representative answered the conflict
with this exact group/occupation pair (`profile.groupSource: "rep_answer"`), even if it differs
from the table: the rep has the final word (BR-13, X14). The label stays only while that pair is
unchanged. While a conflict is unresolved, every verdict is withheld; today's net is withheld too
(`today: null`, `missingFields: []`) when today's car is a family-track car, because its gap share
depends on the unconfirmed group's budget. A stored `group` outside `groupOrder` is reported in
`missingFields` as `group`.

`repContactRequired` reveals only *whether* the employee number is needed, never the number.
`openQuestions[].scenario` is the question's target scenario, so the UI can mark which column is
waiting on the representative (`null` for `free_text`).

`busy` is true while a turn or continuation holds the lease, or a continuation is still owed
(PER-05) — the employee UI polls and disables the message box while this is true (UIE-06).

#### Messages

Each entry: `{ "id", "role": "user"|"assistant"|"tool"|"event", "content": {...}, "createdAt",
"continuationFor": "uuid"|null }`. A chat UI renders `user`/`assistant` rows by `content.text`;
`tool` rows (`{"tool", "callId", "result"}`) and plain `event` rows (a deterministic system note,
e.g. the recompute summary the follow-up is written from) are for debugging/audit, not meant to be
shown to the employee verbatim.

The one exception is the **rep-answer event**, appended in the same transaction that records a
representative's answer (PLAN.md §5.5 step 3, X20): `role: "event"`, `content: { "type":
"rep_answer", "questionId", "kind", "text" }`. `text` is a deterministic Hebrew line built from the
validated answer (`describe_rep_answer` in `app/domain/rep_answers.py`), e.g. `"סכום ההשתתפות: 350 ₪ ·
הערה: בתוקף מ-1/1"`; for `free_text` it is the rep's note verbatim. The employee screen shows it as
the representative's own words. It is the only way a `free_text` note reaches the employee (a
`free_text` answer owes no LLM follow-up). When replayed to the LLM it is prefixed
`[תשובת הנציג/ה]`, so the model never reads it as the employee's words.
`continuationFor` is set only on the one follow-up message answering a given representative
question (AGENT-07) — the `messages.continuation_for` column's UNIQUE index guarantees at most one
such row per question even under a retry race (PER-05).

`today.breakdown` (CALC-12, every field is a money value):
`gross, valueOfUse, maintenance, electricGross, taxable, taxRaw, credits, incomeTax,
nationalInsurance, health, pension, studyFund, participation, familyShare, net`.

`today.facts` and `alternativeResults[].facts` (UIE-02, `ScenarioFactsResponse`) describe what the
scenario *is*, independent of whether a net is shown — all whole-shekel display integers taken from
the catalogue, the CSV row, the occupation table or the stored state, never computed in the UI:

```jsonc
{ "kind": "car" | "waiver" | "no_car",
  "label": "ATTO 3 (2025)",
  "monthlyCost": 4100 | null,          // catalogue company cost; null for a waiver or a non-catalogue car
  "valueOfUse": 3130,                  // 0 for a waiver / no car
  "maintenance": 0,                    // the waiver maintenance amount
  "participation": 300,
  "participationSource": "employee" | "catalogue_default" | "rep_answer" | null,
  "isFamilyCar": false,
  "isElectric": true }                 // drive code in rules.electric.eligibleDriveCodes
```

`alternativeResults[]` entries:

```jsonc
{
  "choice": "CAR-10",
  "label": "ATTO 3 (2025)" | null,          // null only for a waiver whose occupation is not in the table
  "status": "ok" | "ineligible" | "missing" | "pending_rep",
  "eligible": true | false | null,           // null while a BR-13 group/occupation conflict is unresolved
  "reason": "הרכב מהקבוצה שלך או נמוכה ממנה",
  "netDisplay": 11693 | null,                 // null unless status is "ok"
  "diffDisplay": 661 | null,
  "explanation": "שווי שימוש 4,070 → 3,130 ₪ · +250 ₪ נטו החזר חשמל (מגולם)" | null,
  "facts": { ... } | null,                    // see above; null only together with label: null
  "breakdown": { ... } | null                 // CALC-12 breakdown, same shape as today.breakdown; only when status is "ok"
}
```

`status` meanings — in every state except `ok`, no net, diff, explanation or breakdown is returned:

| status | When |
|---|---|
| `ok` | Eligible and computed |
| `ineligible` | The engine refused it (BR-02/04/08); `reason` says why |
| `missing` | A BR-13 group/occupation conflict the employee has not yet confirmed or corrected — no verdict at all (`eligible: null`) |
| `pending_rep` | An open blocking rep question targets it: a disputed participation (BR-11, the question's target is `alt:<choice>`), or a BR-13 conflict already escalated as `profile_consistency` |

A refused waiver for a car-mandatory occupation is labelled `"ויתור על הרכב"` — DATA-08's "no
maintenance amount" means *not applicable*, never "₪0".

#### Current situation shapes

One of, discriminated by `kind`:

| kind | Fields | Meaning |
|---|---|---|
| `catalogue_car` | `carId`, `confirmedRegYear`, `participation?`, `participationSource?` | DATA-11 step 1: a catalogue pick, accepted only if `confirmedRegYear` matches the catalogue row |
| `resolved_vehicle` | `regYear`, `vehicleTypeCode`, `manufacturerCode`, `modelCode`, `participation?`, `participationSource?`, `equivalentKeys?`, `identificationSource?` | A non-catalogue car resolved via `/api/vehicles/search`. The key fields name the CSV row the calculation reads; `equivalentKeys` (default `[]`) lists the other rows of an `equivalent_candidates` result (Q5(i)), so the "several matching vehicles" uncertainty is stored, not collapsed. Every listed key must exist in the CSV (422 `VEHICLE_NOT_FOUND`) and agree with the main key on value of use and drive code (422 `EQUIVALENT_KEYS_DIFFER`) |
| `waiver` | `maintenance` | A stated car-waiver maintenance amount (today only; an alternative waiver always uses the occupation table amount, BR-09) |
| `no_car` | — | No company car and no waiver |

The `kind` values are snake_case on the wire; only field names are camelCase.

**Value sources (UIR-02).** `profile.groupSource`, `current.participationSource` and
`current.identificationSource` (`resolved_vehicle` only) are `"employee"` or `"rep_answer"` and
say who supplied the value. Only `POST /api/rep/questions/{id}/answer` ever sets `"rep_answer"`.
They are server-owned: a client may send them back (e.g. re-saving the `current` object it
received), but they are ignored on input. On every employee/agent write a rep label survives only
while the value it labels is unchanged (same group+occupation; same car and participation amount;
same CSV key) and otherwise becomes `"employee"`, so an employee can never mark their own value as
the representative's. Today's `facts.participationSource` reflects `current.participationSource`.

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
saved, so an invalid value fails with 422 and nothing is persisted:

| Code | When |
|---|---|
| `UNKNOWN_CATALOGUE_CAR` | `carId` (or an alternative's `choice`) is not in the catalogue |
| `REG_YEAR_MISMATCH` | `confirmedRegYear` differs from the catalogue row's registration year |
| `VEHICLE_NOT_FOUND` | a `resolved_vehicle` key, or one of its `equivalentKeys`, is not in the CSV |
| `EQUIVALENT_KEYS_DIFFER` | the `equivalentKeys` disagree with the main key on value of use or drive code |
| `CATALOGUE_CAR_NOT_IN_CSV` | a catalogue car has no CSV row (defensive: startup validation already refuses such a catalogue) |
| `UNKNOWN_GROUP` | `profile.group` is not in `groupOrder` (`details.allowed` lists the groups) |
| `VALIDATION_ERROR` | the body is outside its schema or the input bounds |

200 with the recomputed `ConversationResponse` on success, 404 `CONVERSATION_NOT_FOUND`, 409
`STATE_VERSION_CONFLICT` on a concurrent write race (PER-05 optimistic lock).

### `POST /api/conversations/{id}/compare`

Replaces the alternative list wholesale (BR-16: each entry is a catalogue `CAR-xx` id or the
literal `"waiver"` — anything else is a 422 `UNKNOWN_CATALOGUE_CAR` or a schema-level 422 before it
even reaches the engine). Body: `{ "alternatives": [{ "choice": "CAR-10", "participationOverride": null }, ...] }`.
Each choice may appear once (a repeated choice is a 422 `VALIDATION_ERROR`). `participationOverride`
is ignored on input: it exists only as a stored rep answer (UIR-02), which stays with its choice
whenever that choice is submitted again, so a client cannot set a participation that would be shown
as the representative's. 200 with the recomputed comparison, 404, 409 (same as PATCH).

### `POST /api/conversations/{id}/messages`

One employee turn (AGENT-01..11, Phase 5). Body: `{ "text": "<1-4000 chars>" }`. The agent runs a
bounded loop (`AGENT_MAX_TOOL_STEPS`, default 6) of tool calls — `update_profile`,
`set_current_situation`, `resolve_current_vehicle`, `list_catalogue`, `check_eligibility`,
`compare`, `ask_representative` — each persisted as it happens, then writes one guarded (SEC-07)
assistant message. 200 with the recomputed `ConversationResponse` (including the new `messages`).

- 404 `CONVERSATION_NOT_FOUND`.
- 409 `CONVERSATION_BUSY` if another turn or continuation already holds the turn lease (PER-05) —
  nothing is stored for this call in that case. Also 409 (same code) if the lease was lost to a
  concurrent request mid-turn; retry the message.
- 409 `STATE_VERSION_CONFLICT` on a concurrent state write race (rare — a turn already excludes a
  second turn via the lease above; this covers a rep answer landing mid-turn).
- 500 `INTERNAL_ERROR` if something unexpected fails mid-turn: nothing from the turn is stored and
  the lease is released, so the next message is accepted at once.

LLM faults are not HTTP errors (SEC-06). A failed, timed-out or empty LLM reply gives a 200 whose
last assistant message is the Hebrew "service unavailable" text, keeping whatever this turn's tools
already saved; an unknown tool or malformed tool arguments go back to the model as
`{"error": "UNKNOWN_TOOL"}` / `{"error": "INVALID_ARGUMENTS", "fields": [...]}`; a turn that reaches
`AGENT_MAX_TOOL_STEPS` or `AGENT_TURN_BUDGET_SECONDS` (default 60) ends with its own Hebrew text.
Amounts next to ₪ in the assistant text carry thousands separators (`11,032 ₪`), like the table.

`ask_representative` only ever creates a `rep_questions` row when the deterministic layer itself
already found something blocked this turn (a missing/disputed participation, a failed
`resolve_current_vehicle` call, or a `profileConsistency` of `mismatch`/`not_in_table`) — a
speculative call is rejected back to the agent with `{"error": "NOT_BLOCKED"}` and never reaches
the database. When the kind needs representative identification
(`profile_consistency`/`vehicle_identification`) and the employee has not yet set `rep-contact`
(Q2), the tool returns `{"error": "MISSING_REP_CONTACT"}` instead of creating the question (it is
sent later by `PUT .../rep-contact`, below). A question that is already open, or already created
this turn, is never sent twice: `{"error": "ALREADY_ASKED"}`. An identifying kind is one open
question per conversation; a `participation_amount` question is one per target scenario.

The tools also refuse what the employee did not say, so a model that skips a question cannot fill
the answer in itself (each error goes back to the model, never to the employee):

| Tool | Refused with | When |
|---|---|---|
| `compare` (and `check_eligibility`'s keep-for-later) | `NOT_CHOSEN_BY_EMPLOYEE` + `notChosen` | a car the employee's own messages do not name by its catalogue model name ("ATTO 3", "atto3"), and that is not already in the saved alternatives (e.g. picked on the screen); `waiver` unless the employee asked for one. A kind of car ("something electric") names none: the agent lists the cars and asks. Nothing is saved |
| `set_current_situation` | `NOT_STATED_BY_EMPLOYEE` | `catalogue_car` whose model or registration year the employee never wrote; `no_car` unless the employee said so ("אין לי רכב", or a bare "לא"/"אין" as the latest message) |
| `set_current_situation` | `VEHICLE_NOT_RESOLVED` | a `resolved_vehicle` key that no `resolve_current_vehicle` search returned in this conversation (or whose year the employee never wrote) |
| `update_profile`, `set_current_situation` | `rejected` field / `UNGROUNDED_AMOUNT` | an amount the employee never wrote. A 0 counts as written when the employee said they have none ("אין עמלות", "בלי בונוס", "ללא קרן השתלמות", "אין לי ילדים"), and the reply may then repeat that 0 |

`list_catalogue` takes `electricOnly` (only cars whose CSV drive code gets the electric bonus — a
plug-in never does) and marks each car `getsElectricBonus`. A `resolve_current_vehicle` search that
names a catalogue model with that car's registration year keeps the CSV verdict as it is and adds
`catalogueMatch` (the catalogue car and its key); saving that key stores the catalogue car, with its
company cost and family-track rule. Nothing is saved by the hint alone, since the employee may have
said the car is not the catalogue one.

Two deterministic details of the tools: an `occupation` given to `update_profile` in one gender
form ("מנהלת מוצר", "מנהל מוצר") is stored as the table's own name ("מנהל/ת מוצר"); any other
text is stored as typed and reported by `profileConsistency` as before. A `check_eligibility`
call that cannot answer yet (a group/occupation conflict, an unknown children count) adds the
asked-about choice to `alternatives`, so it is computed once the missing value arrives.

### `PUT /api/conversations/{id}/rep-contact`

Write-only (Q2, SEC-08): stores the employee number for the representative screen. Never echoed
back by this endpoint, by `GET /api/conversations/{id}`, or anywhere an LLM could read it. Body:
`{ "employeeNumber": "123456789" }`. 204, or 404.

If the agent was holding back an identifying question for want of this number (the conversation's
`repContactRequired` was true), storing it sends that question at once, so the employee does not
have to ask again in the chat. No LLM is called: the latest `ask_representative` call that was
refused with `MISSING_REP_CONTACT` is re-run through the same tool, under the turn lease, with the
same checks: it is sent only if the blockage still exists and no such question is open. On
success the tool-call rows and one fixed Hebrew assistant message ("…שלחתי את השאלה לנציג/ה…")
are appended, and `GET` then shows the open question and `status: "waiting_for_rep"`. Otherwise
(the blockage was resolved meanwhile, or a turn holds the lease) only the number is stored. The
number is committed before the question is attempted, and the response is 204 either way.

## Catalogue, occupations, vehicles

These never touch the database — they only read the startup-loaded, read-only `AppData`.

### `GET /api/catalogue?group=&familyEligible=`

Without `group`: the full 20-car catalogue. With `group`: only cars in that group or lower
(BR-02); add `familyEligible=true` to also include the two family-track cars (BR-04). Each row:
`id, group, manufacturerName, modelName, modelDescription, regYear, drive, listPrice, valueOfUse,
companyCost, employeeParticipationDefault, isFamilyCar`.

### `GET /api/groups`

The eligibility groups in `rules.groupOrder` with their budgets: `[{ "name": "א", "budget": 3500 },
...]`. The representative screen offers exactly these in a `profile_consistency` answer (the same
list the answer endpoint validates against).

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
  "candidateCount": 2,                                          // how many rows matched in all
  "distinguishingAttributes": ["listPrice", "valueOfUse"] }   // only populated when "ambiguous"
```

`status` is decided over every matching row, but `candidates` lists at most 200 of them (SEC-05:
a broad search such as a single letter, or none at all, matches tens of thousands of rows);
`candidateCount` is the full count. Text matching ignores case and repeated spaces.

`equivalent_candidates` (Q5(i)) means several CSV rows remain but all agree on every
calculation-relevant field (value of use and drive code) — the UI should present this as "several
matching vehicles, same calculation," never silently collapse it into one confirmed identity.

## Representative screen

Every route below requires `X-Rep-Token`; its absence or mismatch is 401 `UNAUTHORIZED`.

Rows are created only by the agent's `ask_representative` tool. The contract here: whatever row
exists with a given `kind` and `target`, these endpoints answer it deterministically and
correctly, and the representative never sees more than UIR-05's allow-list. The representative UI
(`/rep` in the frontend) is a thin client over exactly these three routes plus the public
`/api/groups`, `/api/occupations` and `/api/vehicles/search`.

### `GET /api/rep/questions?status=open`

Lists questions (default `status=open`; `status` must be `open`, `answered` or `cancelled`,
otherwise 422), ordered by `createdAt`. Each: `id, kind, questionText, status, createdAt,
scenario, answeredAt` (`scenario` is the target, e.g. `"today"` / `"alt:CAR-10"`, null for
`free_text` and `profile_consistency`). `questionText` names a car by its label, e.g. "העובד/ת
מערער/ת על סכום ההשתתפות עבור ATTO 3 (2025)".

### `GET /api/rep/questions/{id}`

Full detail, or 404 `REP_QUESTION_NOT_FOUND`: `id, conversationId, kind, context, questionText,
status, createdAt, answeredAt, repContact, scenario, answer, answerNote`. `answer`/`answerNote` are the rep's own validated answer
and note (`null` while open), for the answered-state view. `context` is whatever allow-listed
fields the question was created with (UIR-05) — this endpoint never joins in anything else (no
salary data). `repContact` (Q2's employee number) is populated *only* for `kind` in
`{profile_consistency, vehicle_identification}` — `null` for `participation_amount` and
`free_text` even if the employee set one.

`context` allow-list per kind (built by the agent's `ask_representative` tool):

| kind | `context` keys |
|---|---|
| `participation_amount` | `scenario` (`"today"` or `"alt:<choice>"`), `carLabel` (e.g. `ATTO 3 (2025)`), `group`. The rep screen shows the car name, never the `CAR-xx` id; questions created before this change may still carry a `choice` key, which the screen does not display |
| `vehicle_identification` | `scenario`, `statedName` (the make/model text the employee gave), `statedRegYear`, `candidateCount`, `candidates` (up to 25 CSV rows the search matched, same shape as `/api/vehicles/search` candidates) |
| `profile_consistency` | `statedGroup`, `statedOccupation`, `tableGroup` |
| `free_text` | none — the question text is the agent's note |

A `vehicle_identification` question is allowed once a current-car CSV search came back
`ambiguous`/`not_found` and no later resolution or current-situation write superseded it — in the
same turn *or an earlier one* (the employee is first asked to narrow, and escalates in a later
message). The orchestrator replays the persisted tool rows to find that search
(`failed_vehicle_search_from_history` in `app/agent/tools.py`) and re-runs it to list the
candidates.

### `POST /api/rep/questions/{id}/answer`

Body: `{ "kind": "<must match the question's own kind>", "answer": { ...kind-specific... }, "note": "optional free text" }`.

| kind | `answer` shape |
|---|---|
| `participation_amount` | `{ "amount": "300" }` (`0 ≤ amount ≤ 99999`) |
| `vehicle_identification` | `{ "regYear", "vehicleTypeCode", "manufacturerCode", "modelCode" }` — must resolve in the CSV |
| `profile_consistency` | `{ "group": "ג", "occupation": "מנהל/ת מוצר" | null }` — `group` must be in `groupOrder`, `occupation` (if given) must be in the table |
| `free_text` | `{ "note": "..." }` (non-empty); never changes any engine input |

On success (200, body: the answered `RepQuestionDetailResponse`): the question is marked
`answered` (a second attempt is 409 `REP_QUESTION_ALREADY_ANSWERED` — exactly one of two
concurrent answers wins this race, PER-05), a rep-answer event is appended to the conversation
(see "Messages"), and — unless the kind is `free_text` — the conversation's state is updated at
the question's `target` with source `rep_answer` and recomputed in the same request; the one LLM
follow-up then runs as a background task (sweeper-retried, PER-05).

| Status | Code | When |
|---|---|---|
| 422 | `WRONG_QUESTION_KIND` | `kind` differs from the question's own kind |
| 422 | `INVALID_ANSWER` | `answer` does not fit the kind's shape: an out-of-range or missing amount, a missing key field, an empty `free_text` note |
| 422 | `VEHICLE_NOT_FOUND` | the vehicle key is not in the CSV |
| 422 | `UNKNOWN_GROUP` / `UNKNOWN_OCCUPATION` | the group is not in `groupOrder`, or the occupation is not in the table |
| 422 | `OCCUPATION_REQUIRED` | a `profile_consistency` answer has no `occupation` while the employee's stated occupation is not in the table (BR-13: only a table occupation settles that conflict) |
| 422 | `INVALID_QUESTION_TARGET` | the answer cannot be applied where the question points, e.g. a participation for today's car after the employee removed that car |
| 404 | `REP_QUESTION_NOT_FOUND` | no such question |
| 404 | `CONVERSATION_NOT_FOUND` | the question's conversation no longer exists |
| 409 | `REP_QUESTION_ALREADY_ANSWERED` | the question was already answered |
| 409 | `STATE_VERSION_CONFLICT` | the conversation's state changed during the answer; retry |

## Health

### `GET /api/health`

`{ "status": "ok", "dataLoaded": bool, "dbReachable": bool, "rulesVersion", "vehicleCount",
"catalogueCount", "occupationCount", "warnings": [...] }`. Never fails the request itself if the
DB is down — `dbReachable: false` is a normal response, not a 503, so a monitoring probe gets a
clean signal either way.

## Frontend client

`frontend/src/api/client.ts` is the thin typed fetch client over these endpoints (types from
`types.generated.ts`); it maps the error envelope to an `ApiError` carrying `status`/`code`. In
development, Vite proxies `/api` to the backend (`VITE_API_PROXY_TARGET`, default
`http://127.0.0.1:8000`), so the client uses relative URLs; set `VITE_API_BASE_URL` to call a
backend on another origin instead (it must then be listed in `CORS_ORIGINS`).

`repApi` in the same file covers the three `/api/rep/*` routes; every call takes the rep token and
sends it as `X-Rep-Token`. The representative screen is served at `/rep` by the same frontend.

## What is deliberately not here

- An endpoint to *create* a rep question directly — `ask_representative` is a tool the agent calls
  internally, gated on a deterministically-detected blocked state, not a public HTTP action in its
  own right.
- Any endpoint that reveals the turn-lease/continuation machinery itself to a client — PER-05's
  primitives (`acquire_turn_lease`, `release_turn_lease`, the sweeper) exist in
  `app/persistence/repositories.py` / `app/agent/sweeper.py` and are tested directly
  (`tests/integration/test_per05_concurrency.py`, `tests/integration/
  test_continuation_sweeper.py`); `busy` on `ConversationResponse` is the only client-visible
  trace of them.
