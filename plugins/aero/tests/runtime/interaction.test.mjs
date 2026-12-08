import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync, writeFileSync, unlinkSync } from 'node:fs'
import { JSDOM } from 'jsdom'
import React, { act } from 'react'

import { build } from 'esbuild'

const dom = new JSDOM('<!doctype html><html><body></body></html>', { url: 'https://aero.invalid/' })
Object.assign(globalThis, { window: dom.window, document: dom.window.document, HTMLElement: dom.window.HTMLElement, IS_REACT_ACT_ENVIRONMENT: true })
const { createRoot } = await import('react-dom/client')
const source = readFileSync(new URL('../../desktop/plugin.js', import.meta.url), 'utf8')
// The same module instance is shared by plugin and test imports. No network or
// host account is involved; only the SDK bridge is replaced with an explicit fake.
const sdk = await import('./sdk.mjs')
const result = await build({ stdin: { contents: source.replaceAll("'@hermes/plugin-sdk'", JSON.stringify(new URL('./sdk.mjs', import.meta.url).pathname)), resolveDir: process.cwd() }, bundle: true, write: false, format: 'esm', platform: 'node', alias:{'@hermes/plugin-sdk':new URL('./sdk.mjs',import.meta.url).pathname}, external: ['react', 'react/jsx-runtime', new URL('./sdk.mjs', import.meta.url).pathname] })
const compiled = new URL('./.compiled-plugin.mjs', import.meta.url)
writeFileSync(compiled, result.outputFiles[0].text)
const { default: plugin, catalog, normalize } = await import(compiled.href)
unlinkSync(compiled)

async function mounted(attrs, options = {}) {
  const stored = options.stored || new Map()
  let render
  const storage = { get: key => stored.get(key), set: (key,value) => stored.set(key,value) }
  const renders = {}
  plugin.register({ storage, register: c => { assert.equal(c.area, sdk.TRANSCRIPT_DIRECTIVE_AREA); renders[c.data.name] = c.data.render } })
  render = renders[options.directive || 'ui']
  const node = document.createElement('div'); document.body.append(node)
  const root = createRoot(node)
  const props = { attrs: options.directive ? attrs : { version: '1', id: 'card', ...attrs }, streaming: false, sessionId: 'owner-chat', ...options.props }
  await act(async () => root.render(render(props)))
  return { node, stored, renders, async update(next) { Object.assign(props,next); await act(async () => root.render(render(props))) }, async close() { await act(async () => root.unmount()); node.remove() } }
}
async function click(node, label) {
  const button = [...node.querySelectorAll('button')].find(b => b.textContent === label)
  assert.ok(button, `missing button ${label}`)
  await act(async () => button.dispatchEvent(new window.MouseEvent('click', { bubbles:true })))
}

test('five kinds render actual DOM, not source strings', async () => {
  for (const [kind,attrs,expected] of [
    ['wizard',{steps:'First|Second'},'First'], ['status',{items:'Hook:siap|Key:blocked'},'blocked'],
    ['trace',{steps:'Input|Evidence'},'Kenapa - 2 node'], ['compare',{left:'A|B',right:'C|D'},'D'],
    ['form',{fields:'Name|Notes'},'Notes'],
  ]) {
    const card = await mounted({kind,...attrs}); assert.ok(card.node.textContent.includes(expected))
    if (kind !== 'wizard') assert.ok(!card.node.textContent.includes('0 /'))
    if (kind === 'form') assert.equal(card.node.querySelectorAll('input').length,2)
    await card.close()
  }
})
test('buttons route to card owner, never focused session', async () => {
  sdk.calls.length = 0
  const card = await mounted({kind:'wizard',title:'Task',steps:'First'})
  await click(card.node,'Bantu'); assert.deepEqual(sdk.calls,[['owner-chat','Bantu: Task - First']])
  await click(card.node,'Sudah'); assert.ok(card.node.textContent.includes('1 / 1'))
  await click(card.node,'Batal'); assert.ok(card.node.textContent.includes('0 / 1'))
  await card.close()
})
test('missing owner, composer refusal and thrown bridge fail closed', async () => {
  sdk.calls.length=0
  for (const owner of [undefined,null,'']) {
    const card=await mounted({steps:'First'}, {props:{sessionId:owner}})
    await click(card.node,'Bantu'); assert.equal(sdk.calls.length,0); assert.ok(card.node.querySelector('[role=alert]')); await card.close()
  }
  const submit=sdk.host.composer.submit
  for (const replacement of [()=>false,()=>{throw Error('unavailable')}]) {
    sdk.host.composer.submit=replacement
    const card=await mounted({steps:'First'}); await click(card.node,'Bantu'); assert.ok(card.node.querySelector('[role=alert]')); await card.close()
  }
  sdk.host.composer.submit=submit
})
test('progress persists by owner/card and follows labels after remount', async () => {
  const stored=new Map()
  const card=await mounted({steps:'First|Second'}, {stored})
  await click(card.node,'Sudah'); assert.ok(card.node.textContent.includes('1 / 2')); await card.close()
  const same=await mounted({steps:'Second|First'},{stored}); assert.ok(same.node.textContent.includes('1 / 2')); assert.equal(same.node.querySelectorAll('button')[3].textContent,'Batal'); await same.close()
  const other=await mounted({steps:'First|Second'},{stored,props:{sessionId:'other-chat'}}); assert.ok(other.node.textContent.includes('0 / 2')); await other.close()
})
test('two mounted instances of one owner/card merge progress instead of overwriting', async () => {
  const stored=new Map()
  const a=await mounted({steps:'First|Second'}, {stored})
  const b=await mounted({steps:'First|Second'}, {stored})
  await click(a.node,'Sudah')
  await act(async()=>[...b.node.querySelectorAll('button')].filter(x=>x.textContent==='Sudah')[1].click())
  const key=JSON.stringify(['aero','1','owner-chat','card'])
  assert.deepEqual([...stored.get(key)].sort(), ['First','Second'])
  await a.close(); await b.close()
})
test('changed card identity does not leak old progress or form state', async () => {
  const card=await mounted({steps:'First|Second'}); await click(card.node,'Sudah')
  await card.update({sessionId:'other-chat'}); assert.ok(card.node.textContent.includes('0 / 2'))
  await card.update({attrs:{version:'1',id:'new',kind:'wizard',steps:'New'}}); assert.ok(card.node.textContent.includes('0 / 1')); await card.close()
})
test('malformed saved state, unsupported version and streaming stay bounded', async () => {
  const key=JSON.stringify(['aero','1','owner-chat','card'])
  for (const saved of [[0,0,999],['First','First','x'],{},null]) {
    const card=await mounted({steps:'First'}, {stored:new Map([[key,saved]])}); assert.ok(!card.node.textContent.includes('2 / 1')); await card.close()
  }
  for (const attrs of [{version:'1evil'},{kind:'unknown'}]) { const card=await mounted(attrs); assert.ok(card.node.textContent.includes('tidak didukung')); assert.equal(card.node.querySelectorAll('button').length,0); await card.close() }
  const live=await mounted({steps:'First'},{props:{streaming:true}}); assert.equal(live.node.querySelectorAll('button').length,0); await live.update({streaming:false}); assert.equal(live.node.querySelectorAll('button').length,2); await live.close()
})
test('untrusted text is text, rows capped, oversized form never truncates silently', async () => {
  const card=await mounted({title:'<img src=x onerror=alert(1)>',steps:Array(20).fill('x'.repeat(1000)).join('|')})
  assert.equal(card.node.querySelectorAll('img,script').length,0); assert.equal(card.node.querySelectorAll('button').length,16); assert.ok(card.node.textContent.length<1000); await card.close()
  sdk.calls.length=0
  const form=await mounted({kind:'form',title:'T',fields:'A|B'})
  const inputs=form.node.querySelectorAll('input')
  const set=Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype,'value').set
  await act(async()=> { set.call(inputs[0],'one'); inputs[0].dispatchEvent(new window.Event('input',{bubbles:true})); set.call(inputs[1],'two'); inputs[1].dispatchEvent(new window.Event('input',{bubbles:true})) })
  await click(form.node,'Kirim'); assert.deepEqual(sdk.calls[0],['owner-chat','T: A=one; B=two'])
  sdk.calls.length=0
  await act(async()=> { for (const input of inputs) { set.call(input,'x'.repeat(160)); input.dispatchEvent(new window.Event('input',{bubbles:true})) } })
  await click(form.node,'Kirim'); assert.equal(sdk.calls.length,0); assert.ok(form.node.querySelector('[role=alert]').textContent.includes('240')); await form.close()
})

