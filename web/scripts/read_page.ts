// node scripts/read_page.ts changes.json out.json
// Opens the built page in a browser, tries every change by hand (ship, then day) and writes down the text it shows.
import { readFileSync, writeFileSync } from 'node:fs'
import { chromium } from '@playwright/test'
import { preview } from 'vite'
import type { Change } from '../src/board.ts'

const [changes, out] = process.argv.slice(2) as [string, string]
const server = await preview({ preview: { port: 4319, strictPort: true } })
const browser = await chromium.launch(process.env.CI ? {} : { channel: 'chrome' })
try {
  const page = await browser.newPage({ viewport: { width: 375, height: 740 } })
  await page.goto('http://localhost:4319/')
  const seen = []
  for (const c of JSON.parse(readFileSync(changes, 'utf8')) as (Change & { month: number })[]) {
    await page.getByLabel('Month', { exact: true }).selectOption(String(c.month))
    const row = page.getByRole('button', { name: new RegExp(`^${c.ship} `) })
    if ((await row.getAttribute('aria-expanded')) !== 'true') await row.click()
    await page.getByLabel('New day').selectOption(String(c.day))
    const texts = (id: string, inner: string) => page.getByTestId(id).locator(inner).allTextContents()
    seen.push({
      answer: (await page.getByTestId('answer').textContent())!.slice(2),
      reasons: await texts('reasons', 'li > p'),
      others: await texts('others', 'li'),
    })
  }
  writeFileSync(out, JSON.stringify(seen))
} finally {
  await browser.close()
  await server.close()
}
