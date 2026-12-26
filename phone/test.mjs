import { execFileSync, spawn } from 'child_process'
import { createHash } from 'crypto'
import { mkdtempSync, writeFileSync, existsSync } from 'fs'
import { createInterface } from 'readline'
const here = f => new URL(f, import.meta.url).pathname
export default async function (page, t) {
  if (!process.env.MCSHARE_DESK) process.env.MCSHARE_DESK = execFileSync(here('desk/make.sh'), { encoding: 'utf8' }).trim()
  const dir = mkdtempSync('/tmp/pc-')
  if (t.device) t.adb('emu', 'redir', 'add', 'udp:47870:47870')
  const pc = spawn('python3', [here('test-pc.py'), dir, t.device ? '10.0.2.2' : '127.0.0.1'], { stdio: ['ignore', 'pipe', 'inherit'] })
  const lines = [], waiting = []
  createInterface(pc.stdout).on('line', l => waiting.length ? waiting.shift()(l) : lines.push(l))
  const line = () => lines.length ? lines.shift() : new Promise(r => waiting.push(r))
  try {
    const magnet = await line()
    await t.see('No downloads yet')
    await t.shot('start')
    // a link someone sent
    await t.tap('Add')
    await page.getByPlaceholder('magnet:?…').fill('hello')
    await t.tap('Next')
    await t.see('That isn\'t an MC Share link. It starts with magnet:?')
    await t.tap('OK')
    await t.tap('Add')
    await t.shot('add')
    await page.getByPlaceholder('magnet:?…').fill(magnet)
    await t.tap('Next')
    await t.see(/18 MB · 2 files/, 60000)
    await t.shot('found')
    await t.tap('Download')
    await t.see(/^18 MB · done$/, 120000)
    await t.shot('downloaded')
    await t.tap('Holiday pictures')
    await t.see('Mountains.png')
    await t.shot('files')
    await t.back()
    // what the PC shares at home
    await t.tap('At home')
    await t.see(/on Sam on gaming-pc/, 30000)
    await t.shot('home')
    // the PC gets a file from this phone
    const file = '/tmp/My recording.mp3', data = Buffer.alloc(3_000_000, 'phone')
    writeFileSync(file, data)
    if (t.device) {
      const port = JSON.parse(t.adb('shell', 'cat', '/data/data/org.mcos.mcshare/files/share.json')).settings.port
      t.adb('forward', `tcp:${port}`, `tcp:${port}`)
    }
    await t.tap('Shared')
    await t.pick([file], () => t.tap('Share files'))
    await t.see('Show it at home too')
    await t.shot('share')
    await t.tap('Share')
    await t.see(/^magnet:\?xt=urn:btih/, 60000)
    await t.shot('link')
    await t.tap('Copy link')
    const got = await Promise.race([line(), t.sleep(90000).then(() => 'nothing came')])
    t.ok(got.startsWith('GOT ') && got.endsWith(createHash('sha256').update(data).digest('hex')), 'The PC got: ' + got)
    await t.see(/shown at home/)
    await t.shot('shared')
    await t.press('More')
    await t.sleep(300)
    await t.shot('more')
    await t.tap('Remove')
    await t.shot('remove')
    await page.locator('.sheet').getByRole('button', { name: 'Remove' }).last().click()
    await t.see('Nothing shared yet')
    await t.press('Settings')
    await t.shot('settings')
    if (t.device) t.ok(/Beach/.test(t.adb('shell', 'ls', '/sdcard/Download/MC\\ Share/Holiday\\ pictures')), 'The pictures are in Download')
  } finally { pc.kill() }
}
