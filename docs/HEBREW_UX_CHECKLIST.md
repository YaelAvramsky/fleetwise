# Hebrew UX review checklist

Extra evidence for PLAN.md Phase 8 (task 5), not a gate. Reviewed on 2026-10-21 from screenshots of the production build in Chromium at 1440 px: an E-001 comparison, the pending state after a disputed participation, the rep's answer form, and the resumed comparison. Items marked *(E2E)* are also asserted automatically in `frontend/e2e/`. Accessibility (axe) and the 375 px layout were left to Phase 9 (see the end of this file).

## Checked and OK

- [x] Both screens are right-to-left: the chat is on the right, the table's row labels are on the right, and Hebrew labels align right (`<html lang="he" dir="rtl">`, covered by `src/test/index-html.test.ts`).
- [x] Amounts render correctly inside Hebrew text: `11,032 ₪`, `+661 ₪` and `-3,522 ₪` keep their sign and shekel sign in place, because each amount is an isolated `<bdi>` *(E2E: exact texts)*.
- [x] Numbers in the comparison use thousands separators and are rounded to the shekel only for display *(E2E: all six references)*.
- [x] Every user-facing string is Hebrew, with gender-inclusive forms (את/ה, זכאי/ת). English appears only in car model names, which are in English in the catalogue and the Tax Authority data.
- [x] The two-line explanation reads as plain language and matches SPEC.md's "למה" lines word for word *(E2E)*.
- [x] Status wording is distinct and colour-coded: זכאי/ת (green), לא זכאי/ת, and ממתין לתשובת הנציג (amber). A withheld net says "לא מוצג", never ₪0 *(E2E)*.
- [x] While a question is open, a banner says the rep was asked and that the comparison will update automatically, and today's net stays visible *(E2E)*.
- [x] The rep's answer appears in the employee's chat labelled הנציג/ה, and the follow-up carries the badge "עדכון אחרי תשובת הנציג" *(E2E)*.
- [x] The rep screen shows only the question's context, under "מוצגים רק הפרטים הדרושים לשאלה - ללא נתוני שכר" *(E2E: no salary figure on the page)*.
- [x] The privacy notice sits under the chat input.
- [x] Fixed in this phase: the offline advisor's narrowing question named fields in English (`listPrice`, `valueOfUse`). They are now Hebrew (מחיר המחירון, שווי השימוש מהתלוש).

## Findings from this review, fixed in Phase 9

- [x] **Profile card shows raw decimals:** "18500.0", "0.0", "6.0" instead of "18,500", "0", "6". Fixed: every amount, rate and count is shown in display format, and the editor opens with plain numbers (`ProfileCard.test.tsx`, `format.test.ts`).
- [x] **Offline advisor's chat amounts are unformatted:** "נטו 11032 ₪" while the table shows "11,032 ₪". Fixed at the source (the scripted provider and the follow-up text), and for every provider by a deterministic pass that regroups amounts next to ₪ after the SEC-07 guard has accepted the reply (`test_messages_api.py`, `test_amount_format.py`, which also checks that the guard sees the same numbers).
- [x] **The rep sees an internal id:** the question title read "…עבור CAR-10" and the context row "רכב בחלופה: CAR-10". Fixed: the title and the scenario row use the car's name ("חלופה: ATTO 3 (2025)"), and the `choice` field is no longer created or displayed (`test_rep_resume_flow.py`, `RepDashboardPage.test.tsx`, `rep-escalation.spec.ts`).

Accessibility (axe at 375 px and 1440 px, both screens, light and dark) is now automated in `frontend/e2e/accessibility.spec.ts`.
