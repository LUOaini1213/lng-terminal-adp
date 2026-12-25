import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { App } from '../src/App'
import { smallBoard } from './fixture'

let narrow = false
const reply = vi.fn()

beforeEach(() => {
  narrow = false
  reply.mockReset().mockImplementation(async () => Response.json(smallBoard()))
  vi.stubGlobal('fetch', reply)
  vi.stubGlobal('matchMedia', () => ({ matches: narrow, addEventListener() {}, removeEventListener() {} }))
})
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

const open = async () => {
  render(<App />)
  await screen.findByLabelText('Month')
}
const ship = (id: string) => screen.getByRole('slider', { name: new RegExp(`Ship ${id}`) })
const press = (id: string, key: string, times = 1) => {
  for (let i = 0; i < times; i++) fireEvent.keyDown(ship(id), { key })
}
const button = (name: string) => screen.getByRole('button', { name })

test('says that everything is fictional, and what to do first', async () => {
  await open()
  expect(screen.getByText(/customers and all ships are fictional/)).toBeTruthy()
  expect(screen.getByText('No ship chosen')).toBeTruthy()
})

test('when loading fails it says so and can try again', async () => {
  reply.mockImplementationOnce(async () => new Response('', { status: 500 }))
  render(<App />)
  expect((await screen.findByRole('alert')).textContent).toContain('500')
  fireEvent.click(button('Try again'))
  await screen.findByLabelText('Month')
})

test('arrow keys move a ship a day; the answer, the rule and the other ship are shown', async () => {
  await open()
  press('C01', 'ArrowLeft', 8)
  expect(ship('C01').getAttribute('aria-valuenow')).toBe('22')
  expect(screen.getByTestId('answer').textContent).toContain('Needs consent')
  expect(screen.getByTestId('others').textContent).toBe('Beech agrees to move B01 from 22 Jan to 19 Jan')
  expect(screen.getByTestId('reasons').textContent).toContain('three berths at once')
  expect(screen.getByText('Rule: Two berths')).toBeTruthy()
  expect(ship('A02').className).toContain('clash')
  expect(ship('C01').className).toContain('r2')
})

test('a "no" names the rule, and does not claim a proof it does not have', async () => {
  await open()
  press('C01', 'ArrowLeft')
  expect(screen.getByTestId('answer').textContent).toContain('Not possible')
  expect(screen.getByText('Rule: Lowest tank level')).toBeTruthy()
  expect(screen.getByText(/There is no way, even if/).textContent).toContain('The other ships of Cherry stay on their planned days.')
  press('C01', 'ArrowLeft')
  expect(screen.getByText(/No way was found, even if/)).toBeTruthy()
})

test('while an unchosen ship is dragged its answer is already shown; Escape goes back to nothing chosen', async () => {
  await open()
  const c01 = ship('C01')
  Object.assign(c01, { setPointerCapture() {} })
  c01.closest('.lanes')!.getBoundingClientRect = () => ({ width: 420 }) as DOMRect // ten pixels a day
  fireEvent.pointerDown(c01, { button: 0, clientX: 300, pointerId: 1 })
  fireEvent.pointerMove(c01, { clientX: 220, pointerId: 1 })
  expect(screen.getByTestId('answer').textContent).toContain('Needs consent')
  expect(screen.getByText('Days for C01')).toBeTruthy()
  fireEvent.keyDown(c01, { key: 'Escape' })
  expect(screen.getByText('No ship chosen')).toBeTruthy()
})

test('Home and End stop at the first and last day', async () => {
  await open()
  fireEvent.change(screen.getByLabelText('Month'), { target: { value: '1' } })
  press('A03', 'End')
  expect(ship('A03').getAttribute('aria-valuenow')).toBe('57')
  press('A03', 'ArrowRight')
  expect(ship('A03').getAttribute('aria-valuenow')).toBe('57')
})

test('a second ship puts the first one back and says so; undo and reset', async () => {
  await open()
  expect((button('Undo') as HTMLButtonElement).disabled && (button('Reset') as HTMLButtonElement).disabled).toBe(true)
  press('C01', 'ArrowRight', 2)
  press('B01', 'ArrowLeft')
  expect(ship('C01').getAttribute('aria-valuenow')).toBe('30')
  expect(screen.getByText(/C01 is back on its planned day/)).toBeTruthy()
  fireEvent.click(button('Undo'))
  expect([ship('B01'), ship('C01')].map((s) => s.getAttribute('aria-valuenow'))).toEqual(['21', '32'])
  fireEvent.click(button('Reset'))
  expect(ship('C01').getAttribute('aria-valuenow')).toBe('30')
})

test('a locked ship does not move and the page says why', async () => {
  await open()
  press('C01', 'ArrowRight', 2)
  fireEvent.change(screen.getByLabelText('Month'), { target: { value: '0' } })
  press('A01', 'ArrowRight')
  expect(ship('A01').getAttribute('aria-valuenow')).toBe('4')
  expect(ship('C01').getAttribute('aria-valuenow')).toBe('32') // and trying it does not undo the change of another ship
  expect(screen.getByText(/no longer move/)).toBeTruthy()
})

test('phone: list, then date box', async () => {
  narrow = true
  await open()
  expect(screen.queryByRole('slider')).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: /^C01/ }))
  fireEvent.change(screen.getByLabelText('New day'), { target: { value: '22' } })
  expect(screen.getByTestId('answer').textContent).toContain('Needs consent')
  expect(within(screen.getByRole('list', { name: /Ships planned/ })).getByText(/Moved/)).toBeTruthy()
  fireEvent.change(screen.getByLabelText('Month'), { target: { value: '5' } })
  expect(screen.getByText('No ship is planned in Jun.')).toBeTruthy()
})
