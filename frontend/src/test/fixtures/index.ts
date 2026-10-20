// Real API output, generated and drift-checked by
// backend/tests/api/test_ui_fixtures.py - never edit the JSON by hand.
import type { CatalogueCar, ConversationResponse } from '../../api/types'
import raw from './conversations.generated.json'

export type FixtureKey =
  | 'E-001'
  | 'E-002'
  | 'E-003'
  | 'E-004'
  | 'E-005'
  | 'E-006'
  | 'X15'
  | 'ineligible'
  | 'waiverRefused'
  | 'multi'
  | 'pending'
  | 'empty'
  | 'repAnswered'

const all = raw as unknown as Record<FixtureKey, ConversationResponse>

export function fixture(key: FixtureKey): ConversationResponse {
  return structuredClone(all[key])
}

export function catalogueCar(overrides: Partial<CatalogueCar> & Pick<CatalogueCar, 'id'>): CatalogueCar {
  return {
    group: 'ג',
    manufacturerName: 'מזדה יפן',
    modelName: 'MAZDA 3',
    modelDescription: 'BP',
    regYear: '2025',
    drive: 'בנזין',
    listPrice: 179900,
    valueOfUse: 4570,
    companyCost: 4200,
    employeeParticipationDefault: 350,
    isFamilyCar: false,
    ...overrides,
  }
}
