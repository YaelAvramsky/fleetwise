// Every user-facing Hebrew string of the employee screen. Texts that carry
// amounts, reasons or explanations come from the backend engine instead.
import type { AlternativeStatus, ScenarioFacts } from './api/types'

export const he = {
  appTitle: 'יועץ הרכב',
  appSubtitle: 'מה יקרה לנטו שלך אם תחליף/י רכב, תעבור/י לחשמלי או תוותר/י על הרכב?',
  privacyNotice:
    'השיחה מעובדת על ידי שירות AI חיצוני. אין להזין שם, תעודת זהות או פרטי קשר.',
  newConversation: 'שיחה חדשה',
  loading: 'טוען…',
  loadFailed: 'לא הצלחתי לטעון את השיחה.',
  conversationNotFound: 'השיחה לא נמצאה. אפשר להתחיל שיחה חדשה.',
  retry: 'נסו שוב',

  chat: {
    title: 'שיחה',
    intro:
      'שלום! ספר/י לי מה מעניין אותך - רכב חשמלי, רכב אחר, מסלול ברוכת ילדים או ויתור על הרכב - ואבדוק מה זה עושה לנטו שלך. נתחיל מקבוצת הזכאות ומשכר הבסיס.',
    inputLabel: 'הודעה ליועץ',
    inputPlaceholder: 'לדוגמה: קבוצה ג, בסיס 18500, פנסיה 6%…',
    send: 'שליחה',
    sending: 'שולח…',
    busy: 'רגע, אני עוד עונה…',
    busyConflict: 'רגע, אני עוד עונה - ההודעה לא נשלחה. נסו שוב בעוד כמה שניות.',
    youLabel: 'את/ה',
    botLabel: 'היועץ',
    afterRepAnswer: 'עדכון אחרי תשובת הנציג',
  },

  waitingForRep: (count: number) =>
    count === 1
      ? 'שאלתי את הנציג. ההשוואה תתעדכן כאן אוטומטית כשתגיע תשובה.'
      : `שלחתי ${count} שאלות לנציג. ההשוואה תתעדכן כאן אוטומטית כשתגיע תשובה.`,

  profile: {
    title: 'הנתונים שלך',
    edit: 'עריכה',
    save: 'שמירה',
    saving: 'שומר…',
    cancel: 'ביטול',
    missing: 'חסר',
    none: 'לא נבחר',
    fields: {
      group: 'קבוצת זכאות',
      occupation: 'עיסוק',
      baseSalary: 'שכר בסיס חודשי (₪)',
      commissions: 'עמלות (₪)',
      bonus: 'בונוס (₪)',
      pensionRatePercent: 'פנסיה עובד (%)',
      studyFundRatePercent: 'קרן השתלמות עובד (%)',
      creditPoints: 'נקודות זיכוי',
      childrenUpToMaxAge: 'ילדים עד גיל 23',
    },
    invalidNumber: 'יש להזין מספר אי-שלילי',
    invalidPercent: 'יש להזין אחוז בין 0 ל-100',
    invalidInteger: 'יש להזין מספר שלם אי-שלילי',
    mismatch: (occupation: string, tableGroup: string) =>
      `לפי טבלת העיסוקים, ${occupation} שייך/ת לקבוצה ${tableGroup}. אפשר לתקן כאן, או לכתוב בצ׳אט שהנתון נכון ואשלח שאלה לנציג.`,
    notInTable: 'העיסוק שהוזן אינו בטבלת העיסוקים - יש לבחור עיסוק מהרשימה.',
    fixGroup: (group: string) => `תיקון לקבוצה ${group}`,
  },

  current: {
    title: 'המצב היום',
    change: 'שינוי',
    notSet: 'עדיין לא צוין מה המצב היום.',
    modes: {
      catalogue: 'רכב מהקטלוג',
      search: 'חיפוש במאגר רשות המסים',
      waiver: 'ויתור (אחזקת רכב)',
      noCar: 'אין רכב',
    },
    catalogueCar: 'הרכב',
    chooseCar: 'בחירת רכב…',
    confirmYear: (year: string) => `שנת הרישום של הרכב שלי היא ${year}`,
    yearMismatchHint: 'אם שנת הרישום שונה - השתמש/י בחיפוש במאגר רשות המסים.',
    participation: 'ההשתתפות שלך היום ברכב (₪ לחודש)',
    participationHint: 'אפשר להשאיר ריק אם לא ידוע - אשאל את הנציג.',
    maintenance: 'אחזקת רכב חודשית שמקבלים היום (₪)',
    searchText: 'דגם או יצרן (לדוגמה COROLLA CROSS)',
    searchYear: 'שנת רישום',
    search: 'חיפוש',
    searching: 'מחפש…',
    narrowTitle: (count: number) => `נמצאו ${count} רכבים תואמים - צריך לצמצם כדי לדעת איזה מהם הוא שלך:`,
    narrowModelDescription: 'תאור דגם',
    narrowListPrice: 'מחיר מחירון (₪)',
    narrowValueOfUse: 'שווי שימוש חודשי מהתלוש (₪)',
    narrow: 'צמצום',
    anyOption: 'כל האפשרויות',
    notFound: 'לא נמצא רכב תואם במאגר. אפשר לנסות ניסוח אחר, או לכתוב בצ׳אט ואשלח שאלה לנציג.',
    resolved: 'נמצא רכב אחד תואם:',
    equivalent: (count: number) =>
      `נמצאו ${count} רכבים תואמים; החישוב זהה לכולם (אותו שווי שימוש ואותו סוג הנעה).`,
    equivalentStored: (count: number) =>
      `${count} רכבים תואמים במאגר; החישוב זהה לכולם.`,
    save: 'שמירת המצב היום',
    saving: 'שומר…',
    cancel: 'ביטול',
    waiverSummary: 'ויתור על רכב - אחזקת רכב',
    noCarSummary: 'אין רכב חברה',
    listPrice: 'מחירון',
    valueOfUse: 'שווי שימוש',
  },

  alternatives: {
    title: 'חלופות להשוואה',
    hint: 'רכבים מהקבוצה שלך או מקבוצה נמוכה ממנה.',
    needGroup: 'כדי להציג חלופות צריך קודם את קבוצת הזכאות.',
    familyGroup: 'מסלול ברוכת ילדים',
    groupHeading: (group: string) => `קבוצה ${group}`,
    waiver: 'ויתור על הרכב (אחזקת רכב)',
    compare: 'חישוב השוואה',
    comparing: 'מחשב…',
    loadFailed: 'לא הצלחתי לטעון את הקטלוג.',
    carMeta: (drive: string, cost: string, participation: string) =>
      `${drive} · עלות ${cost} · השתתפות ${participation}`,
  },

  comparison: {
    title: 'השוואה',
    empty: 'כשכל הנתונים יהיו אצלי, ההשוואה תופיע כאן.',
    missingToday: 'כדי לחשב את המצב היום חסרים:',
    noAlternatives: 'עוד לא נבחרה חלופה. אפשר לבחור למטה או לכתוב בצ׳אט.',
    caption: 'השוואת הנטו בין המצב היום לחלופות',
    todayHeading: 'היום',
    rows: {
      eligibility: 'זכאות',
      cost: 'עלות לחברה מול תקציב',
      participation: 'השתתפות עובד',
      valueOfUse: 'שווי שימוש',
      bonus: 'החזר חשמל / אחזקה',
      familyShare: 'חלק העובד בפער המסלול',
      net: 'נטו משוער',
      diff: 'הפרש מול היום',
      explanation: 'הסבר',
    },
    currentState: 'המצב הנוכחי',
    costOfBudget: (cost: string, budget: string) => `${cost} מתוך ${budget}`,
    noCost: '—',
    electricGross: (gross: string) => `החזר חשמל ${gross} ברוטו (מגולם)`,
    maintenance: (amount: string) => `אחזקת רכב ${amount} (חייבת במס)`,
    none: '—',
    netWithheld: 'לא מוצג',
    diffUp: 'עלייה בנטו',
    diffDown: 'ירידה בנטו',
    diffSame: 'ללא שינוי',
    perMonth: 'בחודש',
    netLine: (today: string, label: string, alt: string, diff: string) =>
      `נטו היום ${today} → עם ${label} ${alt} · הפרש ${diff} בחודש`,
    unusedBudget: 'תקציב שלא נוצל אינו הופך לתוספת בשכר.',
    breakdown: 'פירוט החישוב',
    multipleMatches: 'כמה רכבים תואמים במאגר; החישוב זהה לכולם',
  },

  breakdown: {
    gross: 'ברוטו (בסיס + עמלות + בונוס)',
    valueOfUse: 'שווי שימוש',
    maintenance: 'אחזקת רכב',
    electricGross: 'החזר חשמל (ברוטו)',
    taxable: 'הכנסה חייבת',
    taxRaw: 'מס לפני זיכויים',
    credits: 'זיכויים',
    incomeTax: 'מס הכנסה',
    nationalInsurance: 'ביטוח לאומי',
    health: 'מס בריאות',
    pension: 'פנסיה עובד',
    studyFund: 'קרן השתלמות עובד',
    participation: 'השתתפות ברכב',
    familyShare: 'חלק בפער המסלול המשפחתי',
    net: 'נטו',
  },

  repContact: {
    title: 'מספר עובד לזיהוי מול הנציג',
    explanation:
      'כדי שהנציג יוכל לבדוק את השאלה, צריך את מספר העובד שלך. המספר יישמר בנפרד, יוצג רק לנציג התחבורה, ולא ייכנס לשיחה ולא יישלח לשירות ה-AI.',
    label: 'מספר עובד',
    consent: 'אני מסכים/ה שמספר העובד יוצג לנציג התחבורה לצורך הטיפול בשאלה',
    save: 'שמירה',
    saving: 'שומר…',
    saved: 'מספר העובד נשמר. אפשר לבקש בצ׳אט לשלוח את השאלה לנציג.',
    invalid: 'יש להזין מספר עובד',
  },
} as const

