const api = 'API_URL'
const el = id => document.getElementById(id)
const form = el('ride')
const fields = form.elements
const modal = el('modal')
const mine = new Set(JSON.parse(localStorage.getItem('rideIds') || '[]'))
const places = new Map([...form.querySelectorAll('select[name=pickup] option,select[name=destination] option')]
  .map(o => [o.value, o.text]))
const minutes = value => Number(value.slice(0,2))*60 + Number(value.slice(3))
const time = n => [Math.floor(n/60), n%60].map(x => String(x).padStart(2,'0')).join(':')
const cab = id => id.replace('cab-', 'Cab ')
let riders = new Map()
let selected
let busy = false

function append(parent, tag, text, className = '') {
  const item = document.createElement(tag)
  item.textContent = text
  item.className = className
  parent.append(item)
  return item
}

async function request(path, body) {
  const options = body === undefined ? {} : {
    method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(body)
  }
  const response = await fetch(api + path, options)
  if (response.status === 404 && path === '/plan') return null
  const data = await response.json()
  if (!response.ok) throw Error(data.error || data.message || 'Request failed')
  return data
}

async function run(action) {
  if (busy) return
  busy = true
  el('warning').textContent = ''
  el('status').className = ''
  el('status').textContent = 'Working…'
  document.querySelectorAll('button').forEach(b => b.disabled = true)
  try {
    el('status').textContent = await action() || ''
  } catch (err) {
    el('status').className = 'error'
    el('status').textContent = err.message
    if (modal.open) el('warning').textContent = err.message
  } finally {
    busy = false
    document.querySelectorAll('button').forEach(b => b.disabled = false)
    el('solve').disabled = !riders.size
  }
}

function page(plan) {
  el('entry').hidden = plan
  el('plan').hidden = !plan
  el('home').setAttribute('aria-pressed', !plan)
  el('view').setAttribute('aria-pressed', plan)
}

async function refresh() {
  const rows = await request('/requests')
  riders = new Map(rows.map(r => [r.id, r]))
  const own = rows.filter(r => mine.has(r.id))
  el('count').textContent = own.length
  el('mine').replaceChildren()
  if (!own.length) append(el('mine'),'p','Requests added on this device will appear here.')
  for (const r of own) {
    const card = append(el('mine'),'div','','person')
    append(card,'b',r.name)
    append(card,'p',places.get(r.pickup)+' → '+places.get(r.destination))
    append(card,'p',time(r.earliest)+' – '+time(r.latest)+(r.women_only?' · Women only':''))
  }
  el('total').textContent = rows.length+' campus request'+(rows.length===1?'':'s')+' in total'
}

function person(card, id, moves) {
  const rider = riders.get(id)
  const row = append(card,'div','','person')
  append(row,'b',rider?.name || id)
  if (rider) append(row,'p',places.get(rider.pickup)+' · '+time(rider.earliest)+' – '+time(rider.latest))
  if (rider && mine.has(id)) {
    append(row,'button','My train is delayed','plain').onclick = () => {
      selected = id
      el('who').textContent = rider.name+' · '+places.get(rider.destination)
      el('delay').reset()
      el('delay').elements.minutes.max = 1439-rider.latest
      el('warning').textContent = ''
      modal.showModal()
    }
  }
  const move = moves.find(m => m.request_id === id)
  if (move) {
    row.classList.add('moved')
    append(row,'p','Moved from '+cab(move.from_group)+' to '+cab(move.to_group))
    setTimeout(() => row.classList.remove('moved'), 6500)
  }
}

function render(plan) {
  page(true)
  const cards = el('cards')
  cards.replaceChildren()
  el('rules').hidden = !plan
  if (!plan) return 'Add a request and solve to create a plan.'
  const count = plan.violations.length
  el('rules').textContent = (count?'':'✓ ')+count+' rule violations'
  el('rules').className = count?'':'ok'
  if (!plan.groups.length) append(cards,'p','No active rides. Add a request to get started.')
  for (const g of plan.groups) {
    const card = append(cards,'section','')
    append(card,'h3',cab(g.group_id)+' · '+places.get(g.destination))
    append(card,'p','Pickup order: '+g.pickup_order.map(x=>places.get(x)).join(' → '))
    append(card,'p','Leave by '+time(g.depart_time)+' · ₹'+g.cost_per_person+' per person','fare')
    for (const id of g.member_ids) person(card,id,plan.moved || [])
  }
  window.scrollTo(0,0)
}

async function loadSample() {
  const response = await fetch('seed_requests.json')
  if (!response.ok) throw Error('Could not load the sample file.')
  const sample = await response.json()
  const existing = new Set((await request('/requests')).map(row => row.id))
  let added = 0
  // Each write can change the shared plan, so submit one at a time.
  for (const row of sample) {
    if (existing.has(row.id)) continue
    el('status').textContent = 'Adding '+row.name+'…'
    try {
      await request('/requests', row)
    } catch (err) {
      // Another browser may have added this ID since our initial GET.
      if (err.message === 'Duplicate request id') continue
      throw err
    }
    existing.add(row.id)
    mine.add(row.id)
    localStorage.setItem('rideIds', JSON.stringify([...mine]))
    added++
  }
  el('status').textContent = 'Solving cab plan…'
  await refresh()
  render(await request('/solve', {}))
  return 'Sample loaded · '+added+' added · '+(sample.length-added)+' already present'
}

el('sample').onclick = () => run(loadSample)
fields.gender.onchange = () => {
  fields.women_only.disabled = fields.gender.value !== 'F'
  if (fields.women_only.disabled) fields.women_only.checked = false
}
form.oninput = () => fields.latest.setCustomValidity('')
form.onsubmit = event => {
  event.preventDefault()
  const row = Object.fromEntries(new FormData(form))
  row.id = crypto.randomUUID()
  row.name = row.name.trim()
  row.women_only = fields.women_only.checked
  row.luggage = Number(row.luggage)
  row.earliest = minutes(row.earliest)
  row.latest = minutes(row.latest)
  if (row.latest-row.earliest < 10) {
    fields.latest.setCustomValidity('Allow at least 10 minutes between departure times.')
    return fields.latest.reportValidity()
  }
  run(async () => {
    await request('/requests',row)
    mine.add(row.id)
    localStorage.setItem('rideIds', JSON.stringify([...mine]))
    form.reset()
    fields.gender.onchange()
    await refresh()
    el('mine').scrollIntoView({block:'nearest'})
    return 'Request added for '+row.name+'.'
  })
}
el('home').onclick = () => run(async () => { page(false); await refresh() })
el('view').onclick = () => run(async () => { await refresh(); return render(await request('/plan')) })
el('solve').onclick = () => run(async () => { await refresh(); return render(await request('/solve',{})) })
el('close').onclick = () => modal.close()
el('delay').onsubmit = event => {
  event.preventDefault()
  run(async () => {
    const amount = el('delay').elements.minutes.valueAsNumber
    const plan = await request('/delay',{request_id:selected,minutes:amount})
    modal.close()
    await refresh()
    render(plan)
    return 'Delay applied · '+amount+' min. '+(plan.moved.length?'Cab changes are marked below.':'Everyone kept their cab.')
  })
}
run(refresh)
