/* global document, URL, fetch, clearTimeout, setTimeout, FormData */
'use strict'

const page = document.querySelector('#page')
const notice = document.querySelector('#notice')
const editor = document.querySelector('#editor')
const environment = document.querySelector('#environment')
const reset = document.querySelector('#reset')

const titles = {
  automation: 'Automation',
  review: 'Review Queue',
  overrides: 'Manual Overrides',
  associations: 'Associations',
  clubs: 'Clubs',
  links: 'Official Links',
  venues: 'Venues',
  clubVenues: 'Training Relationships',
  map: 'Map Preview',
}
const typeNames = {associations: 'Association', clubs: 'Club', venues: 'Venue', clubVenues: 'Training relationship'}
const linkTypes = {website: 'Website', facebook_page: 'Facebook Page', facebook_group: 'Facebook Group', association_profile: 'Association profile'}
const precisionTypes = {basketball_hall: 'Basketball hall', school_campus: 'School or campus', property: 'Property'}
const busyStatuses = new Set(['running', 'queued', 'cancelling'])

let state
let currentPage = 'automation'
let poll
let mapRequest = 0

function el(tag, props = {}, ...children) {
  const item = document.createElement(tag)
  Object.assign(item, props)
  for (const child of children.flat()) {
    if (child !== null && child !== undefined && child !== false) item.append(child)
  }
  return item
}

function textNode(tag, value, className) {
  return el(tag, {textContent: String(value ?? ''), className: className ?? ''})
}

function button(label, handler, kind = 'secondary', options = {}) {
  const item = el('button', {type: 'button', className: kind, textContent: label, ...options})
  if (handler) item.addEventListener('click', handler)
  return item
}

function heading(description, action) {
  page.append(el('div', {className: 'page-heading'},
    el('div', {}, textNode('h1', titles[currentPage]), description && textNode('p', description, 'muted')), action))
  page.querySelector('h1').id = 'page-title'
}

function empty(message) {
  return textNode('p', message, 'card muted')
}

function badge(label) {
  return textNode('span', String(label ?? '').replaceAll('_', ' '), 'badge')
}

function details(label, content) {
  return el('details', {}, textNode('summary', label), textNode('pre', typeof content === 'string' ? content : JSON.stringify(content, null, 2)))
}

function options(values, selected) {
  return Object.entries(values).map(([value, label]) => el('option', {value, selected: value === (selected ?? ''), textContent: label}))
}

function labelField(label, input) {
  input.setAttribute('aria-label', label)
  return el('label', {}, el('span', {}, label), input)
}

function input(name, value, props = {}) {
  return el('input', {name, value: value ?? '', ...props})
}

function select(name, values, value, props = {}) {
  return el('select', {name, ...props}, options(values, value))
}

function formDate() {
  const parts = new Intl.DateTimeFormat('en', {timeZone: 'Australia/Brisbane', year: 'numeric', month: '2-digit', day: '2-digit'}).formatToParts()
  const values = Object.fromEntries(parts.map(({type, value}) => [type, value]))
  return `${values.year}-${values.month}-${values.day}`
}

function rowName(group, id) {
  return state.pilot[group].find(row => row.id === id)?.name ?? id ?? ''
}

function rowLabel(group, row) {
  if (group === 'clubVenues') return `${rowName('clubs', row.clubId)} · ${rowName('venues', row.venueId)}`
  return row.name
}

function rowOptions(group) {
  return Object.fromEntries([['', 'Select…'], ...state.pilot[group]
    .map(row => [row.id, row.name])
    .sort((a, b) => a[1].localeCompare(b[1]))])
}

function publicLink(value) {
  try {
    const url = new URL(value)
    if (['https:', 'http:'].includes(url.protocol) && !url.username && !url.password) {
      return el('a', {href: url.href, target: '_blank', rel: 'noopener noreferrer', textContent: value})
    }
  } catch { /* Invalid URLs remain plain text. */ }
  return textNode('span', value ?? '—')
}

async function api(path, payload) {
  const response = await fetch('/api/' + path, payload === undefined ? {cache: 'no-store'} : {
    method: 'POST',
    headers: {'Content-Type': 'application/json', 'X-Admin-Token': state.csrf},
    body: JSON.stringify(payload),
  })
  const data = await response.json()
  if (!response.ok) throw new Error(data.error ?? `Request failed (${response.status})`)
  return data
}

function message(value, failed = false) {
  notice.textContent = value
  notice.classList.toggle('error', failed)
}

