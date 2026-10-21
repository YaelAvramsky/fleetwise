// Pure view helpers shared by the employee screen's components. None of them
// computes money or eligibility - that comes from the backend engine.
import type {
  AlternativeChoice,
  AlternativeChoiceInput,
  ConversationResponse,
  MessageResponse,
  Occupation,
  VehicleKey,
  VehicleRow,
} from './api/types'

// Two screens, no router library: /rep is the representative screen, every
// other path is the employee screen.
export function isRepPath(pathname: string): boolean {
  return pathname.replace(/\/+$/, '') === '/rep'
}

export function vehicleKeyOf(row: VehicleRow): VehicleKey {
  return {
    regYear: row.regYear,
    vehicleTypeCode: row.vehicleTypeCode,
    manufacturerCode: row.manufacturerCode,
    modelCode: row.modelCode,
  }
}

export function vehicleKeyText(key: VehicleKey): string {
  return `${key.regYear} / ${key.vehicleTypeCode} / ${key.manufacturerCode} / ${key.modelCode}`
}

export const POLL_INTERVAL_MS = 3000

// UIE-06/PER-05: poll (read-only GET) while any rep question is open (a non-blocking
// free_text note included) or a turn/continuation is running.
export function shouldPoll(conversation: ConversationResponse | null): boolean {
  return (
    conversation !== null &&
    (conversation.status === 'waiting_for_rep' ||
      conversation.busy ||
      conversation.openQuestions.length > 0)
  )
}

// Q2: the question kinds that wait for the employee number. Once the number
// is stored, the backend sends the waiting one by itself.
const IDENTIFYING_KINDS = new Set(['profile_consistency', 'vehicle_identification'])

export function hasOpenIdentifyingQuestion(conversation: ConversationResponse): boolean {
  return conversation.openQuestions.some((question) => IDENTIFYING_KINDS.has(question.kind))
}

// A poll that was sent before a newer write landed must not roll the screen back.
export function isStale(next: ConversationResponse, prev: ConversationResponse | null): boolean {
  if (prev === null || prev.id !== next.id) return false
  const nextCount = next.messages?.length ?? 0
  const prevCount = prev.messages?.length ?? 0
  return next.stateVersion < prev.stateVersion || nextCount < prevCount
}

export interface VisibleMessage {
  id: string
  role: 'user' | 'assistant' | 'rep'
  text: string
  afterRepAnswer: boolean
}

const REP_ANSWER_EVENT = 'rep_answer'

// Tool calls/results and system events are audit rows (docs/API.md "Messages");
// only the employee's and the advisor's own words are shown, plus the rep's
// answer itself (an `event` row of type rep_answer, shown as the rep's words).
export function visibleMessages(messages: MessageResponse[]): VisibleMessage[] {
  const out: VisibleMessage[] = []
  for (const message of messages) {
    const content = message.content as Record<string, unknown>
    let role: VisibleMessage['role']
    if (message.role === 'event' && content.type === REP_ANSWER_EVENT) role = 'rep'
    else if (message.role === 'user' || message.role === 'assistant') role = message.role
    else continue
    if ('tool' in content) continue
    const text = content.text
    if (typeof text !== 'string' || text === '') continue
    out.push({
      id: message.id,
      role,
      text,
      afterRepAnswer: message.continuationFor != null,
    })
  }
  return out
}

// A participation the rep already answered (BR-11) belongs to that choice, so
// re-submitting the list must carry it over rather than reset it to the default.
export function buildAlternatives(
  selected: string[],
  existing: AlternativeChoice[],
): AlternativeChoiceInput[] {
  return selected.map((choice) => {
    const previous = existing.find((a) => a.choice === choice)
    return { choice, participationOverride: previous?.participationOverride ?? null }
  })
}

// Groups are taken from the occupation table (every group has occupations), so
// the list follows the loaded data rather than a hardcoded copy of the rules.
export function groupsFrom(occupations: Occupation[]): string[] {
  return [...new Set(occupations.map((o) => o.group))].sort((a, b) => a.localeCompare(b, 'he'))
}
