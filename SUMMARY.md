# Summary / סיכום

## עברית

**מצב:** כל השלבים המתוכננים (1–10) הושלמו. פקודת הבדיקה המלאה (`scripts\check.ps1 -Phase 10`) עוברת, וגם הרצה של הוראות ה-README בהעתק נקי של המאגר. התסריט המלא, טבלת הכללים ומקורות המידע נמצאים ב-[docs/GUIDELINES.md](docs/GUIDELINES.md). הוראות ההפעלה נמצאות ב-[README.md](README.md).

### מה עובד

- **מנוע חישוב דטרמיניסטי** (`backend/app/domain/`): נטו חודשי לפי לוחות 2025, שווי שימוש בבסיס המס ובביטוח הלאומי, השתתפות כניכוי נטו בלבד, החזר חשמל מגולם (הנטו עולה ב-250 ₪ בדיוק, ללא עיגול), חלק העובד/ת במסלול ברוכת ילדים, ויתור עם אחזקה חייבת במס. ששת עובדי הייחוס תואמים לגיליון "חישובים" בדיוק, כולל מס, ביטוח לאומי ובריאות. אותו חישוב חל גם על "היום", כך שרכב חשמלי או משפחתי כבר היום מחושב נכון.
- **כללים מקובץ הגדרות** (`config/rules.json`): תקציבים, קבוצות, מסלולים וסכומים. בדיקה מכשילה את הבנייה אם סכום עסקי נכתב בקוד. בפיילוט מחליפים קבצים, לא קוד, ואימות בעלייה עוצר עם הודעה ברורה כשהנתונים לא עקביים.
- **מאגר רשות המסים**: 77,988 רשומות בקידוד windows-1255. שליפה לפי המפתח המלא (שנת מס, שנת רישום, סוג רכב, תוצר, דגם) ולא לפי שם. לרכב שאינו בקטלוג: חיפוש, שאלות צמצום, ואם צריך שאלה לנציג/ה. המערכת לא בוחרת רכב לפי שם.
- **בוט בעברית עם כלים**: שואל רק על מה שחסר, מפעיל 7 כלים שכולם מסתיימים בקוד המנוע, ושולח שאלה לנציג/ה רק כשהקוד זיהה חסימה אמיתית. ה-guard חוסם כל מספר שלא מופיע בדברי העובד/ת או בתוצאות הכלים, וכל ניסוח של פסיקת זכאות. במקומם מוצגת תבנית קבועה.
- **מסך עובד** (מימין לשמאל): צ׳אט, כרטיס נתונים לעריכה, בחירת המצב היום והחלופות, וטבלת השוואה. לכל חלופה מוצגים הרכב או הוויתור, הזכאות והסיבה, העלות מול התקציב, ההשתתפות ומקורה, שווי השימוש, החזר החשמל או האחזקה, נטו משוער, ההפרש מול היום והסבר בשתי שורות. הדפדפן לא מחשב שום מספר.
- **מסך נציג** (`/rep`): שאלות פתוחות, ולכל שאלה רק המידע שהיא צריכה, בלי נתוני שכר. התשובה מוקלדת לפי סוג השאלה. השיחה של העובד/ת ממשיכה מאותה נקודה עם הודעת המשך אחת בדיוק, גם אחרי רענון וגם כשכמה לשוניות פתוחות.
- **שמירת מצב** ב-PostgreSQL: שיחות, שאלות ותשובות נציג. רענון בכל אחד מהמסכים משחזר את המצב.
- **ספקי מודל שפה**: `scripted` (לא מקוון, ברירת המחדל וכל הבדיקות), ו-Anthropic, Gemini, OpenRouter, Groq או כל שירות אחר עם ממשק תואם OpenAI. ההחלפה נעשית במשתני סביבה בלבד. הגדרה שגויה עוצרת את העלייה, ואין נפילה שקטה לספק אחר.
- **הקשחה**: לוגים בלי נתוני שכר, מגבלות קלט, CORS מצומצם, הודעות שגיאה בעברית, טיפול בנפילות של מודל השפה, ובדיקות נגישות (axe) ב-375 וב-1440 פיקסלים.

### זרימת הנתונים למודל השפה ותנאי פרטיות לפיילוט (SEC-08)