async function refresh() {
  state = await api('state')
  environment.dataset.mode = state.mode
  environment.textContent = {test: 'Test Data', real: 'Real Data', live: 'Live Validation'}[state.mode]
  reset.hidden = state.mode !== 'test'
  clearTimeout(poll)
  if (state.jobs.some(job => busyStatuses.has(job.status))) {
    poll = setTimeout(async () => {
      try {
        await refresh()
        if (currentPage === 'automation') renderJobs()
      } catch (error) {
        message(error.message, true)
      }
    }, 1400)
  }
}

async function mutate(path, payload, success, source) {
  if (source) source.disabled = true
  try {
    await api(path, payload)
    await refresh()
    if (editor.open) editor.close()
    message(success)
    render()
    return true
  } catch (error) {
    if (editor.open) editor.querySelector('.error').textContent = error.message
    else message(error.message, true)
    return false
  } finally {
    if (source) source.disabled = false
  }
}

function render() {
  page.replaceChildren()
  document.querySelectorAll('nav [data-page]').forEach(item => {
    if (item.dataset.page === currentPage) item.setAttribute('aria-current', 'page')
    else item.removeAttribute('aria-current')
  })
  const views = {automation, review, overrides, links, map: mapPreview}
  if (views[currentPage]) views[currentPage]()
  else manage(currentPage)
}

function table(columns, rows) {
  return el('div', {className: 'table-wrap'}, el('table', {},
    el('thead', {}, el('tr', {}, columns.map(name => el('th', {scope: 'col', textContent: name})))),
    el('tbody', {}, rows.map(cells => el('tr', {}, cells.map(value => el('td', {}, value ?? '—')))))))
}

function searchable(entries, format, draw, label, filters = []) {
  const search = input('search', '', {type: 'search', placeholder: label, className: 'search'})
  search.setAttribute('aria-label', label)
  const result = el('div', {className: 'stack'})
  function update() {
    const query = search.value.trim().toLocaleLowerCase()
    const filtered = entries.filter(row => format(row).toLocaleLowerCase().includes(query)
      && filters.every(({control, matches}) => matches(row, control.value)))
    const content = filtered.length ? draw(filtered) : empty('No matching records.')
    result.replaceChildren(...[content].flat())
  }
  search.addEventListener('input', update)
  for (const {control} of filters) control.addEventListener('change', update)
  page.append(el('div', {className: 'actions'}, search, filters.map(filter => labelField(filter.label, filter.control))), result)
  update()
}

function manage(group) {
  const title = typeNames[group]
  const rows = [...state.pilot[group]].sort((left, right) => rowLabel(group, left).localeCompare(rowLabel(group, right)))
  heading(`${rows.length} records in ${environment.textContent}.`, button(`Add ${title}`, () => editEntity(group), 'primary'))
  searchable(rows, row => JSON.stringify(row) + rowLabel(group, row) + rowName('associations', row.associationId), filtered => {
    const columns = {
      associations: ['Association', 'Official source', 'Actions'],
      clubs: ['Club', 'Association', 'Actions'],
      venues: ['Venue', 'Address', 'Coordinates', 'Actions'],
      clubVenues: ['Club', 'Venue', 'Status', 'Actions'],
    }
    return table(columns[group], filtered.map(row => {
      const actions = el('div', {className: 'actions'}, button('Edit', () => editEntity(group, row)),
        group !== 'associations' && button('Delete', () => deleteEntity(group, row), 'danger'))
      const name = el('div', {}, textNode('strong', row.name), row.ownerVerified && el('div', {}, badge('Owner Verified')))
      const cells = {
        associations: () => [name, publicLink(row.sourceUrl)],
        clubs: () => [name, rowName('associations', row.associationId)],
        venues: () => [name, row.address, row.coordinates ? precisionTypes[row.coordinates.precision] ?? row.coordinates.precision : 'Unmapped'],
        clubVenues: () => [rowName('clubs', row.clubId), rowName('venues', row.venueId), badge(row.evidenceStatus)],
      }
      return [...cells[group](), actions]
    }))
  }, `Search ${titles[group].toLowerCase()}`)
}

function openForm(title, fields, submitLabel, onSubmit, kind = 'primary') {
  const error = el('p', {className: 'error'})
  error.setAttribute('role', 'alert')
  const cancel = button('Cancel', () => editor.close())
  const submit = button(submitLabel, null, kind, {type: 'submit'})
  const form = el('form', {className: 'stack'}, fields, error, el('div', {className: 'actions'}, submit, cancel))
  form.addEventListener('submit', event => {
    event.preventDefault()
    error.textContent = ''
    try {
      onSubmit(new FormData(form), submit)
    } catch (exception) {
      error.textContent = exception.message
    }
  })
  editor.replaceChildren(el('h2', {id: 'editor-title', textContent: title}), form)
  editor.showModal()
}

