import type { ReactNode } from 'react'
import type {
  AlternativeResponse,
  Breakdown,
  ConversationResponse,
  ScenarioFacts,
  TodayResponse,
} from '../api/types'
import { diffDirection, formatShekel, formatSignedShekel } from '../format'
import {
  he,
  missingFieldLabel,
  PARTICIPATION_SOURCE_LABELS,
  STATUS_LABELS,
} from '../strings.he'
import { PendingBadge } from './PendingBadge'

interface ComparisonTableProps {
  conversation: ConversationResponse
}

const BREAKDOWN_ORDER: (keyof Breakdown)[] = [
  'gross',
  'valueOfUse',
  'maintenance',
  'electricGross',
  'taxable',
  'taxRaw',
  'credits',
  'incomeTax',
  'nationalInsurance',
  'health',
  'pension',
  'studyFund',
  'participation',
  'familyShare',
  'net',
]

function Amount({ value }: { value: number }) {
  return <bdi className="amount">{formatShekel(value)}</bdi>
}

function costCell(facts: ScenarioFacts | null, budget: number | null): ReactNode {
  if (!facts || facts.monthlyCost == null) return he.comparison.noCost
  if (budget == null) return <Amount value={facts.monthlyCost} />
  return he.comparison.costOfBudget(formatShekel(facts.monthlyCost), formatShekel(budget))
}

function participationCell(facts: ScenarioFacts | null): ReactNode {
  if (!facts || facts.kind !== 'car') return he.comparison.none
  return (
    <>
      <Amount value={facts.participation} />
      {facts.participationSource && (
        <span className="cell-note">{PARTICIPATION_SOURCE_LABELS[facts.participationSource]}</span>
      )}
    </>
  )
}

function valueOfUseCell(facts: ScenarioFacts | null): ReactNode {
  if (!facts || facts.kind !== 'car') return he.comparison.none
  return <Amount value={facts.valueOfUse} />
}

function bonusCell(
  facts: ScenarioFacts | null,
  breakdown: Breakdown | null,
  ineligible = false,
): ReactNode {
  if (!facts) return he.comparison.none
  if (facts.kind === 'waiver') {
    // A refused waiver has no maintenance amount at all (not ₪0).
    if (ineligible) return he.comparison.none
    return he.comparison.maintenance(formatShekel(facts.maintenance))
  }
  if (facts.isElectric && breakdown && breakdown.electricGross.display > 0) {
    return he.comparison.electricGross(formatShekel(breakdown.electricGross.display))
  }
  return he.comparison.none
}

function familyShareCell(breakdown: Breakdown | null): ReactNode {
  if (!breakdown || breakdown.familyShare.display === 0) return he.comparison.none
  return <Amount value={breakdown.familyShare.display} />
}

function BreakdownDetails({ breakdown }: { breakdown: Breakdown | null }) {
  if (!breakdown) return null
  return (
    <details className="breakdown">
      <summary>{he.comparison.breakdown}</summary>
      <dl>
        {BREAKDOWN_ORDER.map((key) => (
          <div key={key} className="breakdown-row">
            <dt>{he.breakdown[key]}</dt>
            <dd>
              <Amount value={breakdown[key].display} />
            </dd>
          </div>
        ))}
      </dl>
    </details>
  )
}

function StatusCell({ alt }: { alt: AlternativeResponse }) {
  return (
    <>
      {alt.status === 'pending_rep' ? (
        <PendingBadge />
      ) : (
        <span className={`badge badge-${alt.status}`}>{STATUS_LABELS[alt.status]}</span>
      )}
      {alt.reason && <span className="cell-note">{alt.reason}</span>}
    </>
  )
}

function DiffCell({ diff }: { diff: number }) {
  const direction = diffDirection(diff)
  const label =
    direction === 'up'
      ? he.comparison.diffUp
      : direction === 'down'
        ? he.comparison.diffDown
        : he.comparison.diffSame
  return (
    <span className={`diff diff-${direction}`}>
      <bdi className="amount">{formatSignedShekel(diff)}</bdi>
      <span className="cell-note">
        {label} · {he.comparison.perMonth}
      </span>
    </span>
  )
}

function Explanation({ today, alt }: { today: TodayResponse; alt: AlternativeResponse }) {
  const why = [alt.reason, alt.explanation].filter(Boolean).join(' · ')
  if (alt.netDisplay == null || alt.diffDisplay == null) {
    return why ? <p className="explanation-line">{why}</p> : null
  }
  return (
    <div className="explanation">
      <p className="explanation-line">
        {he.comparison.netLine(
          formatShekel(today.netDisplay),
          alt.label ?? alt.choice,
          formatShekel(alt.netDisplay),
          formatSignedShekel(alt.diffDisplay),
        )}
      </p>
      {why && <p className="explanation-line">{why}</p>}
    </div>
  )
}

function TodayLabel({ conversation, today }: { conversation: ConversationResponse; today: TodayResponse }) {
  const current = conversation.current
  const equivalentCount =
    current?.kind === 'resolved_vehicle' ? (current.equivalentKeys?.length ?? 0) : 0
  return (
    <>
      <span className="scenario-kicker">{he.comparison.todayHeading}</span>
      <span className="scenario-label">{today.facts.label}</span>
      {equivalentCount > 0 && <span className="cell-note">{he.comparison.multipleMatches}</span>}
    </>
  )
}

