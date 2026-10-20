import type { components } from './types.generated'

type Schemas = components['schemas']

export type ConversationResponse = Schemas['ConversationResponse']
export type AlternativeResponse = Schemas['AlternativeResponse']
export type TodayResponse = Schemas['TodayResponse']
export type ScenarioFacts = Schemas['ScenarioFactsResponse']
export type Breakdown = Schemas['BreakdownResponse']
export type MessageResponse = Schemas['MessageResponse']
export type RepQuestionSummary = Schemas['RepQuestionSummary']
export type ProfileState = Schemas['ProfileState-Output']
export type ProfileInput = Schemas['ProfileState-Input']
export type CurrentSituation = NonNullable<ConversationResponse['current']>
export type CurrentSituationInput = NonNullable<Schemas['ProfilePatchRequest']['current']>
export type AlternativeChoice = Schemas['AlternativeChoice-Output']
export type AlternativeChoiceInput = Schemas['AlternativeChoice-Input']
// `clearCurrent` has a server-side default (false), so it is optional for callers.
export type ProfilePatchRequest = Omit<Schemas['ProfilePatchRequest'], 'clearCurrent'> & {
  clearCurrent?: boolean
}
export type CatalogueCar = Schemas['CatalogueCarResponse']
export type Occupation = Schemas['OccupationResponse']
export type VehicleRow = Schemas['VehicleRowResponse']
export type VehicleSearchResponse = Schemas['VehicleSearchResponse']
export type VehicleKey = Schemas['VehicleKey']
export type AlternativeStatus = AlternativeResponse['status']
export type Group = Schemas['GroupResponse']
export type RepQuestionDetail = Schemas['RepQuestionDetailResponse']
// The backend validates `answer` per kind (UIR-02); OpenAPI can only describe it as a
// free-form object, which openapi-typescript renders as Record<string, never>.
export type RepAnswerRequest = Omit<Schemas['RepAnswerRequest'], 'answer'> & {
  answer: Record<string, string | null>
}
export type RepQuestionKind = Schemas['RepAnswerRequest']['kind']
export type RepQuestionStatus = 'open' | 'answered'
