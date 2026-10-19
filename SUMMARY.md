# Summary / סיכום

## עברית

**מצב נוכחי:** שלב 3 (מנוע חישוב וזכאות) הושלם, בנוסף לשלבים 1–2. קיים מנוע נטו דטרמיניסטי וטהור (`backend/app/domain/`): חישוב מס/ביטוח לאומי/בריאות/זיכוי נקודות/זיכוי פנסיה לפי מדרגות 2025, גילום מדויק של החזר החשמל (250 ₪ נטו בדיוק, פתרון ליניארי מדויק ולא קירוב), חלק העובד בפער המסלול המשפחתי, וכללי זכאות (קבוצה, מסלול משפחתי, ויתור, התאמת קבוצה-עיסוק). כל ששת העובדים לדוגמה (`חישובים`) משוחזרים **בדיוק** (נטו, מס, ביטוח לאומי+בריאות, גילום חשמל, חלק משפחתי), וגם 16 תרחישי X נוספים מה-PLAN (גבולות מדרגות, תקרת ביטוח לאומי, רכב חשמלי היום, מסלול משפחתי היום, ועוד). הסברי שתי-השורות (`explain_he.py`) משוחזרים **מילה במילה** מול עמודת ה"למה" בגיליון העזר. כיסוי ענפים (branch coverage) על קוד המנוע: 97%. **אין עדיין** סוכן שיחה, שכבת API/מסד נתונים, או מסכי עובד/נציג - אלה נבנים בשלבים 4–7.

**מגבלות נוכחיות:**
- חבילת `types-openpyxl` (טיפוסים ל-mypy) לא הותקנה עקב חסימת הרשת המקומית (ראו README, "Troubleshooting"); נוסף פטור (`ignore_missing_imports`) ב-`pyproject.toml` במקומה. אינו משפיע על נכונות הקוד, רק על רמת בדיקת הטיפוסים הסטטית של ספריית צד-שלישי שאינה מסוגלת לספק טיפוסים.
- התגלה ותוקן באג קיים משלב 1: נתיבי קובצי הנתונים ב-`settings.py` היו יחסיים ל-תיקיית `backend/` ולא לשורש המאגר, כך שבפועל לא היו עובדים כברירת מחדל; עודכנו לנתיב מוחלט המחושב ממיקום `settings.py` עצמו, ואינם תלויים בתיקיית העבודה בזמן ההרצה.
- התגלה ותוקן באג קיים משלב 1: `check.ps1` הפעיל את `mypy` בלי `--config-file`, ומכיוון שגילוי הקונפיגורציה של mypy תלוי בתיקיית העבודה (ולא בנתיב שנבדק), זה "עבד בטעות" בשלב 1 (שלא היו בו ייבואים לא-מטופסים) אך היה נכשל בשקט בשלב 2 (openpyxl). תוקן על ידי ציון `--config-file` במפורש.
- המנוע (`comparison.py`) מצפה שהזכאות לכל חלופה תחושב מראש על ידי הקורא (`eligibility.py`); הוא אינו יוצר שאלות לנציג בעצמו ואינו מחליט מתי לחשוף חלופה - זו אחריות שכבת הסוכן/API שתיבנה בשלבים 4–5. זו הפרדת אחריות מכוונת (domain טהור, ללא I/O והחלטות תזמון), לא פער.
- `rep_answers.apply_rep_answer` בנוי סביב מטרה כללית (סוג תשובה + שדה), ולא סביב סכמת `rep_questions` המלאה של שלב 4 (שעדיין לא קיימת); המיפוי המדויק בין שאלה שמורה במסד הנתונים לבין קריאה לפונקציה הזו ייבנה בשלב 4.

**מה פיילוט צריך (בהמשך):** מפתח API חיצוני ל-LLM (Anthropic), הסכם עיבוד מידע מול נותן ה-LLM לפני נתוני עובדים אמיתיים, טוקן גישה לנציג, והחלטה על SSO/ניהול הרשאות (לא בטווח ה-hackathon).

## English

**Current status:** Phase 3 (calculation and eligibility engine) is complete, on top of Phases 1–2. A pure, deterministic net-pay engine now exists (`backend/app/domain/`): income tax / national insurance / health / credit-point / pension-credit calculation against the 2025 brackets, an exact gross-up of the electric bonus (+250 net exactly, solved linearly rather than approximated), the family-track employee gap share, and eligibility rules (group, family track, waiver, group/occupation consistency). All 6 reference employees from the `חישובים` sheet are reproduced **exactly** (net, tax, NI+health, electric gross-up, family share), plus 16 additional rule-derived (X-series) scenarios from the plan (bracket boundaries, the NI ceiling, an electric car held today, a family car held today, and more). The two-line Hebrew explanations (`explain_he.py`) reproduce the reference sheet's own "why" column **word for word**. Branch coverage on the engine code: 97%. **Still missing:** the conversational agent, the persistence/API layer, and the employee/representative screens - these are built in Phases 4-7.

**Current limitations:**
- `types-openpyxl` (mypy type stubs) could not be installed because of the local network restriction (see README "Troubleshooting"); an `ignore_missing_imports` exemption was added to `pyproject.toml` instead. This affects only static type-checking depth for a third-party library that ships no stubs, not code correctness.
- Found and fixed a latent Phase 1 bug: the data-file paths in `settings.py` were relative to `backend/` rather than the repo root, so the defaults would not actually have resolved correctly. They now resolve from `settings.py`'s own file location, independent of the process's working directory.
- Found and fixed a latent Phase 1 bug: `check.ps1` ran `mypy` without `--config-file`. Because mypy's config discovery depends on the *current working directory*, not the path being checked, this happened to work in Phase 1 (no untyped third-party imports yet) but would have silently failed to apply the project's mypy config in Phase 2 (openpyxl). Fixed by passing `--config-file` explicitly.
- The engine (`comparison.py`) expects eligibility for each alternative to already be computed by its caller (`eligibility.py`); it does not create representative questions itself or decide when to surface an alternative - that belongs to the agent/API layer built in Phases 4-5. This is a deliberate separation of concerns (a pure domain layer with no I/O or timing decisions), not a gap.
- `rep_answers.apply_rep_answer` is built around a general target (answer kind + field), not around the full Phase-4 `rep_questions` schema (which does not exist yet); the exact mapping from a persisted question to a call of this function will be built in Phase 4.

**What a pilot will need (later phases):** an external LLM API key (Anthropic), a data-processing agreement with the LLM provider before any real employee data is used, a representative access token, and a decision on SSO/role-based access (out of scope for the hackathon).

## Data sources (DEL-07)

| File | Status |
|---|---|
| `קובץ הכללים לדוגמה ... (JSON).json` | Loaded and schema-validated as `config/rules.json` (plus 3 additions - see README "Configuration"). Every amount the engine uses (budgets, brackets, NI/health rates, the electric bonus, the family gap split) is read from this file - see `backend/tests/unit/test_no_business_literals.py`, which fails the build if a business number is ever hardcoded in `app/domain/`. |
| `נתוני האתגר ... (Excel).xlsx` | Catalogue (20 cars) and occupations (14 rows) sheets loaded and startup-validated (Phase 2). The `עובדים לדוגמה` and `חישובים` sheets are now used as golden-test fixtures (`backend/tests/fixtures/sample_employees.py`) - all 6 employees' net, tax, NI+health, electric gross-up and family share are asserted to match exactly. |
| `מאגר שווי שימוש ברכב 2026 ... (CSV).csv` | Loaded into an in-memory index (77,988 rows); exact lookup and text/year search both implemented and tested against the real file. |
