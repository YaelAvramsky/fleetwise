// Pure view helpers shared by the employee screen's components. None of them
// computes money or eligibility - that comes from the backend engine.
import type {
  AlternativeChoice,
  AlternativeChoiceInput,
  ConversationResponse,
  MessageResponse,
  Occupation,
} from './api/types'

export const POLL_INTERVAL_MS = 3000

// UIE-06/PER-05: poll (read-only GET) while the rep owes an answer or a turn/continuation is running.
export function shouldPoll(conversation: ConversationResponse | null): boolean {
  return conversation !== null && (conversation.status === 'waiting_for_rep' || conversation.busy)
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
  role: 'user' | 'assistant'
  text: string
  afterRepAnswer: boolean
}

// Tool calls/results and system events are audit rows (docs/API.md "Messages");
// only the employee's and the advisor's own words are shown.
export function visibleMessages(messages: MessageResponse[]): VisibleMessage[] {
  const out: VisibleMessage[] = []
  for (const message of messages) {
    if (message.role !== 'user' && message.role !== 'assistant') continue
    if ('tool' in message.content) continue
    const text = message.content.text
    if (typeof text !== 'string' || text === '') continue
    out.push({
      id: message.id,
      role: message.role,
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
