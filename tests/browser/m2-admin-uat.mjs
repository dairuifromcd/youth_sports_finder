/* global document */
import assert from 'node:assert/strict'
import { spawn } from 'node:child_process'
import { randomUUID } from 'node:crypto'
import { once } from 'node:events'
import { mkdir, mkdtemp, rm, writeFile } from 'node:fs/promises'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'

const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || 'playwright')
const root = fileURLToPath(new URL('../..', import.meta.url))
const evidence = join(root, 'output/playwright/m2-admin')
const slot = 'uat' + randomUUID().replaceAll('-', '')
const slotDir = join(root, 'output', 'admin-test-' + slot)
await mkdir(evidence, { recursive: true })
const profile = await mkdtemp(join(evidence, 'profile-'))
const server = spawn(
  process.env.ADMIN_UAT_PYTHON || 'python3',
  ['-B', 'scripts/admin/server.py', 'test', '--port', '0', '--test-slot', slot],
  { cwd: root, stdio: ['ignore', 'pipe', 'pipe'] },
)
const exit = once(server, 'exit')
let serverErrors = ''
server.stderr.setEncoding('utf8')
server.stderr.on('data', chunk => { serverErrors = (serverErrors + chunk).slice(-2000) })

function timeLimit(promise, milliseconds, description) {
  let timeout
  return Promise.race([promise, new Promise((_, reject) => {
    timeout = setTimeout(() => reject(new Error(description)), milliseconds)
  })]).finally(() => clearTimeout(timeout))
}

const origin = timeLimit(new Promise((resolve, reject) => {
  let output = ''
  server.stdout.setEncoding('utf8')
  server.stdout.on('data', chunk => {
    output += chunk
    const match = /Local Admin \(test\) (http:\/\/127\.0\.0\.1:\d+)/.exec(output)
    if (match) resolve(match[1])
  })
  server.once('error', reject)
  server.once('exit', () => reject(new Error('Test-only service did not start. ' + serverErrors)))
}), 8000, 'Test-only service startup timed out')

let context
let page
let success = false
const checks = []
const blockedRequests = []
const redirects = []
const pageErrors = []
const screenshots = []
let closing
let url