function ownerFields(row = {}) {
  return [
    labelField('Verification date', input('checkedAt', (row.ownerVerified?.checkedAt ?? formDate()).slice(0, 10), {type: 'date', required: true})),
    labelField('Verification basis', el('textarea', {name: 'reason', required: true, maxLength: 240,
      placeholder: 'Summarise how you verified this change. Omit private details.'})),
  ]
}

function editEntity(group, row = {}) {
  const fields = []
  const edits = []
  function field(label, name, element, original = element.value, serialize = value => value.trim()) {
    fields.push(labelField(label, element))
    edits.push({name, original, serialize})
  }
  if (group !== 'clubVenues') field('Name', 'name', input('name', row.name, {required: true, maxLength: 140}))
  if (group === 'clubs') {
    field('Association', 'associationId', select('associationId', rowOptions('associations'), row.associationId, {required: true}))
    const eligibility = row.youthVerified === true ? 'verified' : row.id && row.youthVerified === undefined ? 'keep' : 'unknown'
    const eligibilityOptions = {
      ...(eligibility === 'keep' && {keep: 'Keep existing eligibility'}),
      unknown: 'Unverified', verified: 'Verified',
    }
    field('Youth eligibility', 'youthVerified', select('youthVerified', eligibilityOptions, eligibility),
      eligibility, value => value === 'verified')
    field('Eligibility note', 'eligibilityNote', input('eligibilityNote', row.eligibilityNote, {maxLength: 180}), row.eligibilityNote ?? '', value => value.trim() || null)
  }
  if (group === 'clubs' || group === 'associations') {
    field(group === 'clubs' ? 'Affiliation source URL (optional)' : 'Official source URL (optional)', 'sourceUrl',
      input('sourceUrl', row.sourceUrl, {type: 'url'}))
  }
  if (group === 'venues') {
    field('Physical address', 'address', input('address', row.address, {required: true, maxLength: 180}))
    field('Suburb', 'suburb', input('suburb', row.suburb, {maxLength: 80}))
    field('Address source URL (optional)', 'addressSourceUrl', input('addressSourceUrl', row.addressSourceUrl, {type: 'url'}))
    const point = row.coordinates ?? {}
    fields.push(el('fieldset', {}, textNode('legend', 'Coordinates'),
      el('div', {className: 'grid'},
        labelField('Longitude', input('longitude', point.longitude, {type: 'number', step: 'any'})),
        labelField('Latitude', input('latitude', point.latitude, {type: 'number', step: 'any'})),
        labelField('Precision', select('precision', {'': 'Unmapped', ...precisionTypes}, point.precision)))))
  }
  if (group === 'clubVenues') {
    field('Club', 'clubId', select('clubId', rowOptions('clubs'), row.clubId, {required: true}))
    field('Venue', 'venueId', select('venueId', rowOptions('venues'), row.venueId, {required: true}))
    field('Status', 'evidenceStatus', select('evidenceStatus', {
      confirmed_regular: 'Confirmed regular training', candidate: 'Candidate', historical: 'Historical',
      ...(row.evidenceStatus ? {[row.evidenceStatus]: row.evidenceStatus.replaceAll('_', ' ')} : {}),
    }, row.evidenceStatus ?? 'confirmed_regular'))
    field('Training source URL (optional)', 'sourceUrl', input('sourceUrl', row.sourceUrl, {type: 'url'}))
  }
  openForm(`${row.id ? 'Edit' : 'Add'} ${typeNames[group]}`, [...fields, ...ownerFields(row)], 'Save Owner Verified', (data, submit) => {
    const value = {}
    for (const {name, original, serialize} of edits) {
      const next = data.get(name)
      if (row.id ? next !== original : next !== '') value[name] = serialize(next)
    }
    if (group === 'venues') {
      const original = row.coordinates ?? {}
      const values = ['longitude', 'latitude', 'precision'].map(name => data.get(name))
      const changed = values.some((item, index) => item !== String([original.longitude, original.latitude, original.precision][index] ?? ''))
      if (changed) {
        if (values.every(item => item === '')) value.coordinates = null
        else if (values.some(item => item === '')) throw new Error('Enter both coordinates and their precision, or clear all three.')
        else value.coordinates = {longitude: Number(values[0]), latitude: Number(values[1]), precision: values[2], matchedAddress: data.get('address').trim()}
      } else if (value.address && row.coordinates) {
        throw new Error('Verify and update the coordinates for the new address, or clear them.')
      }
    }
    if (group === 'clubVenues' && !row.id) value.activityType = 'regular_team_training'
    if (row.id && !Object.keys(value).length) throw new Error('Change at least one field before saving.')
    value.checkedAt = data.get('checkedAt')
    mutate('manual', {group, id: row.id, action: 'upsert', value, reason: data.get('reason')}, 'Saved Owner Verified change.', submit)
  })
}

