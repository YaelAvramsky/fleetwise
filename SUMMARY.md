# Summary / סיכום

## עברית

**מצב נוכחי:** שלב 1 (תשתיות) הושלם. קיים שלד פרויקט רץ: שרת FastAPI עם `GET /api/health`, אפליקציית React+TypeScript בעברית ו-RTL, מאגר PostgreSQL ב-Docker, וכלי בדיקה (ruff, mypy, ESLint, pytest, Vitest) מחוברים לפקודת שער אחת (`scripts\check.ps1`). **אין עדיין לוגיקה עסקית**: לא קיימים מנוע חישוב, קריאת קבצי הנתונים (CSV/Excel/JSON), סוכן, או מסכי עובד/נציג. אלה יבנו בשלבים 2–7 לפי `PLAN.md`.

**מגבלות נוכחיות:**
- בדיקות ה-Python (`ruff`, `mypy`, `pytest`) נכתבו אך לא אומתו על מכונת הפיתוח הנוכחית עקב חסימת רשת מקומית (ראו README, "Troubleshooting") שמנעה התקנת תלויות Python מ-PyPI. בדיקות ה-frontend (typecheck, lint, Vitest) רצו ואושרו.
- קובצי הנתונים (ה-CSV של רשות המסים, קובץ ה-Excel, וקובץ הכללים) עדיין לא נטענים על ידי הקוד.

**מה פיילוט צריך (בהמשך):** מפתח API חיצוני ל-LLM (Anthropic), הסכם עיבוד מידע מול נותן ה-LLM לפני נתוני עובדים אמיתיים, טוקן גישה לנציג, והחלטה על SSO/ניהול הרשאות (לא בטווח ה-hackathon).

## English

**Current status:** Phase 1 (Foundations) is complete. A runnable project skeleton exists: a FastAPI server with `GET /api/health`, a Hebrew RTL React+TypeScript app, a PostgreSQL database in Docker, and quality tooling (ruff, mypy, ESLint, pytest, Vitest) wired into a single gate command (`scripts\check.ps1`). **No business logic yet**: there is no calculation engine, no loading of the supplied data files (CSV/Excel/JSON), no agent, and no employee/representative screens. These are built in Phases 2–7 per `PLAN.md`.

**Current limitations:**
- The Python checks (`ruff`, `mypy`, `pytest`) were written but not yet verified on this dev machine, because a local network restriction (see README "Troubleshooting") blocked installing Python dependencies from PyPI. The frontend checks (typecheck, lint, Vitest) were run and pass.
- The supplied data files (Tax Authority CSV, Excel workbook, rules JSON) are not yet loaded by any code.

**What a pilot will need (later phases):** an external LLM API key (Anthropic), a data-processing agreement with the LLM provider before any real employee data is used, a representative access token, and a decision on SSO/role-based access (out of scope for the hackathon).

## Data sources (DEL-07)

| File | Status |
|---|---|
| `קובץ הכללים לדוגמה ... (JSON).json` | Present at repo root. Not yet loaded (Phase 2). |
| `נתוני האתגר ... (Excel).xlsx` | Present at repo root. Not yet loaded (Phase 2). |
| `מאגר שווי שימוש ברכב 2026 ... (CSV).csv` | Present at repo root. Not yet loaded (Phase 2). |