async function inputText(input, value) {
  const set = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set
  await act(async () => { set.call(input, value); input.dispatchEvent(new window.Event('input', { bubbles: true })) })
}

test('choice: local selection does not send; explicit submit preserves owner and note', async () => {
  sdk.calls.length = 0
  const card = await mounted({ kind: 'choice', title: 'Belajar', options: 'Diagram|Contoh|Teks', multiple: 'true' })
  assert.equal(card.node.querySelector('button').disabled, true)
  await act(async () => card.node.querySelectorAll('input')[0].click())
  await act(async () => card.node.querySelectorAll('input')[1].click())
  assert.equal(sdk.calls.length, 0)
  await inputText(card.node.querySelector('input[type=text]'), 'Singkat')
  await click(card.node, 'Kirim jawaban')
  assert.deepEqual(sdk.calls, [['owner-chat', 'Jawaban: Belajar - Diagram; Contoh; Catatan: Singkat']])
  await card.update({ sessionId: 'other-owner' })
  assert.equal(card.node.querySelectorAll('input:checked').length, 0)
  assert.equal(card.node.querySelector('input[type=text]').value, '')
  await card.close()
})

test('single-choice cards isolate radio groups; missing owner and overflow refuse sends', async () => {
  sdk.calls.length = 0
  const a = await mounted({ kind: 'choice', title: 'A', options: 'Satu|Dua' })
  const b = await mounted({ kind: 'choice', title: 'B', options: 'Satu|Dua' })
  await act(async () => a.node.querySelector('input').click())
  await act(async () => b.node.querySelector('input').click())
  assert.equal(a.node.querySelector('input').checked, true)
  await act(async () => a.node.querySelectorAll('input')[1].click())
  assert.equal(a.node.querySelectorAll('input:checked').length, 1)
  assert.equal(a.node.querySelectorAll('input')[1].checked, true)
  await a.close(); await b.close()
  const noOwner = await mounted({ kind: 'choice', options: 'Satu|Dua' }, { props: { sessionId: null } })
  await act(async () => noOwner.node.querySelector('input').click())
  assert.equal(noOwner.node.querySelector('button').disabled, true); await noOwner.close()
  const big = await mounted({ kind: 'choice', title: 'T'.repeat(80), options: ['A', 'B', 'C'].map(c => c.repeat(60)).join('|'), multiple: 'true' })
  for (const input of big.node.querySelectorAll('input[type=checkbox]')) await act(async () => input.click())
  await click(big.node, 'Kirim jawaban')
  assert.equal(sdk.calls.length, 0); assert.ok(big.node.querySelector('[role=alert]').textContent.includes('240'))
  await big.close()
})

test('flow exploration and chart focus/table are local, truthful numeric views', async () => {
  sdk.calls.length = 0
  const flow = await mounted({ kind: 'flow', title: 'Permintaan', nodes: 'Model|Validator|Renderer', details: 'Pilih komponen|Periksa data|Gambar UI' })
  assert.ok(flow.node.textContent.includes('Pilih komponen'))
  await click(flow.node, '2. Validator')
  assert.ok(flow.node.textContent.includes('Periksa data'))
  assert.ok(!flow.node.textContent.includes('Pilih komponen'))
  assert.equal(flow.node.querySelector('button[aria-pressed=true]').textContent, '2. Validator')
  await flow.close()
  const chart = await mounted({ kind: 'chart', title: 'Waktu contoh', labels: 'Teks|Visual|Campuran', values: '10|0|5', unit: 'menit', source: 'Contoh ilustratif, bukan pengukuran' })
  assert.ok(chart.node.textContent.includes('10 menit'))
  assert.ok(chart.node.textContent.includes('Contoh ilustratif'))
  await click(chart.node, 'Tabel data')
  assert.equal(chart.node.querySelectorAll('tbody tr').length, 3)
  assert.equal(chart.node.querySelectorAll('tbody td')[1].textContent, '0')
  await click(chart.node, 'Tutup tabel data')
  assert.equal(chart.node.querySelector('table'), null)
  assert.equal(sdk.calls.length, 0)
  await chart.close()
})

