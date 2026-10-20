import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { api } from '../api/client'
import { AlternativePicker } from '../components/AlternativePicker'
import { buildAlternatives } from '../viewModel'
import { catalogueCar } from './fixtures'

const GROUP_B_LIST = [
  catalogueCar({ id: 'CAR-01', group: 'א', modelName: 'PICANTO' }),
  catalogueCar({ id: 'CAR-05', group: 'ב', modelName: 'NIRO' }),
  catalogueCar({ id: 'CAR-06', group: 'ב', modelName: 'MG4', drive: 'חשמלי' }),
]

afterEach(() => vi.restoreAllMocks())

describe('AlternativePicker (UIE-04, UIE-07)', () => {
  it('asks the backend for the cars the group may choose, and hides the current car', async () => {
    const list = vi.spyOn(api, 'listCatalogue').mockResolvedValue(GROUP_B_LIST)
    render(
      <AlternativePicker
        group="ב"
        familyTrackEligible={false}
        currentCarId="CAR-05"
        alternatives={[]}
        disabled={false}
        onCompare={vi.fn()}
      />,
    )
    expect(list).toHaveBeenCalledWith({ group: 'ב', familyEligible: false })
    expect(await screen.findByText('MG4')).toBeInTheDocument()
    expect(screen.getByText('PICANTO')).toBeInTheDocument()
    expect(screen.queryByText('NIRO')).not.toBeInTheDocument()
    expect(screen.getByLabelText('ויתור על הרכב (אחזקת רכב)')).toBeInTheDocument()
  })

  it('includes the family-track cars only when the backend says the employee is eligible', async () => {
    const list = vi.spyOn(api, 'listCatalogue').mockResolvedValue([])
    // Let the mocked catalogue fetch settle inside act, so its state update
    // happens within the test rather than after it.
    await act(async () => {
      render(
        <AlternativePicker
          group="ב"
          familyTrackEligible={true}
          currentCarId={null}
          alternatives={[]}
          disabled={false}
          onCompare={vi.fn()}
        />,
      )
    })
    expect(list).toHaveBeenCalledWith({ group: 'ב', familyEligible: true })
  })

  it('submits the chosen alternatives through the deterministic compare call', async () => {
    vi.spyOn(api, 'listCatalogue').mockResolvedValue(GROUP_B_LIST)
    const onCompare = vi.fn().mockResolvedValue(undefined)
    render(
      <AlternativePicker
        group="ב"
        familyTrackEligible={false}
        currentCarId={null}
        alternatives={[{ choice: 'CAR-06', participationOverride: '350' }]}
        disabled={false}
        onCompare={onCompare}
      />,
    )
    fireEvent.click(await screen.findByRole('checkbox', { name: /PICANTO/ }))
    fireEvent.click(screen.getByRole('button', { name: 'חישוב השוואה' }))
    await waitFor(() =>
      expect(onCompare).toHaveBeenCalledWith([
        { choice: 'CAR-06', participationOverride: '350' },
        { choice: 'CAR-01', participationOverride: null },
      ]),
    )
  })

  it('without a group, explains that the group is needed first', () => {
    const list = vi.spyOn(api, 'listCatalogue')
    render(
      <AlternativePicker
        group={null}
        familyTrackEligible={null}
        currentCarId={null}
        alternatives={[]}
        disabled={false}
        onCompare={vi.fn()}
      />,
    )
    expect(screen.getByText('כדי להציג חלופות צריך קודם את קבוצת הזכאות.')).toBeInTheDocument()
    expect(list).not.toHaveBeenCalled()
  })
})

describe('buildAlternatives', () => {
  it("keeps a rep-answered participation for choices that stay, and drops removed ones", () => {
    expect(
      buildAlternatives(
        ['CAR-10', 'waiver'],
        [
          { choice: 'CAR-10', participationOverride: '350' },
          { choice: 'CAR-11', participationOverride: '200' },
        ],
      ),
    ).toEqual([
      { choice: 'CAR-10', participationOverride: '350' },
      { choice: 'waiver', participationOverride: null },
    ])
  })
})