function deleteEntity(group, row) {
  openForm(`Delete ${typeNames[group]}`, [
    textNode('p', rowLabel(group, row)),
    textNode('p', 'This creates a recoverable deletion in Manual Overrides.', 'muted'),
    ...ownerFields(row),
  ], 'Confirm deletion', (data, submit) => mutate('manual', {
    group, id: row.id, action: 'delete', value: {checkedAt: data.get('checkedAt')}, reason: data.get('reason'),
  }, 'Deleted. You can undo this change in Manual Overrides.', submit), 'danger')
}


function links() {
  heading('Manage the official destinations shown for each Club.', button('Add official link', () => editLink(), 'primary'))
  const rows = state.pilot.clubs.flatMap(club => club.officialEntries.map((entry, index) => ({club, entry, index})))
  searchable(rows, ({club, entry}) => [club.name, linkTypes[entry.type], entry.url].join(' '),
    filtered => table(['Club', 'Type', 'Official URL', 'Actions'], filtered.map(row => [
      row.club.name, linkTypes[row.entry.type], publicLink(row.entry.url),
      el('div', {className: 'actions'}, button('Edit', () => editLink(row)),
        button('Delete', () => editLink(row, true), 'danger')),
    ])), 'Search official links')
}

function editLink(row, remove = false) {
  const fields = remove ? [textNode('p', `${row.club.name} · ${row.entry.url}`)] : [
    row ? textNode('p', row.club.name) : labelField('Club', select('clubId', rowOptions('clubs'), '', {required: true})),
    labelField('Link type', select('type', linkTypes, row?.entry.type ?? 'website')),
    labelField('Official URL', input('url', row?.entry.url, {type: 'url', required: true})),
  ]
  openForm(remove ? 'Delete official link' : row ? 'Edit official link' : 'Add official link',
    [...fields, ...ownerFields(row?.club)], remove ? 'Confirm deletion' : 'Save Owner Verified', (data, submit) => {
      const club = row?.club ?? state.pilot.clubs.find(item => item.id === data.get('clubId'))
      const entries = [...club.officialEntries]
      if (remove) entries.splice(row.index, 1)
      else {
        const entry = {type: data.get('type'), url: data.get('url').trim()}
        if (entries.some((existing, index) => index !== row?.index && existing.url === entry.url)) {
          throw new Error('That official URL is already listed.')
        }
        if (row) entries[row.index] = entry
        else entries.push(entry)
      }
      const value = {officialEntries: entries, checkedAt: data.get('checkedAt')}
      mutate('manual', {group: 'clubs', id: club.id, action: 'upsert', value, reason: data.get('reason')},
        remove ? 'Official link deleted.' : 'Saved official link.', submit)
    }, remove ? 'danger' : 'primary')
}