test('table kind renders a headered data table locally with bounded data', async () => {
  sdk.calls.length = 0
  const card = await mounted({ kind: 'table', title: 'Laptop', columns: 'Merk|Harga|Sumber', rows: 'Asus;Rp 8 jt;plazait.com|Lenovo;Rp 9 jt;erablue.id' })
  assert.equal(card.node.querySelectorAll('thead th').length, 3)
  assert.equal(card.node.querySelectorAll('tbody tr').length, 2)
  assert.ok(card.node.textContent.includes('plazait.com'))
  assert.equal(sdk.calls.length, 0)
  await card.close()
  for (const attrs of [
    { kind: 'table', columns: 'A|B' },
    { kind: 'table', columns: 'A|B', rows: 'x;y|z' },
    { kind: 'table', columns: 'A', rows: 'x|'.repeat(9) + 'x' },
  ]) {
    const bad = await mounted(attrs)
    assert.ok(bad.node.querySelector('[role=status]'), JSON.stringify(attrs))
    assert.equal(bad.node.querySelector('table'), null)
    await bad.close()
  }
})

test('map kind embeds one keyless Google Maps iframe per place with an open link', async () => {
  sdk.calls.length = 0
  const card = await mounted({ kind: 'map', title: 'Tempat', places: 'Monas;-6.1754;106.8272;Ikon|Kota Tua;-6.1352;106.8133' })
  const frames = [...card.node.querySelectorAll('iframe')]
  assert.equal(frames.length, 2)
  assert.deepEqual(frames.map(f => f.getAttribute('src')), [
    'https://www.google.com/maps?q=-6.1754,106.8272&z=15&output=embed',
    'https://www.google.com/maps?q=-6.1352,106.8133&z=15&output=embed',
  ])
  assert.ok(frames.every(f => f.getAttribute('referrerpolicy') === 'no-referrer' && f.getAttribute('sandbox') && f.getAttribute('title')))
  assert.ok(!frames.some(f => /key=/.test(f.getAttribute('src'))))
  const links = [...card.node.querySelectorAll('a')].filter(x => x.textContent === 'Buka di Google Maps')
  assert.deepEqual(links.map(x => x.getAttribute('href')), [
    'https://www.google.com/maps/search/?api=1&query=-6.1754,106.8272',
    'https://www.google.com/maps/search/?api=1&query=-6.1352,106.8133',
  ])
  assert.equal(card.node.querySelectorAll('img').length, 0)
  // The interactive OSM pan/zoom map is the fallback behind a button, and the button goes back.
  await click(card.node, 'Peta statis')
  assert.equal(card.node.querySelectorAll('iframe').length, 0)
  assert.equal(card.node.querySelectorAll('img').length, 9)
  await click(card.node, 'Peta Google')
  assert.equal(card.node.querySelectorAll('iframe').length, 2)
  await card.close()
})

test('map kind renders renderer-built interactive OSM tiles with labeled pins', async () => {
  sdk.calls.length = 0
  const card = await mounted({ kind: 'map', title: 'Tempat', places: 'Monas;-6.1754;106.8272;Ikon|Kota Tua;-6.1352;106.8133' })
  await click(card.node, 'Peta statis')
  const imgs = [...card.node.querySelectorAll('img')]
  assert.equal(imgs.length, 9)
  assert.ok(imgs.every(i => i.src.startsWith('https://tile.openstreetmap.org/')), imgs.map(i => i.src).join(','))
  assert.ok(card.node.textContent.includes('Monas'))
  assert.ok(card.node.textContent.includes('Kota Tua'))
  assert.ok(card.node.textContent.includes('OpenStreetMap contributors'))
  assert.ok(card.node.textContent.includes('Seret untuk menggeser'))
  assert.equal(sdk.calls.length, 0)
  await card.close()
  for (const attrs of [
    { kind: 'map', places: 'Monas;-6.17' },
    { kind: 'map', places: 'Monas;999;106.82' },
    { kind: 'map', places: 'Monas;abc;106.82' },
    { kind: 'map', places: Array(6).fill('X;-6.1;106.8').join('|') },
    { kind: 'map', places: '' },
  ]) {
    const bad = await mounted(attrs)
    assert.ok(bad.node.querySelector('[role=status]'), JSON.stringify(attrs))
    assert.equal(bad.node.querySelector('img'), null)
    await bad.close()
  }
})

test('data-rich cards reject malformed types, pairings and nonfinite/negative numbers', async () => {
  for (const attrs of [
    { kind: 'choice', options: 'Only' }, { kind: 'choice', options: 'Same|Same' },
    { kind: 'choice', options: 'A|B', multiple: 'yes' },
    { kind: 'flow', nodes: 'A|B', details: 'One' },
    { kind: 'flow', nodes: 'A|B', details: 'x'.repeat(181) + '|Two' },
    ...['NaN', 'Infinity', '-1', '1e4', '1;alert(1)', '', '9999999999'].map(value => ({ kind: 'chart', labels: 'A', values: value })),
    { kind: 'chart', labels: 'A|B', values: '1' },
    { kind: 'choice', options: Array(7).fill('x').join('|') },
  ]) {
    const card = await mounted(attrs)
    assert.ok(card.node.querySelector('[role=status]'), JSON.stringify(attrs))
    assert.equal(card.node.querySelectorAll('button,input').length, 0)
    await card.close()
  }
})

