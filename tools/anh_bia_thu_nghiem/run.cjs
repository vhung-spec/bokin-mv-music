// Mở trang thử trong Chromium không giao diện, lưu ảnh xuất ra.
const { chromium } = require('playwright')
const fs = require('fs')
const path = require('path')
;(async () => {
  const dir = __dirname
  const browser = await chromium.launch({ args: ['--allow-file-access-from-files'] })
  const page = await browser.newPage({ viewport: { width: 1300, height: 800 } })
  page.on('console', (m) => console.log('[console]', m.text()))
  page.on('pageerror', (e) => console.log('[pageerror]', e.message))
  const q = process.argv[2] ? '?script=' + encodeURIComponent(process.argv[2]) : ''
  await page.goto('file://' + path.join(dir, 'index.html') + q)
  await page.waitForFunction(() => window.__done === true, null, { timeout: 60000 })
  const err = await page.evaluate(() => window.__err)
  if (err) { console.log('ERR', err); process.exit(1) }
  const out = await page.evaluate(() => window.__out)
  for (const [k, v] of Object.entries(out)) {
    const buf = Buffer.from(v.split(',')[1], 'base64')
    fs.writeFileSync(path.join(dir, `out_${k}${process.argv[3] || ''}.jpg`), buf)
    console.log(k, (buf.length / 1024).toFixed(0) + ' KB')
  }
  await browser.close()
})()