function automation() {
  const real = state.mode !== 'test'
  heading(real ? 'Investigate official public sources or replay a reviewed local source bundle.' :
    'Run a simulated investigation with isolated fixtures.')
  const operations = {new: 'Discover an Association', update: 'Update an Association'}
  if (state.mode !== 'live') operations.batch = 'Update all Associations'
  const operation = select('operation', operations, 'new')
  const target = input('target', '', {required: true, maxLength: 300, placeholder: 'Association name or official URL'})
  const existing = select('existing', rowOptions('associations'), '', {required: true})
  const scope = select('scope', {full: 'Full investigation', clubs: 'Clubs and official links', venues: 'Training venues'}, 'full')
  const budget = input('budget', '1.00', {type: 'number', min: '0', max: state.mode === 'live' ? '1' : '100', step: '0.01', required: true})
  const scenario = select('scenario', {success: 'Standard result', alternate: 'Changed source fields', partial: 'Partial success',
    failed: 'Source failure', budget: 'Budget exhausted'}, 'success')
  const estimate = el('output')
  estimate.setAttribute('aria-live', 'polite')
  const authorize = input('authorize', '', {type: 'checkbox'})
  const collectPublic = input('collectPublic', '', {type: 'checkbox'})
  const focus = input('focusClub', '', {maxLength: 120})
  const submit = button('Start investigation', null, 'primary', {type: 'submit'})
  const targetLabel = labelField('Association name or official URL', target)
  const existingLabel = labelField('Association', existing)
  const form = el('form', {className: 'card stack'}, textNode('h2', 'New investigation'),
    el('div', {className: 'grid'}, labelField('Operation', operation), targetLabel, existingLabel, labelField('Investigation scope', scope), real && labelField('Focus on Club (optional)', focus),
      labelField('Estimated budget per Association (USD)', budget), !real && labelField('Test fixture', scenario)),
    estimate,
    real && el('label', {className: 'check'}, collectPublic,
      textNode('span', 'Collect public Association and Club sources. Leave unchecked to replay a reviewed local source bundle.')),
    real && el('label', {className: 'check'}, authorize,
      textNode('span', 'Authorize paid Semantic API calls for independently approved source excerpts. Leave unchecked to process local evidence and cached results only.')),
    el('div', {className: 'actions'}, submit))
  function updateEstimate() {
    targetLabel.hidden = target.disabled = operation.value !== 'new'
    existingLabel.hidden = existing.disabled = operation.value !== 'update'
    const count = operation.value === 'batch' ? state.pilot.associations.length : 1
    const amount = (Number(budget.value || 0) * count).toFixed(2)
    const basis = real ? 'up to 100 Semantic API attempts per Association' : 'simulated budget'
    estimate.textContent = `${count} Association${count === 1 ? '' : 's'} · USD ${amount} estimated total · ${basis}`
  }
  operation.addEventListener('change', updateEstimate)
  budget.addEventListener('input', updateEstimate)
  updateEstimate()
  form.addEventListener('submit', event => {
    event.preventDefault()
    mutate('run', {
      operation: operation.value, target: operation.value === 'update' ? existing.value : target.value.trim(),
      scope: scope.value, budget: Number(budget.value), authorize: authorize.checked, collectPublic: collectPublic.checked, focusClub: focus.value.trim(), ...(!real && {scenario: scenario.value}),
    }, 'Investigation submitted.', submit)
  })
  page.append(form, el('h2', {textContent: 'Run history'}), el('div', {id: 'jobs', className: 'stack'}))
  renderJobs()
}

function prettyDate(value) {
  if (!value) return '—'
  const date = new Date(value)
  if (Number.isNaN(date.valueOf())) return value
  return new Intl.DateTimeFormat('en-AU', {dateStyle: 'medium', timeStyle: 'short', timeZone: 'Australia/Brisbane'}).format(date)
}

function renderJobs() {
  const container = page.querySelector('#jobs')
  if (!container) return
  const open = new Set([...container.querySelectorAll('details[open]')].map(item => item.dataset.key))
  const selected = new Map([...container.querySelectorAll('input[type="checkbox"]')].map(item => [item.name, item.checked]))
  container.replaceChildren()
  if (!state.jobs.length) {
    container.append(empty('No investigations have been run.'))
    return
  }
  for (const job of [...state.jobs].sort((left, right) => String(right.createdAt).localeCompare(String(left.createdAt)))) {
    const request = job.request ?? {}
    const target = rowName('associations', request.target) || (request.operation === 'batch' ? 'All Associations' : 'Investigation')
    const metadata = el('p', {className: 'muted'}, prettyDate(job.createdAt),
      typeof request.budget === 'number' ? ` · USD ${request.budget.toFixed(2)} estimated per Association` : '')
    const active = busyStatuses.has(job.status)
    const status = badge(job.status)
    const card = el('article', {className: 'card stack'}, el('div', {className: 'bar'}, textNode('h3', target), status), metadata)
    if (active) {
      const cancel = button('Cancel investigation', () => mutate('cancel', {id: job.id}, 'Cancellation requested.', cancel), 'danger')
      card.append(cancel)
    }
    if (job.error) card.append(textNode('p', job.error, 'error'))
    const log = details('Execution log', (job.logs ?? []).map(line => typeof line === 'string' ? line : JSON.stringify(line)).join('\n') || 'No log entries.')
    log.dataset.key = `${job.id}:log`
    card.append(log)
    if (job.sources?.length) card.append(details('Captured source versions', job.sources))
    if (job.usage || job.estimatedCostUsd !== undefined || job.simulatedRequests !== undefined) {
      card.append(details('Usage and cost estimates', {
        estimatedCostUsd: job.estimatedCostUsd, requestedBudgetUsd: job.requestedBudgetUsd,
        semanticRequests: job.semanticRequests, simulatedRequests: job.simulatedRequests,
        settings: job.semanticSettings, attempts: job.usage,
      }))
    }
    if (job.preview) {
      if (job.preview.error) card.append(textNode('p', job.preview.error, 'error'))
      if (job.preview.conflicts?.length) card.append(badge(`${job.preview.conflicts.length} manual conflicts`))
      const preview = details('Validation and preview', job.preview)
      preview.dataset.key = `${job.id}:preview`
      card.append(preview)
    }
    if (job.candidates?.length) card.append(candidateList(job, selected))
    if (job.review?.length) card.append(details(`Review Queue · ${job.review.length}`, job.review))
    for (const item of card.querySelectorAll('details')) item.open = open.has(item.dataset.key)
    container.append(card)
  }
}