- **מה נשלח**: רק במצב חי. נשלחים הוראות המערכת, הודעות העובד/ת אחרי השחרה, ותצוגה מצומצמת של תוצאות הכלים: סכומי תצוגה, סטטוסים, סיבות ושדות חסרים. תשובת הנציג/ה נשלחת גם היא, עם התווית "תשובת הנציג/ה", כדי שהודעת ההמשך תתייחס אליה.
- **מה לא נשלח**: פירוט חישוב מלא, שורות ביקורת, קוד הנציג, שיחות אחרות, ומספר העובד. מספר העובד מוזן בשדה ייעודי, נשמר מחוץ לשיחה, ומוצג רק לנציג/ה בשני סוגי שאלות.
- **השחרה**: לפני שמירה ולפני שליחה, מספרים בני 9 ספרות, טלפונים ואימיילים מוחלפים בסימון. הבוט לא שואל על שם, ת״ז, טלפון, כתובת או פרטי בנק. מתחת לשדה ההקלדה מופיעה הודעה שהשיחה מעובדת בשירות AI חיצוני.
- **במצב `scripted`** אין שום העברה החוצה.
- **לפני נתוני עובדים אמיתיים** צריך: הסכם עיבוד מידע עם ספק המודל, חשבון שלא מאמן על הקלט (מכסת החינם של Gemini כן מאמנת), מגבלת שמירה אצל הספק ובמסד הנתונים, ואישור של הגורם האחראי על פרטיות. כל זה עוד לא קיים.

### מגבלות

- **ה-`scripted` הוא כלי הדגמה ובדיקה**: הוא מבין ניסוחים קבועים בלבד (ב-README יש ניסוחים שנבדקו). הבנה של טקסט חופשי דורשת ספק חי.
- **ספקים חיים נבדקו חלקית**: Gemini נבדק בקריאות אמיתיות. קריאות הכלים, הטיפול בשגיאת מכסה (429) והחתימות של Gemini 3 עבדו, אבל השיחה החיה לא הגיעה למספרי E-001: המודל חיפש את הרכב במאגר במקום בקטלוג, ומכסת החינם נגמרה. OpenRouter ו-Groq נבדקו רק מול HTTP מדומה. Anthropic לא נקרא ישירות. דרך שירות תואם OpenAI (`openai_compatible`, מודל `claude-sonnet-5-5`) שלושה תורות בשיחה ידנית הושלמו עם קריאות כלים אמיתיות ובלי הפרות guard. בתור הרביעי קריאה אחת עברה את מגבלת 20 השניות. מול שירות איטי יש להעלות את `LLM_TIMEOUT_SECONDS` ואת `TURN_LEASE_SECONDS` יחד.
- **חמישה תרחישים חיים** (`openai_compatible`, מודל `gpt-6-sol`, 2026-10-22): בקשה עמומה ("חשמלי"), בלי רכב היום, בחירה מקבוצה נמוכה, שינוי דעה, ותשובה עמומה ("הזול ביותר"). אחרי התיקונים ארבעה הגיעו לחישוב מלא במספרי המנוע (E-001 בדיוק: 11,032 → 11,693, +661), ובחמישי הבוט ביקש לבחור דגם בשמו. אף רכב לא הושווה בלי שהעובד/ת נקב/ה בשמו. זמני תור: 6-105 שניות, ולכן הורץ עם `LLM_TIMEOUT_SECONDS=60`.
- **בחירת רכב בצ׳אט היא לפי שם הדגם בקטלוג** (ATTO 3, atto3). שם בעברית ("אטו 3"), מספר ברשימה ("השני") או "כן" להצעה של הבוט לא נחשבים בחירה, והבוט מבקש את שם הדגם. בבוררי המסך אין מגבלה כזו.
- **מספרים במילים** ("ילד אחד") לא נקלטים, והבוט שואל שוב. "אין עמלות" נקלט כ-0.
- **"אין רכב"** מזוהה לפי ניסוח ("אין לי רכב", "בלי רכב", או "לא"/"אין" כתשובה). זו היוריסטיקה.
- **טענת "נרשם"**: הנחיה למודל בלבד, לא נאכפת בקוד. ה-guard בודק מספרים ופסיקות זכאות, לא טענות על שמירה.
- **זמן תגובה לא נמדד בתנאים תקינים**: המדידה היחידה (Gemini, מכסת חינם) הייתה בעיקר שגיאות מכסה. צריך מדידה חוזרת עם חשבון בתשלום.
- **בדיקות הדפדפן**: Chromium בלבד, עם הספק הלא-מקוון בלבד. axe מוצא רק הפרות שניתנות לזיהוי אוטומטי, ולא נעשתה בדיקה עם קורא מסך.
- **הרשאת נציג**: קוד משותף אחד, בלי זהות לכל נציג/ה ובלי תיעוד מי ענה. אין אפשרות לבטל שאלה או לענות "אין מידע" מלבד תשובה חופשית.
- **הערת הנציג/ה נשלחת למודל השפה**: אין אכיפה בקוד שהיא לא תכיל פרטים מזהים.
- **מגבלת גודל הבקשה** בודקת רק `Content-Length`. בפיילוט יש לאכוף אותה גם ב-reverse proxy.
- **העלאת תלוש או חוזה** (אופציונלית ב-SPEC) לא מומשה.
- **רכב רגיל שעולה יותר מתקציב הקבוצה**: הכללים לא מגדירים מי משלם את הפער, ולכן המערכת מזהירה ולא מציעה את הרכב.
- **רשימת הקבוצות בעריכת הפרופיל** נגזרת מטבלת העיסוקים, ולא מ-`GET /api/groups`.
- `types-openpyxl` לא הותקן במחשב הפיתוח (בעיית רשת, ראו README).