try {
  url = await origin
  context = await chromium.launchPersistentContext(profile, {
    channel: 'chrome',
    headless: true,
    viewport: { width: 1440, height: 1000 },
    acceptDownloads: false,
    serviceWorkers: 'block',
    args: [
      '--disable-background-networking', '--disable-component-update', '--disable-sync',
      '--no-first-run', '--no-default-browser-check',
      '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE localhost, EXCLUDE 127.0.0.1',
    ],
  })
  await context.route('**/*', route => {
    if (new URL(route.request().url()).origin !== url) {
      blockedRequests.push(route.request().url())
      return route.abort('blockedbyclient')
    }
    return route.continue()
  })
  context.on('response', response => {
    if (response.status() >= 300 && response.status() < 400 && response.headers().location) {
      redirects.push({ source: response.url(), location: response.headers().location })
    }
  })
  page = context.pages()[0] ?? await context.newPage()
  page.setDefaultTimeout(9000)
  page.on('pageerror', error => pageErrors.push(error.message))
  await page.goto(url)
  await page.locator('#environment').filter({ hasText: /^Test Data$/ }).waitFor()
  const button = (name, parent = page) => parent.getByRole('button', { name, exact: true })
  const navigate = name => button(name, page.getByRole('navigation')).click()
  const status = text => page.locator('#notice').filter({ hasText: text }).waitFor()
  assert.equal(await page.getByRole('heading', { name: 'Automation', exact: true }).count(), 1)
  const screenshot = async name => {
    await page.screenshot({ path: join(evidence, name), fullPage: true })
    screenshots.push(name)
  }
  const domWidth = async width => {
    const documentWidth = await page.evaluate(() => document.documentElement.scrollWidth)
    assert.ok(documentWidth <= width, `Page overflows ${width}px viewport (${documentWidth}px)`)
  }

  await page.getByLabel('Association name or official URL').fill('Sunset Example Basketball')
  await button('Start investigation').click()
  const initialOutcome = page.getByText(/^\d+ saved$/)
  await initialOutcome.waitFor()
  await page.getByLabel('Filter outcomes').selectOption('accepted')
  await initialOutcome.click()
  assert.equal(await page.getByText('Club · Fixture Juniors', { exact: true }).count(), 1)
  assert.equal(await button('Approve selected candidates').count(), 0)
  assert.equal(await page.getByText('Candidate records', { exact: true }).isVisible(), false)
  await screenshot('desktop-outcomes.png')
  await navigate('Map Preview')
  await page.getByRole('img', { name: /plot of 1 training markers/ }).waitFor()
  checks.push('Fixture Association investigated, verified changes saved automatically, initial marker rendered')

  await navigate('Clubs')
  await button('Edit', page.getByRole('row').filter({ hasText: 'Fixture Juniors' })).click()
  let dialog = page.getByRole('dialog')
  await dialog.getByLabel('Name', { exact: true }).fill('Owner Verified Juniors')
  await dialog.getByLabel('Verification basis').fill('Verified Club name for synthetic browser acceptance.')
  await button('Save Owner Verified', dialog).click()
  await status('Saved Owner Verified change.')
  assert.equal(await page.getByText('Owner Verified Juniors', { exact: true }).count(), 1)

  await navigate('Training Relationships')
  await button('Delete', page.getByRole('row').filter({ hasText: 'Fixture Community Hall' })).click()
  dialog = page.getByRole('dialog')
  await dialog.getByLabel('Verification basis').fill('Confirm fixture relationship deletion and restore during test.')
  await button('Confirm deletion', dialog).click()
  await status('Deleted. You can undo this change in Manual Overrides.')
  await navigate('Map Preview')
  await page.getByText('No approved training locations have coordinates.', { exact: true }).waitFor()
  checks.push('Owner Club name saved, training relation deleted, and marker removed')

  await navigate('Automation')
  await page.getByLabel('Operation', { exact: true }).selectOption('update')
  await page.getByLabel('Association', { exact: true }).selectOption({ label: 'Sunset Example Basketball' })
  await page.getByLabel('Test fixture').selectOption('alternate')
  await button('Start investigation').click()
  await page.getByText(/^\d+ manual conflicts$/).waitFor()
  assert.equal(await button('Approve selected candidates').count(), 0)
  await navigate('Clubs')
  await page.getByText('Owner Verified Juniors', { exact: true }).waitFor()
  assert.equal(await page.getByText('Fixture Juniors Revised', { exact: true }).count(), 0)
  await navigate('Map Preview')
  await page.getByText('No approved training locations have coordinates.', { exact: true }).waitFor()
  await navigate('Manual Overrides')
  await page.getByRole('heading', { name: /Automation conflicts/ }).waitFor()
  await screenshot('desktop-conflicts.png')
  await domWidth(1440)
  checks.push('Alternate fixture exposed conflicts; Owner name and relationship tombstone survived automatic integration')

  const deletion = page.locator('article').filter({ has: page.getByRole('heading', { name: /Training relationship.*Fixture Community Hall/ }) })
  await button('Undo', deletion).focus()
  await page.keyboard.press('Enter')
  dialog = page.getByRole('dialog')
  await button('Confirm undo', dialog).waitFor()
  await page.keyboard.press('Escape')
  await dialog.waitFor({ state: 'hidden' })
  await button('Undo', deletion).click()
  await button('Confirm undo', dialog).click()
  await status('Manual change undone.')
  await deletion.getByText('undone', { exact: true }).waitFor()
  await navigate('Map Preview')
  await page.getByRole('img', { name: /plot of 1 training markers/ }).waitFor()
  const marker = button('Fixture Community Hall')
  await marker.click()
  assert.equal(await marker.getAttribute('aria-pressed'), 'true')
  await page.locator('p[aria-live=polite]').filter({ hasText: /Fixture Community Hall · 153\.02100/ }).waitFor()
  const map = await page.request.get(url + '/api/map', { maxRedirects: 0 })
  assert.equal(map.status(), 200)
  assert.equal((await map.json()).features.length, 1)
  await domWidth(1440)
  await screenshot('desktop-map.png')
  checks.push('Desktop view retained undo history, accepted keyboard actions, restored marker with revised fixture coordinates')

  assert.deepEqual(blockedRequests, [])
  assert.deepEqual(redirects, [])
  assert.deepEqual(pageErrors, [])
  checks.push('Observed no external page requests, redirects, or browser exceptions')
  success = true
} catch (error) {
  if (page) await page.screenshot({ path: join(evidence, 'failure.png'), fullPage: true }).catch(() => {})
  throw error
} finally {
  try {
    if (context) await timeLimit(context.close(), 8000, 'Browser context close timed out')
    closing = { browser: context ? 'closed' : 'not started' }
  } finally {
    if (server.exitCode === null && server.signalCode === null) server.kill('SIGINT')
    if (server.pid) await timeLimit(exit, 8000, 'Test-only service exit timed out')
    await rm(profile, { recursive: true, force: true })
    if (success) await rm(slotDir, { recursive: true, force: true })
    const result = { success, url, checks, screenshots, blockedRequests, redirects, pageErrors,
      closing: { ...closing, service: 'exited', exitCode: server.exitCode, signal: server.signalCode, profile: 'removed',
        slot: success ? 'removed' : slot } }
    await writeFile(join(evidence, 'result.json'), JSON.stringify(result, null, 2) + '\n')
    console.log(JSON.stringify(result, null, 2))
  }
}