export function ComparisonTable({ conversation }: ComparisonTableProps) {
  const { today, alternativeResults: alternatives, groupBudget } = conversation

  if (!today) {
    const missing = conversation.missingFields
    return (
      <section className="panel comparison" aria-labelledby="comparison-title">
        <h2 id="comparison-title">{he.comparison.title}</h2>
        {missing.length > 0 ? (
          <>
            <p>{he.comparison.missingToday}</p>
            <ul className="missing-list">
              {missing.map((field) => (
                <li key={field}>{missingFieldLabel(field)}</li>
              ))}
            </ul>
          </>
        ) : conversation.profileConsistency.status === 'mismatch' ||
          conversation.profileConsistency.status === 'not_in_table' ? (
          <p>{he.comparison.todayWaitsForGroup}</p>
        ) : (
          <p>{he.comparison.empty}</p>
        )}
      </section>
    )
  }

  const todayPending = conversation.openQuestions.some(
    (q) => q.scenario === 'today' && q.kind !== 'free_text',
  )

  return (
    <section className="panel comparison" aria-labelledby="comparison-title">
      <h2 id="comparison-title">{he.comparison.title}</h2>
      <div className="table-scroll" tabIndex={0} role="region" aria-labelledby="comparison-title">
        <table className="comparison-table">
          <caption className="visually-hidden">{he.comparison.caption}</caption>
          <thead>
            <tr>
              <td />
              <th scope="col" className="col-today">
                <TodayLabel conversation={conversation} today={today} />
              </th>
              {alternatives.map((alt) => (
                <th scope="col" key={alt.choice}>
                  <span className="scenario-label">{alt.label ?? alt.choice}</span>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            <tr>
              <th scope="row">{he.comparison.rows.eligibility}</th>
              <td className="col-today">
                {todayPending ? <PendingBadge /> : he.comparison.currentState}
              </td>
              {alternatives.map((alt) => (
                <td key={alt.choice}>
                  <StatusCell alt={alt} />
                </td>
              ))}
            </tr>
            <tr>
              <th scope="row">{he.comparison.rows.cost}</th>
              <td className="col-today">{costCell(today.facts, groupBudget)}</td>
              {alternatives.map((alt) => (
                <td key={alt.choice}>{costCell(alt.facts, groupBudget)}</td>
              ))}
            </tr>
            <tr>
              <th scope="row">{he.comparison.rows.participation}</th>
              <td className="col-today">{participationCell(today.facts)}</td>
              {alternatives.map((alt) => (
                <td key={alt.choice}>{participationCell(alt.facts)}</td>
              ))}
            </tr>
            <tr>
              <th scope="row">{he.comparison.rows.valueOfUse}</th>
              <td className="col-today">{valueOfUseCell(today.facts)}</td>
              {alternatives.map((alt) => (
                <td key={alt.choice}>{valueOfUseCell(alt.facts)}</td>
              ))}
            </tr>
            <tr>
              <th scope="row">{he.comparison.rows.bonus}</th>
              <td className="col-today">{bonusCell(today.facts, today.breakdown)}</td>
              {alternatives.map((alt) => (
                <td key={alt.choice}>
                  {bonusCell(alt.facts, alt.breakdown, alt.status === 'ineligible')}
                </td>
              ))}
            </tr>
            <tr>
              <th scope="row">{he.comparison.rows.familyShare}</th>
              <td className="col-today">{familyShareCell(today.breakdown)}</td>
              {alternatives.map((alt) => (
                <td key={alt.choice}>{familyShareCell(alt.breakdown)}</td>
              ))}
            </tr>
            <tr className="row-net">
              <th scope="row">{he.comparison.rows.net}</th>
              <td className="col-today">
                <Amount value={today.netDisplay} />
              </td>
              {alternatives.map((alt) => (
                <td key={alt.choice}>
                  {alt.netDisplay != null ? (
                    <Amount value={alt.netDisplay} />
                  ) : (
                    <span className="muted">{he.comparison.netWithheld}</span>
                  )}
                </td>
              ))}
            </tr>
            <tr className="row-diff">
              <th scope="row">{he.comparison.rows.diff}</th>
              <td className="col-today">{he.comparison.none}</td>
              {alternatives.map((alt) => (
                <td key={alt.choice}>
                  {alt.diffDisplay != null ? <DiffCell diff={alt.diffDisplay} /> : he.comparison.none}
                </td>
              ))}
            </tr>
            <tr className="row-explanation">
              <th scope="row">{he.comparison.rows.explanation}</th>
              <td className="col-today">
                <BreakdownDetails breakdown={today.breakdown} />
              </td>
              {alternatives.map((alt) => (
                <td key={alt.choice}>
                  <Explanation today={today} alt={alt} />
                  <BreakdownDetails breakdown={alt.breakdown} />
                </td>
              ))}
            </tr>
          </tbody>
        </table>
      </div>
      {alternatives.length === 0 && <p className="muted">{he.comparison.noAlternatives}</p>}
      <p className="footnote">{he.comparison.unusedBudget}</p>
    </section>
  )
}