function candidateList(job, selected) {
  const fieldset = el('fieldset', {className: 'stack'}, textNode('legend', `Candidates · ${job.candidates.length}`))
  const checks = []
  job.candidates.forEach((candidate, index) => {
    const approved = (job.approved ?? []).includes(index)
    const disabled = approved || candidate.valid === false || busyStatuses.has(job.status)
    const key = `${job.id}:${index}`
    const check = input(key, '', {type: 'checkbox', checked: !disabled && (selected.get(key) ?? true), disabled})
    checks.push(check)
    const previous = Object.hasOwn(candidate, 'before') ? candidate.before : state.pilot[candidate.group]?.find(row => row.id === candidate.id)
    const type = candidate.action === 'delete' ? 'Delete' : previous ? 'Update' : 'Add'
    const label = `${type} · ${typeNames[candidate.group] ?? candidate.group} · ${candidate.value?.name ?? previous?.name ?? candidate.id}`
    const payload = details('Candidate details', {...candidate, before: previous ?? null, after: candidate.value ?? null})
    payload.dataset.key = key
    fieldset.append(el('div', {}, el('label', {className: 'check'}, check, textNode('span', label), approved && badge('Approved')), payload))
  })
  if (checks.some(check => !check.disabled)) {
    const approve = button('Approve selected candidates', () => {
      const candidates = checks.flatMap((check, index) => check.checked ? [index] : [])
      if (!candidates.length) return message('Select at least one candidate to approve.', true)
      mutate('approve', {id: job.id, candidates}, 'Selected candidates approved.', approve)
    }, 'primary')
    fieldset.append(el('div', {className: 'actions'}, approve,
      button('Select all', () => checks.forEach(check => { if (!check.disabled) check.checked = true })),
      button('Clear selection', () => checks.forEach(check => { check.checked = false }))))
  }
  return fieldset
}

function review() {
  heading('Inspect source evidence and resolve candidate facts.')
  const rows = [...(state.pilot.reviewItems ?? []), ...(state.review ?? [])]
  const keyedRows = new Map(rows.map(row => [row.id ? (row.jobId ?? '') + ':' + row.id : JSON.stringify(row), row]))
  searchable([...keyedRows.values()], row => JSON.stringify(row), filtered =>
    filtered.map(row => {
      const facts = row.facts
      const status = row.resolution?.status ?? row.status
      const pending = facts && status === 'pending_review'
      const note = row.resolution?.note ?? row.note
      return el('article', {className: 'card stack'},
        el('div', {className: 'bar'}, textNode('h3', row.name ?? row.reason ?? row.message ?? 'Review item'), badge(status ?? 'Needs review')),
        row.reason && textNode('p', row.reason),
        row.sourceUrl && el('div', {}, publicLink(row.sourceUrl)),
        facts ? reviewEvidence(facts) : details('Review details', row),
        row.semanticResult && details('Semantic results pending independent review', row.semanticResult),
        note && textNode('p', note),
        pending && el('div', {className: 'actions'},
          button(facts.kind === 'semantic_transfer' ? 'Authorize excerpt transfer' : 'Confirm evidence', () => reviewDecision(row, 'confirmed'), 'primary'),
          button('Reject candidate', () => reviewDecision(row, 'rejected'), 'danger')))
    }), 'Search the review queue')
}

function reviewEvidence(facts) {
  const sources = Array.isArray(facts.evidence) ? facts.evidence : [facts.evidence]
  return el('div', {className: 'stack'},
    details('Candidate facts', facts.changes),
    facts.modelTrace && details('Model provenance', facts.modelTrace),
    facts.locationReuse && details('Existing approved location', facts.locationReuse),
    sources.map(source => el('div', {},
      textNode('p', (source.kind ?? 'Captured source') + ' · ' + prettyDate(source.checkedAt)),
      publicLink(source.sourceUrl),
      details('Evidence excerpt', source.quote),
      details('Captured source context', source.context),
      details('Source proof', {sha256: source.sourceSha256, captureSha256: source.captureSha256, byteSpan: source.span}))))
}