### מה פיילוט צריך

1. נתוני אמת במקום נתוני הדמו: כללים, קטלוג, עיסוקים, מאגר רשות המסים העדכני ולוחות המס של השנה. הכול בהחלפת קבצים.
2. חיבור למערכת השכר ולמערכת צי הרכב: שכר, קבוצה, עיסוק והשתתפות בפועל, במקום הקלדה.
3. ספק מודל שפה בחשבון בתשלום שלא מאמן על הקלט, עם הסכם עיבוד מידע ומדיניות שמירה, ובדיקת עשן מלאה ומדידת זמני תגובה מולו.
4. SSO והרשאות לנציגים, עם תיעוד מי ענה.
5. החלטות שהכללים לא מכסים: רכב מעל התקציב, מה עושים בשאלה שאין לה תשובה, והאם מותר לשלוח תלוש לשירות AI חיצוני.
6. פריסה: reverse proxy עם TLS ומגבלת גודל בקשה, גיבוי למסד הנתונים, וניטור (`/api/health` ושורות הלוג).

## English

**Status:** every planned phase (1–10) is complete. The full gate (`scripts\check.ps1 -Phase 10`) passes, and so does running the README instructions in a clean copy of the repository. The full script, the rules table and the data sources are in [docs/GUIDELINES.md](docs/GUIDELINES.md) (Hebrew). Run instructions are in [README.md](README.md).

### What works

- **Deterministic engine** (`backend/app/domain/`): monthly net from the 2025 tables; value of use in the income-tax and national-insurance bases; participation as a net-only deduction; the electric bonus grossed up so net rises by exactly 250 ₪ (no rounding); the family-track employee share; a waiver with a taxable maintenance allowance. All six reference employees match the `חישובים` sheet exactly, including tax and national insurance plus health. "Today" uses the same calculation, so a car that is already electric or on the family track is computed correctly.
- **Rules from a config file** (`config/rules.json`): budgets, groups, tracks and amounts. A test fails the build if a business amount is hardcoded. A pilot swaps files, not code, and startup validation stops with a clear message when the data is inconsistent.
- **Tax Authority database**: 77,988 rows in windows-1255. Lookup by the full key (tax year, registration year, vehicle type, manufacturer, model), never by name. A non-catalogue car goes through search, narrowing questions and, if needed, a representative question. The system never picks a car by name.
- **Hebrew agent with tools**: asks only for what is missing, calls 7 tools that all end in the engine, and escalates to the representative only when code detected a real blockage. The output guard blocks any number not found in the employee's words or tool results, and any eligibility-verdict phrasing, showing a fixed template instead.
- **Employee screen** (RTL): chat, an editable profile, current-situation and alternative pickers, and the comparison table. Each alternative shows the car or waiver, eligibility and reason, cost vs. budget, participation and its source, value of use, the electric bonus or maintenance, estimated net, the diff vs. today and a two-line explanation. The browser computes no number.
- **Representative screen** (`/rep`): open questions, each showing only what it needs and no salary data, and a typed answer per question kind. The employee's conversation resumes from the same point with exactly one follow-up, after a refresh and with several tabs open.
- **Persistence** in PostgreSQL: conversations, questions and answers. A refresh on either screen restores the state.
- **LLM providers**: `scripted` (offline, the default and every test), plus Anthropic, Gemini, OpenRouter, Groq or any other OpenAI-compatible endpoint, switched by environment variables only. A misconfiguration stops startup; there is no silent fallback.
- **Hardening**: logs without salary data, input limits, a narrow CORS policy, Hebrew error messages, LLM fault handling, and axe accessibility checks at 375 px and 1440 px.

### LLM data flow and pilot privacy prerequisites (SEC-08)

