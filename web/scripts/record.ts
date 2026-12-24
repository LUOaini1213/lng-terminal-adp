// node scripts/record.ts folder
// Records the 20-second tour shown in the README. The mouse pointer is drawn in for the recording.
//   ffmpeg -i folder/tour.webm -vf "fps=6,hqdn3d=8:8:20:20,scale=960:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=128[p];[b][p]paletteuse=dither=none:diff_mode=rectangle" docs/board.gif
import { renameSync } from 'node:fs'
import { chromium, type Page } from '@playwright/test'
import { preview } from 'vite'

const out = process.argv[2]!
const size = { width: 1280, height: 860 }
const server = await preview({ preview: { port: 4321, strictPort: true } })
const browser = await chromium.launch({ channel: 'chrome' })
const wait = (ms: number) => new Promise((r) => setTimeout(r, ms))
const ship = (page: Page, id: string) => page.getByRole('slider', { name: `Ship ${id},` })

const context = await browser.newContext({ viewport: size, recordVideo: { dir: out, size } })
const page = await context.newPage()
await page.goto('http://localhost:4321/')
await page.getByLabel('Month', { exact: true }).selectOption('6')
await page.evaluate(() => {
  const dot = document.createElement('div')
  dot.style.cssText = 'position:fixed;z-index:9;width:20px;height:20px;margin:-10px;border-radius:50%;background:#f4723099;border:2px solid #fff;pointer-events:none;left:600px;top:500px'
  document.body.append(dot)
  addEventListener('pointermove', (e) => Object.assign(dot.style, { left: `${e.clientX}px`, top: `${e.clientY}px` }), true)
})
const drag = async (id: string, days: number) => {
  const box = (await ship(page, id).boundingBox())!
  const step = (await page.locator('.lanes').boundingBox())!.width / 42
  const [x, y] = [box.x + 12, box.y + 12]
  await page.mouse.move(x, y, { steps: 15 })
  await wait(400)
  await page.mouse.down()
  for (let i = 1; i <= Math.abs(days) * 4; i++) {
    await page.mouse.move(x + (Math.sign(days) * i * step) / 4, y)
    await wait(90)
  }
  await wait(300)
  await page.mouse.up()
}
await wait(1200)
await drag('B15', 5)
await wait(3800)
await ship(page, 'B15').focus()
for (let i = 0; i < 3; i++) {
  await page.keyboard.press('ArrowLeft')
  await wait(500)
}
await wait(1000)
await page.getByRole('button', { name: 'Reset' }).click()
await page.getByLabel('Month', { exact: true }).selectOption('7')
await wait(900)
await drag('D08', 6)
await wait(3800)
const video = page.video()!
await context.close()
renameSync(await video.path(), `${out}/tour.webm`)

await browser.close()
await server.close()
