import { expect, test, type Page } from '@playwright/test'

const ship = (page: Page, id: string) => page.getByRole('slider', { name: `Ship ${id},` })
const july = (page: Page) => page.getByLabel('Month', { exact: true }).selectOption('6')

test('keyboard only: from opening the page to an answer, without a mouse', async ({ page }) => {
  await page.goto('/')
  const month = page.getByLabel('Month', { exact: true })
  await month.waitFor()
  const tabTo = async (what: ReturnType<typeof ship>) => {
    for (let i = 0; i < 40; i++) {
      await page.keyboard.press('Tab')
      if (await what.evaluate((e) => e === document.activeElement)) return
    }
    throw new Error('not reached with Tab')
  }
  await tabTo(month)
  await page.keyboard.type('Jul')
  await tabTo(ship(page, 'B15'))
  for (let i = 0; i < 5; i++) await page.keyboard.press('ArrowRight')
  await expect(ship(page, 'B15')).toBeFocused()
  await expect(ship(page, 'B15')).toHaveAttribute('aria-valuetext', 'Tue 3 Aug')
  await expect(page.getByTestId('answer')).toContainText('Needs consent')
  await expect(page.getByTestId('others')).toContainText('agrees to move')
  await tabTo(page.getByLabel('New day'))
})

test('drag: the ship follows the mouse in whole days, and Escape takes it back', async ({ page }) => {
  await page.goto('/')
  await july(page)
  const bar = ship(page, 'B15')
  const step = (await page.locator('.lanes').boundingBox())!.width / 42
  const grab = async (days: number) => {
    const box = (await bar.boundingBox())!
    await page.mouse.move(box.x + 8, box.y + 8)
    await page.mouse.down()
    await page.mouse.move(box.x + 8 + days * step + 2, box.y + 12, { steps: 6 })
  }
  await grab(3)
  await expect(bar).toHaveAttribute('aria-valuetext', 'Sun 1 Aug')
  await page.mouse.up()
  await expect(bar).toHaveAttribute('aria-valuetext', 'Sun 1 Aug')
  await page.getByRole('button', { name: 'Undo' }).click()
  await expect(bar).toHaveAttribute('aria-valuetext', 'Thu 29 Jul, planned day')
  await grab(-4)
  await page.keyboard.press('Escape')
  await page.mouse.up()
  await expect(bar).toHaveAttribute('aria-valuetext', 'Thu 29 Jul, planned day')
})

test.describe('phone, 375 pixels wide', () => {
  test.use({ viewport: { width: 375, height: 740 }, hasTouch: true, isMobile: true })
  test('one change of date by touch; nothing is wider than the screen', async ({ page }) => {
    await page.goto('/')
    await july(page)
    await page.getByRole('button', { name: /^B15/ }).tap()
    await page.getByLabel('New day').selectOption({ label: 'Tue 3 Aug: needs consent' })
    await expect(page.getByTestId('answer')).toContainText('Needs consent')
    await expect(page.getByRole('img', { name: /Gas in the tanks/ })).toBeVisible()
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(375)
  })
})

test('when the data does not arrive the page says so, and works once it does', async ({ page }) => {
  let fail = true
  await page.route('**/board.json', (r) => (fail ? r.abort() : r.continue()))
  await page.goto('/')
  await expect(page.getByRole('alert')).toContainText('could not be loaded')
  fail = false
  await page.getByRole('button', { name: 'Try again' }).click()
  await expect(ship(page, 'A08')).toBeVisible()
})
