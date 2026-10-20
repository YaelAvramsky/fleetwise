import type {
  AlternativeChoiceInput,
  CatalogueCar,
  ConversationResponse,
  Group,
  Occupation,
  ProfilePatchRequest,
  RepAnswerRequest,
  RepQuestionDetail,
  RepQuestionStatus,
  RepQuestionSummary,
  VehicleSearchResponse,
} from './types'

const API_BASE = import.meta.env.VITE_API_BASE_URL ?? ''

export class ApiError extends Error {
  readonly status: number
  readonly code: string
  readonly details: Record<string, unknown>

  constructor(status: number, code: string, message: string, details: Record<string, unknown> = {}) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
    this.details = details
  }
}

interface ErrorEnvelope {
  error?: { code?: string; message?: string; details?: Record<string, unknown> }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  let response: Response
  try {
    response = await fetch(`${API_BASE}${path}`, {
      ...init,
      headers: { 'Content-Type': 'application/json', ...init.headers },
    })
  } catch {
    throw new ApiError(0, 'NETWORK_ERROR', 'אין חיבור לשרת. בדקו את החיבור ונסו שוב.')
  }

  if (response.status === 204) {
    return undefined as T
  }

  const body: unknown = await response.json().catch(() => null)
  if (!response.ok) {
    const envelope = (body ?? {}) as ErrorEnvelope
    throw new ApiError(
      response.status,
      envelope.error?.code ?? 'HTTP_ERROR',
      envelope.error?.message ?? 'אירעה שגיאה בשרת. נסו שוב.',
      envelope.error?.details ?? {},
    )
  }
  return body as T
}

function query(params: Record<string, string | number | boolean | undefined | null>): string {
  const search = new URLSearchParams()
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== null && value !== '') {
      search.set(key, String(value))
    }
  }
  const text = search.toString()
  return text ? `?${text}` : ''
}

export interface VehicleSearchParams {
  q: string
  regYear?: string
  modelDescription?: string
  listPrice?: number
  valueOfUse?: number
}

export const api = {
  createConversation(): Promise<ConversationResponse> {
    return request('/api/conversations', { method: 'POST' })
  },
  getConversation(id: string): Promise<ConversationResponse> {
    return request(`/api/conversations/${encodeURIComponent(id)}`)
  },
  postMessage(id: string, text: string): Promise<ConversationResponse> {
    return request(`/api/conversations/${encodeURIComponent(id)}/messages`, {
      method: 'POST',
      body: JSON.stringify({ text }),
    })
  },
  patchProfile(id: string, patch: ProfilePatchRequest): Promise<ConversationResponse> {
    return request(`/api/conversations/${encodeURIComponent(id)}/profile`, {
      method: 'PATCH',
      body: JSON.stringify(patch),
    })
  },
  compare(id: string, alternatives: AlternativeChoiceInput[]): Promise<ConversationResponse> {
    return request(`/api/conversations/${encodeURIComponent(id)}/compare`, {
      method: 'POST',
      body: JSON.stringify({ alternatives }),
    })
  },
  setRepContact(id: string, employeeNumber: string): Promise<void> {
    return request(`/api/conversations/${encodeURIComponent(id)}/rep-contact`, {
      method: 'PUT',
      body: JSON.stringify({ employeeNumber }),
    })
  },
  listCatalogue(params: { group?: string; familyEligible?: boolean } = {}): Promise<CatalogueCar[]> {
    return request(`/api/catalogue${query(params)}`)
  },
  listOccupations(): Promise<Occupation[]> {
    return request('/api/occupations')
  },
  searchVehicles(params: VehicleSearchParams): Promise<VehicleSearchResponse> {
    return request(`/api/vehicles/search${query({ ...params })}`)
  },
  listGroups(): Promise<Group[]> {
    return request('/api/groups')
  },
}

// SEC-03: every representative endpoint carries the shared rep token.
function repHeaders(token: string): HeadersInit {
  return { 'X-Rep-Token': token }
}

export const repApi = {
  listQuestions(token: string, status: RepQuestionStatus): Promise<RepQuestionSummary[]> {
    return request(`/api/rep/questions${query({ status })}`, { headers: repHeaders(token) })
  },
  getQuestion(token: string, id: string): Promise<RepQuestionDetail> {
    return request(`/api/rep/questions/${encodeURIComponent(id)}`, { headers: repHeaders(token) })
  },
  answerQuestion(token: string, id: string, body: RepAnswerRequest): Promise<RepQuestionDetail> {
    return request(`/api/rep/questions/${encodeURIComponent(id)}/answer`, {
      method: 'POST',
      headers: repHeaders(token),
      body: JSON.stringify(body),
    })
  },
}

export type RepApi = typeof repApi

export type Api = typeof api
