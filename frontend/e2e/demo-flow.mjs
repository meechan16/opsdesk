// End-to-end browser test of the 5-minute demo (spec §18/§21).
// Requires backend (seeded) on :8000 and frontend on :5173. Runs fully offline.
// Usage: node e2e/demo-flow.mjs   (env: BASE_URL, CHROME_PATH, HEADLESS=0)
import { chromium } from 'playwright'
import assert from 'node:assert/strict'

const BASE = process.env.BASE_URL ?? 'http://localhost:5173'
const browser = await chromium.launch({ executablePath: process.env.CHROME_PATH || undefined, headless: process.env.HEADLESS !== '0', args: ['--no-sandbox'] })
const page = await browser.newPage({ viewport: { width: 1500, height: 950 } })
const errors = []
page.on('pageerror', (e) => errors.push(e.message))
const step = (n) => console.log(`✓ ${n}`)
const local = (hours) => { const d = new Date(Date.now() + hours * 36e5); const p = (x) => String(x).padStart(2, '0'); return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}` }

async function login(email) {
  await page.goto(`${BASE}/login`)
  await page.fill('#email', email)
  await page.fill('#password', 'demo1234')
  await page.click('button[type=submit]')
  await page.waitForURL((u) => !u.pathname.startsWith('/login'))
  if (!page.url().endsWith('/dashboard')) await page.goto(`${BASE}/dashboard`)
}

try {
  // 1. Agent login
  await login('priya.sharma@opsdesk.demo')
  step('logged in as agent')

  // 2-3. Create ticket + AI classification
  await page.getByRole('button', { name: 'New ticket' }).click()
  await page.fill('#nt-title', 'Refund still not received for TBOH-78291 – third follow-up')
  await page.fill('#nt-desc', 'The remaining refund of USD 240 for the cancelled room has not been credited. Guest checks in tomorrow. Third follow-up.')
  await page.selectOption('#nt-agency', { label: 'Skyline Travels · India' })
  await page.fill('#nt-tboh', 'TBOH-78291')
  await page.selectOption('#nt-supplier', { label: 'Hotel Supplier Alpha' })
  await page.fill('#nt-checkin', local(18))
  await page.getByRole('button', { name: 'Suggest with AI' }).click()
  await page.getByTestId('ai-suggestion').waitFor()
  assert.match(await page.getByTestId('ai-suggestion').innerText(), /Refund delay/)
  step('AI classified intent as refund delay')
  await page.getByRole('button', { name: 'Create ticket' }).click()
  await page.waitForURL(/\/tickets\/[0-9a-f-]{36}$/)
  step('ticket created')

  // 4. Related tickets by TBOH
  const related = page.getByTestId('related-tickets')
  await related.getByText('OPS-10101').waitFor()
  await related.getByText('OPS-10102').waitFor()
  assert.equal(await related.getByText('Same TBOH').count(), 2)
  step('two related historical tickets found via TBOH-78291')

  // 5. Routing explanation
  const expl = page.getByTestId('assignment-explanation')
  await expl.waitFor()
  assert.match(await expl.innerText(), /Assigned to Priya Sharma[\s\S]*region/)
  step('routing explanation displayed')

  // 6. Travel-aware SLA
  await page.getByText('At risk').first().waitFor()
  await page.getByText('High urgency').first().waitFor()
  step('SLA flagged at risk due to check-in')

  // 7. Supplier conversation with explicit recipients
  await page.getByRole('button', { name: 'Contact supplier' }).click()
  await page.getByText('Meera Nair').click()
  await page.getByText('Tom Fischer').click()
  await page.getByRole('button', { name: 'Draft with AI' }).click()
  await page.waitForFunction(() => (document.querySelector('#cv-body')?.value ?? '').includes('TBOH-78291'))
  await page.getByText('I have reviewed this external message').click()
  await page.getByRole('button', { name: 'Approve & send' }).click()
  const recips = page.getByTestId('ticket-conv-recipients').filter({ hasText: 'refunds@alpha-hotels.demo' })
  await recips.waitFor()
  const before = (await recips.innerText()).split('\n').sort()
  assert.equal(before.length, 2)
  step('supplier conversation created with 2 recipients (simulated delivery)')

  // 8. Transfer ticket
  await page.getByRole('button', { name: 'Reassign' }).click()
  await page.locator('label', { hasText: 'Arjun Mehta' }).click()
  await page.fill('#as-reason', 'Shift handover')
  await page.getByRole('button', { name: 'Transfer to selected agent' }).click()
  await page.getByTestId('assignment-explanation').filter({ hasText: 'Arjun Mehta' }).waitFor()
  step('ticket transferred to Arjun Mehta')

  // 9. Recipients unchanged
  await page.waitForTimeout(500)
  const after = (await page.getByTestId('ticket-conv-recipients').filter({ hasText: 'refunds@alpha-hotels.demo' }).innerText()).split('\n').sort()
  assert.deepEqual(after, before)
  step('recipient list unchanged after transfer')

  // 10. Escalate
  await page.getByRole('button', { name: 'Escalate' }).click()
  await page.getByText('Escalation recommended').first().waitFor()
  await page.getByRole('button', { name: 'Confirm escalation' }).click()
  await page.getByText(/Escalated to Vikram Rao/).first().waitFor()
  step('escalated to Vikram Rao; ownership updated')

  // 11. Timeline
  await page.getByText(/Classified as|AI check/).first().waitFor()
  for (const t of ['Ticket assigned to Priya Sharma', 'Supplier conversation created', 'Ticket reassigned to Arjun Mehta', 'Escalated to Vikram Rao']) {
    await page.getByText(t).first().waitFor()
  }
  step('timeline records classification, assignment, conversation, transfer, escalation')

  // 12-13. Lead: dashboard + insights
  await page.getByRole('button', { name: 'Account menu' }).click()
  await page.getByText('Sign out').click()
  await page.waitForURL('**/login')
  await login('rahul.kapoor@opsdesk.demo')
  await page.getByText('SLA breached').waitFor()
  step('lead dashboard loaded')
  await page.goto(`${BASE}/insights`)
  const findings = page.getByTestId('findings')
  await findings.getByText(/Hotel Supplier Alpha accounts for \d+% of refund-delay tickets/).waitFor()
  step('insights identify recurring Alpha refund-delay theme')

  // 14. AI could not classify -> handed to a human by email (simulated delivery without SMTP)
  await page.goto(`${BASE}/tickets?tboh=TBOH-61877`)
  await page.getByText('Please check booking TBOH-61877 urgently').first().click()
  const banner = page.getByTestId('handoff-banner')
  await banner.getByText('AI handed this ticket to a human.').waitFor()
  assert.match(await banner.innerText(), /ops-triage@tbo\.demo[\s\S]*Simulated delivery/)
  await banner.getByRole('button', { name: 'View email' }).click()
  await page.getByText(/could not classify ticket OPS-\d+ with enough confidence/).waitFor()
  await page.keyboard.press('Escape')
  await page.getByText(/Handed off to a human: email to ops-triage@tbo\.demo \[simulated delivery\]/).first().waitFor()
  step('low-confidence ticket emailed to a human; audited on the timeline')

  // 15. Guided cancellation & refund workflow (seeded case is waiting on the supplier)
  await page.goto(`${BASE}/tickets?tboh=TBOH-61902`)
  await page.getByText('Cancel 2 rooms at Seaview Residency').first().click()
  const rf = page.getByTestId('refund-workflow')
  await rf.getByText('Stage: Awaiting supplier confirmation').waitFor()
  await rf.locator('#rf-ref').fill('CXL-55120')
  await rf.getByRole('button', { name: 'Record confirmation' }).click()
  await rf.getByText('Stage: Track refund').waitFor()
  await rf.getByRole('button', { name: 'Update refund' }).click()
  await rf.getByText('Stage: Notify agency').waitFor()
  assert.match(await rf.locator('#rf-msg').inputValue(), /USD 620\.00[\s\S]*CXL-55120/)
  assert.equal(await rf.getByRole('button', { name: 'Approve & notify agency' }).isDisabled(), true)
  await rf.getByTestId('refund-approve').check()
  await rf.getByRole('button', { name: 'Approve & notify agency' }).click()
  await rf.getByText(/Workflow complete/).waitFor()
  await rf.getByText(/never modifies or cancels the booking/).waitFor()
  step('refund workflow: supplier confirmed, refund tracked, agency notified with approval')

  // 16. RAG suggested answer with citations to past resolved tickets
  const sa = page.getByTestId('suggested-answer')
  await sa.getByRole('button', { name: /Find similar cases/ }).click()
  await sa.getByTestId('suggested-answer-text').waitFor()
  assert.match(await sa.getByTestId('suggested-answer-text').innerText(), /\[OPS-\d+/)
  assert.ok(await sa.locator('a[href^="/tickets/"]').count() >= 2)
  await sa.getByRole('button', { name: 'Use as reply' }).click()
  await page.waitForFunction(() => (document.querySelector('textarea[aria-label="Add a note"]')?.value ?? '').startsWith('Dear Skyline Travels'))
  assert.doesNotMatch(await page.locator('textarea[aria-label="Add a note"]').inputValue(), /\[OPS-/)
  step('RAG answer cites similar resolved tickets and fills the reply box')

  assert.deepEqual(errors, [], `page errors: ${errors.join('; ')}`)
  console.log('\nE2E demo flow passed')
} catch (e) {
  await page.screenshot({ path: 'e2e-failure.png', fullPage: true })
  console.error('E2E FAILED:', e.message)
  process.exitCode = 1
} finally {
  await browser.close()
}