test('published catalog, contract and model examples agree', () => {
  const contract = JSON.parse(readFileSync(new URL('../../docs/directive-contract.json', import.meta.url)))
  const skill = readFileSync(new URL('../../skills/aero/SKILL.md', import.meta.url), 'utf8')
  const directives = readFileSync(new URL('../../docs/DIRECTIVES.md', import.meta.url), 'utf8')
  assert.deepEqual(Object.keys(catalog).sort(), Object.keys(contract.kinds).sort())
  for (const kind of Object.keys(catalog)) assert.ok(skill.includes('| ' + kind + ' |'))
  assert.equal(Object.isFrozen(catalog), true)
  // One validated example per kind lives in DIRECTIVES.md (the slim skill keeps
  // only the selection table; the examples moved with the limit tables).
  for (const kind of ['choice', 'flow', 'chart', 'interview', 'quiz', 'table', 'map']) {
    const line = directives.split('\n').find(s => s.startsWith('::ui{') && s.includes('kind="' + kind + '"'))
    assert.ok(line, kind)
    const attrs = Object.fromEntries([...line.matchAll(/(\w+)="([^"]*)"/g)].map(m => [m[1], m[2]]))
    assert.equal(normalize(attrs).error, undefined)
    assert.ok(line.slice(5, -1).length <= 2048)
  }
})

test('fractional and zero charts have truthful bar scales and local state resets', async () => {
  for (const [values, widths] of [['0.2|0.4', ['50%', '100%']], ['0|0', ['0%', '0%']]]) {
    const card = await mounted({ kind: 'chart', labels: 'A|B', values })
    assert.deepEqual([...card.node.querySelectorAll('[aria-hidden=true]>span')].map(n => n.style.width), widths)
    await click(card.node, 'Tabel data')
    await card.update({ sessionId: 'other' })
    assert.equal(card.node.querySelector('table'), null)
    await card.close()
  }
  const flow = await mounted({ kind: 'flow', nodes: 'A|B', details: 'First|Second' })
  await click(flow.node, '2. B')
  await flow.update({ attrs: { version: '1', id: 'other', kind: 'flow', nodes: 'C|D', details: 'Third|Fourth' } })
  assert.equal(flow.node.querySelector('[aria-pressed=true]').textContent, '1. C')
  await flow.close()
})

const interviewAttrs = { kind: 'interview', title: 'Review', groups: 'Scope|Trigger', g1_options: 'Verify::Status only|Merge::After approval', g2_options: 'Webhook::On change|Manual', submit: 'Save decision' }
async function pickRadio(node, group, index) {
  const input = node.querySelectorAll(`input[name$="-${group}"]`)[index]
  assert.ok(input, `missing radio ${group}/${index}`)
  await act(async () => input.dispatchEvent(new window.MouseEvent('click', { bubbles: true })))
}
test('interview needs every group, then sends one owner-routed answer', async () => {
  sdk.calls.length = 0
  const card = await mounted(interviewAttrs)
  const save = () => [...card.node.querySelectorAll('button')].find(b => b.textContent === 'Save decision')
  assert.equal(save().disabled, true)
  await pickRadio(card.node, 0, 1)
  assert.equal(save().disabled, true)
  await pickRadio(card.node, 1, 0)
  assert.equal(save().disabled, false)
  await click(card.node, 'Save decision')
  assert.deepEqual(sdk.calls, [['owner-chat', 'Jawaban: Review - Scope: Merge; Trigger: Webhook']])
  await card.close()
  const orphan = await mounted(interviewAttrs, { props: { sessionId: '' } })
  assert.equal([...orphan.node.querySelectorAll('button')].find(b => b.textContent === 'Save decision').disabled, true)
  await orphan.close()
})
test('interview and quiz reject malformed or oversized data without rendering it', async () => {
  for (const attrs of [
    { ...interviewAttrs, groups: 'A|B|C|D|E' },
    { ...interviewAttrs, g1_options: 'Only one' },
    { ...interviewAttrs, g2_options: 'Same|Same' },
    { ...interviewAttrs, g1_options: 'X::' + 'y'.repeat(181) + '|Other' },
    { kind: 'quiz', questions: 'Q', q1_options: 'A|B', q1_answer: 'C' },
    { kind: 'quiz', questions: 'Q', q1_options: 'A|B' },
    { kind: 'quiz', questions: 'Q', q1_options: 'A|A', q1_answer: 'A' },
    { kind: 'quiz', questions: 'Q1|Q2|Q3|Q4|Q5|Q6', q1_options: 'A|B', q1_answer: 'A' },
  ]) assert.ok(normalize(attrs).error, JSON.stringify(attrs).slice(0, 60))
  const card = await mounted({ ...interviewAttrs, g1_options: '<img src=x onerror=alert(1)>::<b>x</b>|Other' })
  assert.equal(card.node.querySelector('img,b'), null)
  assert.ok(card.node.textContent.includes('<img src=x'))
  await card.close()
})
test('quiz marks correct and wrong, gates Next, scores locally and never messages the chat', async () => {
  sdk.calls.length = 0
  const card = await mounted({ kind: 'quiz', title: 'Quiz', questions: 'First?|Second?', q1_options: 'A1|B1|C1', q1_answer: 'B', q1_explain: 'Because B.', q2_options: 'A2|B2', q2_answer: 'A' })
  const next = () => [...card.node.querySelectorAll('.aero-quiz-next')][0]
  assert.equal(next().disabled, true)
  assert.ok(card.node.textContent.includes('Soal 1 dari 2'))
  await click(card.node, 'AA1')
  const states = [...card.node.querySelectorAll('.aero-quiz-opt')].map(b => b.dataset.state)
  assert.deepEqual(states, ['wrong', 'correct', 'idle'])
  assert.ok(card.node.textContent.includes('Because B.'))
  assert.equal(next().disabled, false)
  await act(async () => next().dispatchEvent(new window.MouseEvent('click', { bubbles: true })))
  await click(card.node, 'AA2')
  await act(async () => next().dispatchEvent(new window.MouseEvent('click', { bubbles: true })))
  assert.ok(card.node.textContent.includes('Skor 1 dari 2'))
  assert.deepEqual(sdk.calls, [])
  await card.close()
})

test('visual card separates image viewer, product detail and labeled source button', async () => {
  const { product, attrsOf } = await import('./photo-fixtures.mjs')
  if (!window.HTMLDialogElement.prototype.showModal) {
    window.HTMLDialogElement.prototype.showModal = function () { this.setAttribute('open', '') }
    window.HTMLDialogElement.prototype.close = function () { this.removeAttribute('open') }
  }
  const card = await mounted(attrsOf(product), { directive: 'visualcard' })
  assert.ok(!card.node.querySelector('button.vc-image img'), 'image must not load before the viewer opts in')
  assert.ok(card.node.querySelector('button.vc-load').textContent.startsWith('Muat gambar dari '))
  await act(async () => card.node.querySelector('button.vc-load').dispatchEvent(new window.MouseEvent('click', { bubbles: true })))
  const img = card.node.querySelector('button.vc-image')
  const title = card.node.querySelector('button.vc-title')
  assert.equal(img.getAttribute('aria-label'), 'Perbesar gambar ' + product.title)
  assert.equal(title.getAttribute('aria-label'), 'Detail ' + product.title)
  const link = card.node.querySelector('a.vc-source.vc-button')
  assert.equal(link.textContent, 'Lihat produk')
  assert.equal(link.getAttribute('href'), product.source)
  assert.equal(link.getAttribute('rel'), 'noopener noreferrer')
  assert.equal(link.getAttribute('target'), '_blank')
  const viewer = card.node.querySelector('dialog.vc-viewer')
  const detail = card.node.querySelector('dialog.vc-detail')
  assert.ok(viewer && detail)
  // Image click opens only the viewer; title click opens only the detail; body text click opens detail.
  await act(async () => img.dispatchEvent(new window.MouseEvent('click', { bubbles: true })))
  assert.ok(viewer.hasAttribute('open')); assert.ok(!detail.hasAttribute('open'))
  await act(async () => viewer.close())
  await act(async () => title.dispatchEvent(new window.MouseEvent('click', { bubbles: true })))
  assert.ok(detail.hasAttribute('open')); assert.ok(!viewer.hasAttribute('open'))
  await act(async () => detail.close())
  await act(async () => card.node.querySelector('.vc-summary').dispatchEvent(new window.MouseEvent('click', { bubbles: true })))
  assert.ok(detail.hasAttribute('open')); assert.ok(!viewer.hasAttribute('open'))
  await act(async () => detail.close())
  await card.close()
  const place = await mounted(attrsOf({ ...product, kind: 'place' }), { directive: 'visualcard' })
  assert.equal(place.node.querySelector('a.vc-source.vc-button').textContent, 'Buka sumber')
  await place.close()
})

test('two interview cards in one transcript use distinct radio groups', async () => {
  const a = await mounted(interviewAttrs)
  const b = await mounted(interviewAttrs)
  const names = card => new Set([...card.node.querySelectorAll('input[type=radio]')].map(i => i.name))
  for (const n of names(a)) assert.ok(!names(b).has(n), 'radio name shared across cards: ' + n)
  await a.close(); await b.close()
})

test('map places with a missing coordinate are rejected, not read as 0', () => {
  for (const places of ['Monas;;106.8', 'Monas;-6.17;', 'Monas;;']) assert.ok(normalize({ kind: 'map', places }).error, places)
  assert.equal(normalize({ kind: 'map', places: 'Monas;-6.17;106.8' }).error, undefined)
})

test('closing one visual-card dialog keeps the other dialog state', async () => {
  const { product, attrsOf } = await import('./photo-fixtures.mjs')
  if (!window.HTMLDialogElement.prototype.showModal) {
    window.HTMLDialogElement.prototype.showModal = function () { this.setAttribute('open', '') }
    window.HTMLDialogElement.prototype.close = function () { this.removeAttribute('open') }
  }
  const card = await mounted(attrsOf(product), { directive: 'visualcard' })
  await act(async () => card.node.querySelector('button.vc-load').dispatchEvent(new window.MouseEvent('click', { bubbles: true })))
  const viewer = card.node.querySelector('dialog.vc-viewer')
  const detail = card.node.querySelector('dialog.vc-detail')
  await act(async () => card.node.querySelector('button.vc-image').dispatchEvent(new window.MouseEvent('click', { bubbles: true })))
  await act(async () => card.node.querySelector('button.vc-title').dispatchEvent(new window.MouseEvent('click', { bubbles: true })))
  assert.ok(viewer.hasAttribute('open') && detail.hasAttribute('open'))
  assert.ok(detail.querySelector('.vc-detail-body'))
  // Closing the viewer must not reset the still-open detail dialog.
  await act(async () => { viewer.removeAttribute('open'); viewer.dispatchEvent(new window.Event('close')) })
  assert.ok(detail.hasAttribute('open'))
  assert.ok(detail.querySelector('.vc-detail-body'))
  // Closing the detail then clears it.
  await act(async () => { detail.removeAttribute('open'); detail.dispatchEvent(new window.Event('close')) })
  assert.ok(!detail.querySelector('.vc-detail-body'))
  await card.close()
})

test('overlong wizard ids do not truncate into a shared progress key', async () => {
  const stored=new Map(), prefix='x'.repeat(60)
  const a=await mounted({id:prefix+'A',steps:'First|Second'},{stored}); await click(a.node,'Sudah'); assert.ok(a.node.textContent.includes('1 / 2')); await a.close()
  const b=await mounted({id:prefix+'B',steps:'First|Second'},{stored}); assert.ok(b.node.textContent.includes('0 / 2')); await b.close()
})

test('map pin labels include the optional place note', async () => {
  const card=await mounted({kind:'map',title:'Peta',places:'Monas;-6.17;106.82;Landmark'}); assert.ok(card.node.textContent.includes('Monas - Landmark')); await card.close()
})

test('double click on a submit sends one message, not two', async () => {
  sdk.calls.length = 0
  const card = await mounted({ kind: 'choice', title: 'Ganda', options: 'Satu|Dua' })
  await act(async () => card.node.querySelectorAll('input')[0].click())
  await click(card.node, 'Kirim jawaban')
  assert.ok(card.node.textContent.includes('Terkirim'))
  assert.equal(sdk.calls.length, 1)
  assert.deepEqual(sdk.calls, [['owner-chat', 'Jawaban: Ganda - Satu']])
  await card.close()
})

test('after sending, changing the option offers a new send and the same option stays sent', async () => {
  sdk.calls.length = 0
  const card = await mounted({ kind: 'choice', title: 'Ubah', options: 'Satu|Dua' })
  await act(async () => card.node.querySelectorAll('input')[0].click())
  await click(card.node, 'Kirim jawaban')
  const btn = () => [...card.node.querySelectorAll('button')].find(b => b.textContent.startsWith('Terkirim') || b.textContent.startsWith('Kirim'))
  assert.ok(btn().disabled)
  await act(async () => card.node.querySelectorAll('input')[1].click())
  assert.equal(btn().textContent, 'Kirim pilihan baru')
  assert.ok(!btn().disabled)
  await click(card.node, 'Kirim pilihan baru')
  assert.deepEqual(sdk.calls, [['owner-chat', 'Jawaban: Ubah - Satu'], ['owner-chat', 'Jawaban: Ubah - Dua']])
  await card.close()
})

test('a rejected submit is not remembered: the same prompt retried reaches the host and errors again', async () => {
  const submit = sdk.host.composer.submit
  const seen = []
  try {
    sdk.host.composer.submit = (...args) => { seen.push(args); return false }
    const card = await mounted({ steps: 'Retry me' })
    await click(card.node, 'Bantu'); assert.ok(card.node.querySelector('[role=alert]'))
    await click(card.node, 'Bantu'); assert.equal(seen.length, 2)
    sdk.host.composer.submit = (...args) => { seen.push(args); return true }
    await click(card.node, 'Bantu'); assert.equal(seen.length, 3)
    assert.equal(card.node.querySelector('[role=alert]'), null)
    await card.close()
  } finally { sdk.host.composer.submit = submit }
})
test('credential-like form fields are refused instead of rendered as inputs', async () => {
  for (const fields of ['Nama|Password', 'API key|Nama', 'Kata sandi', 'PIN|Nama', 'Token akses']) {
    const card = await mounted({ kind: 'form', title: 'Akun', fields })
    assert.equal(card.node.querySelectorAll('input').length, 0, fields)
    assert.ok(card.node.textContent.includes('rahasia'), fields)
    await card.close()
  }
  const ok = await mounted({ kind: 'form', title: 'Profil', fields: 'Nama|Catatan' })
  assert.equal(ok.node.querySelectorAll('input').length, 2)
  await ok.close()
})

test('empty pipe entries in table rows and map places are rejected, not dropped', async () => {
  for (const attrs of [
    { kind: 'table', title: 'T', columns: 'A|B', rows: '1;2||3;4' },
    { kind: 'table', title: 'T', columns: 'A|B', rows: '1;2|' },
    { kind: 'map', title: 'M', places: 'A;-6.1;106.8||B;-6.2;106.9' },
    { kind: 'map', title: 'M', places: 'A;-6.1;106.8|' },
  ]) {
    const card = await mounted(attrs)
    assert.ok(card.node.querySelector('[role=status]'), JSON.stringify(attrs))
    assert.equal(card.node.querySelector('table,img'), null)
    await card.close()
  }
})

test('duplicate wizard step labels restore the step the user completed', async () => {
  const stored = new Map()
  const card = await mounted({ steps: 'Same|Same|Other' }, { stored })
  const second = [...card.node.querySelectorAll('button')].filter(b => b.textContent === 'Sudah')[1]
  await act(async () => second.dispatchEvent(new window.MouseEvent('click', { bubbles: true })))
  assert.ok(card.node.textContent.includes('1 / 3')); await card.close()
  const again = await mounted({ steps: 'Same|Same|Other' }, { stored })
  assert.ok(again.node.textContent.includes('1 / 3'))
  const labels = [...again.node.querySelectorAll('button')].map(b => b.textContent).filter(t => t === 'Sudah' || t === 'Batal')
  assert.deepEqual(labels, ['Sudah', 'Batal', 'Sudah'])
  await again.close()
})

test('map frames every pin inside the tile grid and across the antimeridian', async () => {
  const pinsOf = node => [...node.querySelectorAll('div[style*="translate(-50%"]')].map(d => [parseFloat(d.style.left), parseFloat(d.style.top)])
  const wide = await mounted({ kind: 'map', title: 'M', places: 'Jakarta;-6.2;106.8|Surabaya;-7.25;112.7' })
  await click(wide.node, 'Peta statis')
  const pins = pinsOf(wide.node)
  assert.equal(pins.length, 2)
  assert.ok(pins.every(([l, t]) => l > 2 && l < 98 && t > 6 && t < 94), JSON.stringify(pins))
  await wide.close()
  const dl = await mounted({ kind: 'map', title: 'M', places: 'Timur;-17;179.5|Barat;-17;-179.5' })
  await click(dl.node, 'Peta statis')
  const tiles = [...dl.node.querySelectorAll('img')].map(i => i.src.match(/\/(\d+)\/(\d+)\/(\d+)\.png$/).slice(1).map(Number))
  const z = tiles[0][0], xs = new Set(tiles.map(x => x[1]))
  assert.ok(xs.has(0) && xs.has(2 ** z - 1), `z=${z} xs=${[...xs]}`)
  const dpins = pinsOf(dl.node)
  assert.ok(dpins.every(([l, t]) => l > 2 && l < 98 && t > 6 && t < 94), JSON.stringify(dpins))
  await dl.close()
})

const mapPinsOf = node => [...node.querySelectorAll('div[style*="translate(-50%"]')].map(d => [parseFloat(d.style.left), parseFloat(d.style.top)])
const mapZoomsOf = node => [...node.querySelectorAll('img')].map(i => Number(i.src.match(/\/(\d+)\/(\d+)\/(\d+)\.png$/)?.[1]))
const mapSrcsOf = node => [...node.querySelectorAll('img')].map(i => i.src)
// Grid = first ancestor of a tile that also contains a pin (a fractional-offset tile layer sits between them).
const mapGridOf = node => { let el = node.querySelector('img')?.parentElement; while (el && !el.querySelector('div[style*="translate(-50%"]')) el = el.parentElement; return el }
const stubMapRect = grid => { grid.getBoundingClientRect = () => ({ width: 300, height: 300, top: 0, left: 0, right: 300, bottom: 300, x: 0, y: 0, toJSON: () => ({}) }) }
const pointerAt = (type, id, x, y) => { const e = new window.MouseEvent(type, { bubbles: true, cancelable: true, clientX: x, clientY: y }); try { Object.defineProperty(e, 'pointerId', { value: id }) } catch { e.pointerId = id } return e }
const mapMercY = (lat, scale) => { const r = lat * Math.PI / 180; return (1 - Math.log(Math.tan(r) + 1 / Math.cos(r)) / Math.PI) / 2 * scale }
// The tile visually under the first pin must be that pin's own tile: derive its row/col from the pin's
// viewport position plus the tile layer's fractional offset, then compare against the rendered src.
function assertPinOnMatchingTile(node, lon, lat) {
  const imgs = [...node.querySelectorAll('img')], layer = imgs[0].parentElement
  const tyOf = i => Number(i.src.match(/\/(\d+)\/(\d+)\/(\d+)\.png$/)?.[3])
  const rowBreak = imgs.findIndex(i => tyOf(i) !== tyOf(imgs[0])), cols = rowBreak > 0 ? rowBreak : 3
  const offX = -(parseFloat(layer.style.left) || 0) / 100 * 3, offY = -(parseFloat(layer.style.top) || 0) / 100 * 3
  const [l, t] = mapPinsOf(node)[0]
  const col = Math.floor(l / 100 * 3 + offX + 1e-9), row = Math.floor(t / 100 * 3 + offY + 1e-9)
  const tile = imgs[row * cols + col]
  assert.ok(tile, `no rendered tile at row ${row} col ${col} (cols ${cols}, ${imgs.length} tiles, offsets ${offX},${offY})`)
  const m = tile.src.match(/\/(\d+)\/(\d+)\/(\d+)\.png$/), z = Number(m[1]), sc = 2 ** z
  const expTx = ((Math.floor((lon + 180) / 360 * sc) % sc) + sc) % sc
  const expTy = Math.min(Math.max(Math.floor(mapMercY(lat, sc)), 0), sc - 1)
  assert.deepEqual([Number(m[2]), Number(m[3])], [expTx, expTy], `pin tile mismatch at z=${z} row=${row} col=${col} pin=(${l},${t})`)
}

test('map drag pans: pointer drag moves pin and tiles', async () => {
  const card = await mounted({ kind: 'map', title: 'M', places: 'Monas;-6.1754;106.8272' })
  await click(card.node, 'Peta statis')
  const grid = mapGridOf(card.node)
  assert.ok(grid, 'missing map grid')
  grid.getBoundingClientRect = () => ({ width: 300, height: 300, top: 0, left: 0, right: 300, bottom: 300, x: 0, y: 0, toJSON: () => ({}) })
  const before = mapPinsOf(card.node)[0]
  const srcsBefore = mapSrcsOf(card.node)
  await act(async () => grid.dispatchEvent(new window.MouseEvent('pointerdown', { bubbles: true, clientX: 150, clientY: 150 })))
  await act(async () => grid.dispatchEvent(new window.MouseEvent('pointermove', { bubbles: true, clientX: 300, clientY: 150 })))
  await act(async () => grid.dispatchEvent(new window.MouseEvent('pointerup', { bubbles: true, clientX: 300, clientY: 150 })))
  const after = mapPinsOf(card.node)[0]
  // Drag right 150px over a 300px / 3-tile viewport: origin falls 1.5 tiles, pin moves right ~50pp.
  assert.ok(after[0] > before[0] + 40 && after[0] < before[0] + 60, `pin left ${before[0]} -> ${after[0]}`)
  assert.notDeepEqual(mapSrcsOf(card.node), srcsBefore)
  await card.close()
})

test('map zoom buttons clamp to 0..18', async () => {
  const card = await mounted({ kind: 'map', title: 'M', places: 'Monas;-6.1754;106.8272' })
  await click(card.node, 'Peta statis')
  const wheelZoom = Math.max(...mapZoomsOf(card.node))
  const grid = mapGridOf(card.node)
  await act(async () => grid.dispatchEvent(new window.WheelEvent('wheel', { bubbles: true, cancelable: true, deltaY: -100 })))
  assert.equal(Math.max(...mapZoomsOf(card.node)), wheelZoom + 1)
  for (let i = 0; i < 25; i++) await click(card.node, '+')
  const zoomsIn = mapZoomsOf(card.node)
  assert.ok(zoomsIn.length && Math.max(...zoomsIn) === 18, `zooms ${zoomsIn}`)
  for (let i = 0; i < 25; i++) await click(card.node, '\u2212')
  const zoomsOut = mapZoomsOf(card.node)
  assert.ok(zoomsOut.length && Math.max(...zoomsOut) === 0, `zooms ${zoomsOut}`)
  await card.close()
})

test('map pins spread wider on zoom-in', async () => {
  const card = await mounted({ kind: 'map', title: 'M', places: 'Jakarta;-6.2;106.8|Surabaya;-7.25;112.7' })
  await click(card.node, 'Peta statis')
  const spread = () => { const p = mapPinsOf(card.node); return Math.abs(p[0][0] - p[1][0]) }
  const before = spread()
  await click(card.node, '+')
  assert.ok(spread() > before * 1.5, `spread ${before} -> ${spread()}`)
  await card.close()
})

test('map home button and identity change reset view to initial fit', async () => {
  const card = await mounted({ kind: 'map', title: 'M', places: 'Jakarta;-6.2;106.8|Surabaya;-7.25;112.7' })
  await click(card.node, 'Peta statis')
  const initialSrcs = mapSrcsOf(card.node)
  const initialPins = mapPinsOf(card.node)
  await click(card.node, '+')
  await click(card.node, '\u2302')
  assert.deepEqual(mapSrcsOf(card.node), initialSrcs)
  assert.deepEqual(mapPinsOf(card.node), initialPins)
  await click(card.node, '+')
  await card.update({ sessionId: 'other' })
  await click(card.node, 'Peta statis')
  assert.deepEqual(mapSrcsOf(card.node), initialSrcs)
  assert.deepEqual(mapPinsOf(card.node), initialPins)
  await card.close()
})

test('map fractional pan keeps the pin on its own tile', async () => {
  const card = await mounted({ kind: 'map', title: 'M', places: 'Monas;-6.1754;106.8272' })
  await click(card.node, 'Peta statis')
  const grid = mapGridOf(card.node); stubMapRect(grid)
  const before = mapPinsOf(card.node)[0]
  await act(async () => grid.dispatchEvent(pointerAt('pointerdown', 1, 150, 150)))
  await act(async () => grid.dispatchEvent(pointerAt('pointermove', 1, 160, 150)))
  await act(async () => grid.dispatchEvent(pointerAt('pointerup', 1, 160, 150)))
  const after = mapPinsOf(card.node)[0]
  // 10px on a 300px / 3-tile viewport is a tenth of a tile: origin fraction is .9, pin moves ~3.3pp.
  assert.ok(Math.abs(after[0] - before[0] - 10 / 3) < 1, `pin left ${before[0]} -> ${after[0]}`)
  assertPinOnMatchingTile(card.node, 106.8272, -6.1754)
  assert.equal(card.node.querySelectorAll('img').length, 12, 'fractional pan renders an extra tile column')
  await card.close()
})

test('map zoom-in keeps the pin on its own tile', async () => {
  const card = await mounted({ kind: 'map', title: 'M', places: 'Monas;-6.1754;106.8272' })
  await click(card.node, 'Peta statis')
  await click(card.node, '+')
  assertPinOnMatchingTile(card.node, 106.8272, -6.1754)
  await card.close()
})

test('map at zoom 2 does not teleport pins on zoom-out or pan', async () => {
  // 90 degrees apart auto-fits zoom 2; zooming out wraps the origin by a whole world in the old code.
  const card = await mounted({ kind: 'map', title: 'M', places: 'A;0;0|B;0;90' })
  await click(card.node, 'Peta statis')
  const grid = mapGridOf(card.node); stubMapRect(grid)
  const before = mapPinsOf(card.node)
  await click(card.node, '\u2212')
  const zoomed = mapPinsOf(card.node)
  // Zoom around the viewport centre: each pin's offset from centre halves, nothing else may move.
  // (Top is excluded: oy clamps at low zoom, so it does not centre-scale; the pan below keeps it fixed.)
  zoomed.forEach(([l], i) => {
    assert.ok(Math.abs(l - (50 + (before[i][0] - 50) / 2)) < 1, `pin ${i} left ${before[i][0]} -> ${l}`)
  })
  await act(async () => grid.dispatchEvent(pointerAt('pointerdown', 1, 150, 150)))
  await act(async () => grid.dispatchEvent(pointerAt('pointermove', 1, 180, 150)))
  await act(async () => grid.dispatchEvent(pointerAt('pointerup', 1, 180, 150)))
  const after = mapPinsOf(card.node)
  after.forEach(([l, t], i) => {
    assert.ok(Math.abs(l - zoomed[i][0] - 10) < 1, `pin ${i} left after pan ${zoomed[i][0]} -> ${l}`)
    assert.ok(Math.abs(t - zoomed[i][1]) < 1, `pin ${i} top after pan ${zoomed[i][1]} -> ${t}`)
  })
  await card.close()
})

test('map wheel accumulates deltaY and does not trap page scroll at the zoom clamp', async () => {
  const card = await mounted({ kind: 'map', title: 'M', places: 'Monas;-6.1754;106.8272' })
  await click(card.node, 'Peta statis')
  const grid = mapGridOf(card.node)
  const z0 = Math.max(...mapZoomsOf(card.node))
  const small = new window.WheelEvent('wheel', { bubbles: true, cancelable: true, deltaY: -20 })
  await act(async () => grid.dispatchEvent(small))
  assert.equal(small.defaultPrevented, false, 'sub-threshold wheel must not preventDefault')
  assert.equal(Math.max(...mapZoomsOf(card.node)), z0)
  const step = new window.WheelEvent('wheel', { bubbles: true, cancelable: true, deltaY: -40 })
  await act(async () => grid.dispatchEvent(step))
  assert.equal(step.defaultPrevented, true, 'wheel that steps zoom must preventDefault')
  assert.equal(Math.max(...mapZoomsOf(card.node)), z0 + 1)
  await card.close()
  const clamped = await mounted({ kind: 'map', title: 'M', places: 'Monas;-6.1754;106.8272' })
  await click(clamped.node, 'Peta statis')
  const grid2 = mapGridOf(clamped.node)
  for (let i = 0; i < 25; i++) await click(clamped.node, '+')
  assert.equal(Math.max(...mapZoomsOf(clamped.node)), 18)
  const up = new window.WheelEvent('wheel', { bubbles: true, cancelable: true, deltaY: -100 })
  await act(async () => grid2.dispatchEvent(up))
  assert.equal(up.defaultPrevented, false, 'wheel up at zoom 18 must allow page scroll')
  assert.equal(Math.max(...mapZoomsOf(clamped.node)), 18)
  const down = new window.WheelEvent('wheel', { bubbles: true, cancelable: true, deltaY: 100 })
  await act(async () => grid2.dispatchEvent(down))
  assert.equal(down.defaultPrevented, true, 'wheel down at zoom 18 must still zoom out')
  assert.equal(Math.max(...mapZoomsOf(clamped.node)), 17)
  await clamped.close()
})

test('map drag tracks only the active pointer', async () => {
  const card = await mounted({ kind: 'map', title: 'M', places: 'Monas;-6.1754;106.8272' })
  await click(card.node, 'Peta statis')
  const grid = mapGridOf(card.node); stubMapRect(grid)
  const before = mapPinsOf(card.node)[0]
  const near = (pin, expected, label) => assert.ok(Math.abs(pin[0] - expected) < 2, `${label}: pin left ${before[0]} -> ${pin[0]}, expected ~${expected}`)
  await act(async () => grid.dispatchEvent(pointerAt('pointerdown', 7, 150, 150)))
  await act(async () => grid.dispatchEvent(pointerAt('pointerdown', 9, 150, 150)))
  await act(async () => grid.dispatchEvent(pointerAt('pointermove', 9, 300, 150)))
  near(mapPinsOf(card.node)[0], before[0], 'second pointer move must not pan')
  await act(async () => grid.dispatchEvent(pointerAt('pointermove', 7, 300, 150)))
  near(mapPinsOf(card.node)[0], before[0] + 50, 'active pointer move pans')
  await act(async () => grid.dispatchEvent(pointerAt('pointerup', 9, 300, 150)))
  await act(async () => grid.dispatchEvent(pointerAt('pointermove', 7, 150, 150)))
  near(mapPinsOf(card.node)[0], before[0], 'second pointer up must not end the drag')
  await act(async () => grid.dispatchEvent(pointerAt('pointerup', 7, 150, 150)))
  await act(async () => grid.dispatchEvent(pointerAt('pointermove', 7, 300, 150)))
  near(mapPinsOf(card.node)[0], before[0], 'move after release must not pan')
  await card.close()
})

test('stale close event does not clear a reopened viewer; a session change during open closes it', async () => {
  const { product, attrsOf } = await import('./photo-fixtures.mjs')
  if (!window.HTMLDialogElement.prototype.showModal) {
    window.HTMLDialogElement.prototype.showModal = function () { this.setAttribute('open', '') }
    window.HTMLDialogElement.prototype.close = function () { this.removeAttribute('open') }
  }
  const atom = sdk.host.state.activeSessionId
  const card = await mounted(attrsOf(product), { directive: 'visualcard' })
  await act(async () => card.node.querySelector('button.vc-load').dispatchEvent(new window.MouseEvent('click', { bubbles: true })))
  const viewer = card.node.querySelector('dialog.vc-viewer'), image = card.node.querySelector('button.vc-image')
  const open = () => act(async () => image.dispatchEvent(new window.MouseEvent('click', { bubbles: true })))
  await open()
  viewer.removeAttribute('open'); await open()
  assert.ok(viewer.hasAttribute('open'))
  await act(async () => viewer.dispatchEvent(new window.Event('close')))
  assert.ok(viewer.hasAttribute('open'))
  assert.ok(viewer.querySelector('img.vc-large').getAttribute('src'))
  await act(async () => viewer.removeAttribute('open')); await act(async () => viewer.dispatchEvent(new window.Event('close')))
  // The session changes after the click handler captured its snapshot but before the effect subscribes.
  const realShow = viewer.showModal
  viewer.showModal = function () { atom.set('other-chat'); realShow.call(this) }
  await open()
  atom.set('owner-chat')
  assert.ok(!viewer.hasAttribute('open'))
  await card.close()
})

test('same prompt from two different cards is not swallowed as a double click', async () => {
  sdk.calls.length = 0
  const a = await mounted({ id: 'a', kind: 'choice', title: 'Sama', options: 'Satu|Dua' })
  const b = await mounted({ id: 'b', kind: 'choice', title: 'Sama', options: 'Satu|Dua' })
  for (const c of [a, b]) { await act(async () => c.node.querySelectorAll('input')[0].click()); await click(c.node, 'Kirim jawaban') }
  assert.equal(sdk.calls.length, 2)
  await a.close(); await b.close()
})

test('disabled send button does not offer a new send when the selection is empty', async () => {
  sdk.calls.length = 0
  const card = await mounted({ kind: 'choice', title: 'Kosong', options: 'Satu|Dua' })
  await act(async () => card.node.querySelectorAll('input')[0].click())
  await click(card.node, 'Kirim jawaban')
  await act(async () => card.node.querySelectorAll('input')[0].click())
  const btn = [...card.node.querySelectorAll('button')].find(b => /^(Terkirim|Kirim)/.test(b.textContent))
  assert.ok(btn.disabled)
  assert.notEqual(btn.textContent, 'Kirim pilihan baru')
  await card.close()
})