- **What is sent**, in live mode only: the system instructions, the employee's messages after redaction, and a compact view of tool results (display amounts, statuses, reasons, missing fields). The representative's answer is sent too, labelled as theirs, so the follow-up can refer to it.
- **What is never sent**: full calculation breakdowns, audit rows, the rep token, other conversations, and the employee number. The employee number is entered in a dedicated field, stored outside the conversation, and shown only to the representative for two question kinds.
- **Redaction**: before storing or sending, 9-digit numbers, phone numbers and emails are replaced with a placeholder. The bot never asks for a name, ID, phone, address or bank details. A notice under the chat input says messages are processed by an external AI service.
- **In `scripted` mode** nothing leaves the machine.
- **Before real employee data**, a pilot needs a data-processing agreement with the LLM vendor, an account that does not train on inputs (Gemini's free tier does), a retention limit at the vendor and in the database, and sign-off from whoever owns privacy. None of these exist yet.

### Limitations

- **`scripted` is a demo and test tool**: it understands fixed phrasings only (tested phrasings are in the README). Free-text understanding needs a live provider.
- **Live providers are partly verified**: Gemini was called for real. Tool calls, quota (429) handling and Gemini 3 thought signatures worked, but the live conversation did not reach the E-001 numbers: the model searched the CSV instead of the catalogue, and the free-tier quota ran out. OpenRouter and Groq are tested against mocked HTTP only. Anthropic was never called directly. Through an OpenAI-compatible endpoint (`openai_compatible`, model `claude-sonnet-5-5`), three turns of a manual conversation completed with real tool calls and no guard violations; on the fourth, one call exceeded the 20-second limit. Behind a slow endpoint, raise `LLM_TIMEOUT_SECONDS` and `TURN_LEASE_SECONDS` together.
- **Five live scenarios** (`openai_compatible`, model `gpt-6-sol`, 2026-10-22): a vague request ("electric"), no car today, a lower-group choice, a change of mind, and an ambiguous answer ("the cheapest"). After the fixes, four reached a full engine-computed comparison (E-001 exactly: 11,032 → 11,693, +661); in the fifth the bot asked the employee to choose a model by name. No car was compared without the employee naming it. Turns took 6-105 s, so the run used `LLM_TIMEOUT_SECONDS=60`.
- **Choosing a car in chat means writing its catalogue model name** (ATTO 3, atto3). A Hebrew transliteration ("אטו 3"), a list position ("the second") or "yes" to the bot's suggestion is not a choice, and the bot asks for the model name. The screen's pickers have no such limit.
- **Numbers in words** ("ילד אחד") are not accepted and are asked again. "אין עמלות" is accepted as 0.
- **"No car today"** is recognised by phrasing ("אין לי רכב", "בלי רכב", or a bare "לא"/"אין" answer). This is a heuristic.
- **A claim that something was "recorded"** is forbidden by the prompt only, not enforced in code. The guard checks numbers and eligibility verdicts, not claims about saving.
- **Latency was not measured under healthy conditions**: the only live measurement (Gemini free tier) was mostly quota errors. It needs a re-run on a paid account.
- **Browser tests**: Chromium only, with the offline provider only. axe finds only automatically detectable violations, and no screen-reader test was done.
- **Representative access** is one shared code: no per-rep identity and no record of who answered. A question cannot be cancelled or answered "no information" except by a free-text reply.
- **The representative's note is sent to the LLM**; nothing in code stops it from containing identifying details.
- **The body-size cap checks `Content-Length` only**; a pilot should enforce it at the reverse proxy too.
- **Payslip or contract upload** (optional in SPEC) is not built.
- **A regular car that costs more than its group budget**: the rules do not say who pays the gap, so the system warns and does not offer that car.
- **The profile editor's group list** is derived from the occupation table rather than `GET /api/groups`.
- `types-openpyxl` is not installed on the dev machine (network issue, see README).

### What a pilot needs

1. Real data instead of the demo data: rules, catalogue, occupations, the current Tax Authority file and the current year's tax tables, all by swapping files.
2. Integration with payroll and the fleet system (salary, group, occupation, actual participation) instead of typing.
3. A paid LLM account that does not train on inputs, with a data-processing agreement and a retention policy, plus a full smoke test and a latency measurement against it.
4. SSO and permissions for representatives, with a record of who answered.
5. Decisions the rules do not cover: a car above the budget, a question with no answer, and whether a payslip may be sent to an external AI service.
6. Deployment: a reverse proxy with TLS and a body-size limit, database backups, and monitoring (`/api/health` and the log lines).