function reviewDecision(row, decision) {
  const confirm = decision === 'confirmed'
  const transfer = confirm && row.facts.kind === 'semantic_transfer'
  const priorBasis = transfer && state.review.find(item => item !== row && item.sourceUrl === row.sourceUrl
    && item.facts?.kind === 'semantic_transfer' && item.resolution?.decision === 'confirmed')?.resolution.note
  openForm(transfer ? 'Authorize excerpt transfer' : confirm ? 'Confirm reviewed evidence' : 'Reject reviewed candidate', [
    textNode('p', row.reason),
    reviewEvidence(row.facts),
    textNode('p', transfer
      ? 'Send only the shown excerpt. Record the licence, permission or other applicable basis and conditions. Public access alone is insufficient.'
      : confirm ? 'Confirmation stages eligible candidates for a separate approval.' : 'Rejection records your decision in the queue.'),
    labelField('Review basis', el('textarea', {name: 'note', required: true, maxLength: 500, value: priorBasis || ''})),
  ], transfer ? 'Authorize and analyze' : confirm ? 'Confirm review' : 'Record rejection', (data, submit) => {
    mutate('review', {id: row.id, jobId: row.jobId, evidenceHash: row.evidenceHash, decision, note: data.get('note')},
      confirm ? 'Evidence reviewed. Check the investigation to approve eligible candidates.' : 'Rejection recorded.', submit)
  }, confirm ? 'primary' : 'danger')
}

function overrides() {
  heading('Inspect and manage protected fields, recoverable deletions, and history.')
  const conflicts = state.conflicts ?? []
  if (conflicts.length) {
    page.append(el('section', {className: 'card'}, textNode('h2', `Automation conflicts · ${conflicts.length}`),
      conflicts.map(conflict => details(conflict.reason ?? conflict.message ?? conflict.id ?? 'Protected record conflict', conflict))))
  }
  const items = [...(state.overrides ?? [])].sort((a, b) => String(b.changedAt).localeCompare(String(a.changedAt)))
  const statuses = Object.fromEntries(items.map(item => [item.status ?? 'active', item.status ?? 'active']))
  searchable(items, item => JSON.stringify(item), filtered =>
    filtered.map(item => {
      const active = !['undone', 'released', 'superseded'].includes(item.status)
      const id = item.operation_id ?? item.operationId ?? item.id
      const row = item.after ?? item.before
      const name = row?.name ?? (item.group === 'clubVenues' && row ? rowLabel(item.group, row) : item.id)
      const fields = Array.isArray(item.fields) ? item.fields : Object.keys(item.fields ?? {})
      return el('article', {className: 'card stack'},
        el('div', {className: 'bar'}, textNode('h3', `${typeNames[item.group] ?? item.group} · ${name}`), badge(item.status ?? 'active')),
        textNode('p', `${item.action} · Owner Verified · ${prettyDate(item.changedAt)}`, 'muted'),
        textNode('p', item.reason),
        fields.length > 0 && textNode('p', `Protected fields · ${fields.join(', ')}`, 'muted'),
        details('Before and after', {before: item.before, after: item.after, checkedAt: item.checkedAt}),
        item.revisions?.length ? details('Protection history', item.revisions) : null,
        active && el('div', {className: 'actions'},
          button('Undo', () => overrideAction(id, 'undo', [])),
          button('Release protection', () => overrideAction(id, 'release', fields))))
    }), 'Search override history', [{
    label: 'Protection status', control: select('status', {'': 'All statuses', ...statuses}, ''),
    matches: (item, value) => !value || value === (item.status ?? 'active'),
  }])
}

function overrideAction(id, action, fields) {
  const undo = action === 'undo'
  const inputs = fields.map(field => el('label', {className: 'check'},
    input('fields', field, {type: 'checkbox', checked: true}), textNode('span', field)))
  openForm(undo ? 'Undo manual change' : 'Release protection',
    [textNode('p', undo ? 'Reverse this operation and keep it in the history.' :
      'Selected fields can be managed by automation again.'), ...inputs],
    undo ? 'Confirm undo' : 'Confirm release', (data, submit) => {
      const selected = data.getAll('fields')
      if (fields.length && !selected.length) throw new Error('Select at least one field.')
      mutate('override', {id, action, ...(selected.length ? {fields: selected} : {})},
        undo ? 'Manual change undone.' : 'Protection released.', submit)
    })
}