export const MISSING_FIELD_LABELS: Record<string, string> = {
  group: he.profile.fields.group,
  occupation: he.profile.fields.occupation,
  base_salary: 'שכר בסיס',
  commissions: 'עמלות',
  bonus: 'בונוס',
  pension_rate_percent: 'אחוז פנסיה',
  study_fund_rate_percent: 'אחוז קרן השתלמות',
  credit_points: he.profile.fields.creditPoints,
  children_up_to_max_age: he.profile.fields.childrenUpToMaxAge,
  current_situation: 'המצב היום (רכב / ויתור / אין רכב)',
  current_participation: 'ההשתתפות שלך ברכב היום',
}

export function missingFieldLabel(field: string): string {
  return MISSING_FIELD_LABELS[field] ?? field
}

export const STATUS_LABELS: Record<AlternativeStatus, string> = {
  ok: 'זכאי/ת',
  ineligible: 'לא זכאי/ת',
  missing: 'ממתין לאישור נתונים',
  pending_rep: 'ממתין לתשובת הנציג',
}

export const PARTICIPATION_SOURCE_LABELS: Record<
  NonNullable<ScenarioFacts['participationSource']>,
  string
> = {
  employee: 'לפי מה שמסרת',
  catalogue_default: 'ברירת מחדל מהקטלוג',
  rep_answer: 'לפי תשובת הנציג',
}
