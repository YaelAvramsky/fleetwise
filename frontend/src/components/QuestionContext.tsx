import { formatNumber } from '../format'
import { rep } from '../strings.he'

interface QuestionContextProps {
  context: Record<string, unknown>
  repContact: Record<string, unknown> | null
}

// The rep reads car names, never internal CAR-xx ids: an alternative is named by
// the context's carLabel, and without one only as "an alternative".
function scenarioText(value: string, carLabel: unknown): string {
  if (value === 'today') return rep.scenarioToday
  if (!value.startsWith('alt:')) return value
  return typeof carLabel === 'string' && carLabel ? rep.scenarioAlt(carLabel) : rep.scenarioAltUnnamed
}

function display(field: string, context: Record<string, unknown>): string {
  const value = context[field]
  if (value === null || value === undefined || value === '') return rep.notProvided
  if (field === 'scenario' && typeof value === 'string') return scenarioText(value, context.carLabel)
  if (typeof value === 'number') return formatNumber(value)
  return String(value)
}

// UIR-05: renders only the allow-listed context the backend created the
// question with (plus the employee number for the kinds that need it). It never
// fetches or joins anything else - the candidate list goes to the vehicle picker.
export function QuestionContext({ context, repContact }: QuestionContextProps) {
  const fields = Object.keys(rep.contextFields).filter((field) => field in context)
  const employeeNumber = repContact?.employeeNumber

  return (
    <section className="question-context" aria-labelledby="context-title">
      <h3 id="context-title">{rep.contextTitle}</h3>
      <p className="field-hint">{rep.contextHint}</p>
      <dl className="profile-values">
        {fields.map((field) => (
          <div key={field} className="profile-row">
            <dt>{rep.contextFields[field]}</dt>
            <dd>
              <bdi>{display(field, context)}</bdi>
            </dd>
          </div>
        ))}
        {typeof employeeNumber === 'string' && (
          <div className="profile-row">
            <dt>{rep.employeeNumber}</dt>
            <dd>
              <bdi>{employeeNumber}</bdi>
            </dd>
          </div>
        )}
      </dl>
    </section>
  )
}