async function mapPreview() {
  heading('Preview approved training locations and shared map markers.',
    el('a', {className: 'secondary', href: '/api/map', download: 'venues.geojson', textContent: 'Download GeoJSON'}))
  if (state.manifest?.revision) {
    page.append(el('div', {className: 'card'}, el('div', {className: 'bar'},
      textNode('h2', 'Approved local snapshot'), textNode('span', prettyDate(state.manifest.createdAt), 'muted')),
      details('Snapshot manifest', state.manifest)))
  }
  const token = ++mapRequest
  try {
    const data = await api('map')
    if (currentPage !== 'map' || token !== mapRequest) return
    const features = data.features ?? []
    const markers = new Map()
    for (const {geometry, properties} of features) {
      const key = geometry.coordinates.join(',')
      if (!markers.has(key)) markers.set(key, {coordinates: geometry.coordinates, venues: []})
      markers.get(key).venues.push(properties)
    }
    const points = [...markers.values()]
    if (!points.length) {
      page.append(empty('No approved training locations have coordinates.'))
      return
    }
    const canvas = el('canvas', {width: 800, height: 350})
    canvas.setAttribute('aria-label', `Offline coordinate plot of ${points.length} training markers. Locations are listed below.`)
    canvas.setAttribute('role', 'img')
    const coordinatePairs = points.map(point => point.coordinates)
    const markerLabel = textNode('p', `${points.length} markers · Offline plot of longitude and latitude`, 'muted')
    markerLabel.setAttribute('aria-live', 'polite')
    page.append(el('div', {className: 'card stack'}, canvas, markerLabel))
    drawMap(canvas, coordinatePairs)
    const focusButtons = []
    const locations = table(['Training location', 'Coordinates'], points.map(({coordinates, venues}, index) => {
      const names = venues.map(venue => venue.name ?? venue.address ?? 'Training location').join(' · ')
      const focus = button(names, () => {
        focusButtons.forEach(item => item.setAttribute('aria-pressed', String(item === focus)))
        drawMap(canvas, coordinatePairs, index)
        markerLabel.textContent = names + ' · ' + coordinates.map(value => value.toFixed(5)).join(', ')
      })
      focus.setAttribute('aria-pressed', 'false')
      focusButtons.push(focus)
      return [focus, coordinates.map(value => value.toFixed(5)).join(', ')]
    }))
    locations.classList.add('map-locations')
    page.append(locations)
  } catch (error) {
    if (currentPage === 'map' && token === mapRequest) message(error.message, true)
  }
}

function drawMap(canvas, points, selectedIndex = -1) {
  const ctx = canvas.getContext('2d')
  if (!ctx) return
  ctx.clearRect(0, 0, canvas.width, canvas.height)
  const lngs = points.map(point => point[0])
  const lats = points.map(point => point[1])
  const padding = 36
  const width = canvas.width - 2 * padding
  const height = canvas.height - 2 * padding
  const minLng = Math.min(...lngs) - .01
  const maxLng = Math.max(...lngs) + .01
  const minLat = Math.min(...lats) - .01
  const maxLat = Math.max(...lats) + .01
  ctx.strokeStyle = '#d7e0d8'
  ctx.beginPath()
  for (let step = 0; step <= 6; step++) {
    const x = padding + step * width / 6
    const y = padding + step * height / 6
    ctx.moveTo(x, padding)
    ctx.lineTo(x, canvas.height - padding)
    ctx.moveTo(padding, y)
    ctx.lineTo(canvas.width - padding, y)
  }
  ctx.stroke()
  for (const [index, [longitude, latitude]] of points.entries()) {
    const selected = index === selectedIndex
    ctx.fillStyle = selected ? '#b55c14' : '#164c37'
    const x = padding + (longitude - minLng) / (maxLng - minLng) * width
    const y = canvas.height - padding - (latitude - minLat) / (maxLat - minLat) * height
    ctx.beginPath()
    ctx.arc(x, y, selected ? 8 : 5, 0, Math.PI * 2)
    ctx.fill()
  }
}

document.querySelector('nav').addEventListener('click', event => {
  const item = event.target.closest('[data-page]')
  if (!item || !state) return
  currentPage = item.dataset.page
  message('')
  render()
})

reset.addEventListener('click', () => {
  openForm('Reset test data', [textNode('p', 'Remove the current test changes, investigation history and review items.')],
    'Confirm reset', (_data, submit) => mutate('reset', {}, 'Test data reset.', submit), 'danger')
})

refresh().then(render).catch(error => {
  page.querySelector('h1').textContent = 'Local Admin unavailable'
  message(error.message, true)
})
