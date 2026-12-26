// SPDX-License-Identifier: GPL-2.0-or-later
import { h, fill, icon, phone, keep, home, screen, tabs, sheet, confirm, toast, ib, button, card, row, toggle, field, input, progress, size, empty } from './kit/kit.js'

let items = [], pcs = [], set = {}, tab = 'Downloads', settled = false
const time = s => s < 60 ? 'less than a minute' : s < 3600 ? `${Math.round(s / 60)} min` : s < 86400 ? `${Math.floor(s / 3600)} h ${Math.round(s % 3600 / 60)} min` : 'more than a day'
const count = (n, one) => `${n} ${one}${n === 1 ? '' : 's'}`
const kind = n => /\.(mp4|mkv|avi|mov|webm|m4v)$/i.test(n) ? 'movie' : /\.(mp3|flac|m4a|ogg|opus|wav)$/i.test(n) ? 'music_note' : /\.(png|jpe?g|webp|gif|heic)$/i.test(n) ? 'image' : /\.(zip|7z|rar|gz|xz|iso|zst)$/i.test(n) ? 'archive' : 'description'
const sign = t => (t.files || t.f) > 1 ? 'folder' : kind(t.name || t.n)

// ---- getting something ----------------------------------------------------------------------

let asking = null
async function look(args, of = 'look') {
  let v
  const wait = sheet('Looking', h('div', 'Finding out what this is…'), progress(null))
  try { v = await phone.call(of, args) } catch (e) { wait.close(); throw e }
  wait.close()
  if (v.have) { show('Downloads'); return toast('You already have this one.') }
  ask(v)
}
function ask(v) {
  let gone = false
  const box = h('div.gap')
  const s = sheet(null, box)
  asking = s
  s.done.then(() => { gone = true; asking = null; phone.call('forget', { id: v.id }) })
  const draw = () => fill(box,
    h('div.what', h('span.badge', icon(v.known ? sign(v) : 'link')), h('div', h('div.title.two', v.name || 'Something shared'), h('div.dim', v.known ? `${size(v.size)} · ${count(v.files, 'file')}` : v.peers ? 'Getting the details…' : 'Looking for someone who has it…'))),
    !v.known && progress(null),
    v.known && !v.fits && h('div.warn', `It needs ${size(v.size)}, but the phone only has ${size(v.free)} free.`),
    !v.known && h('div.dim', 'Nobody has it open right now? You can still press Download. It starts by itself as soon as someone does.'),
    button('Download', async () => { gone = true; await phone.call('download', { id: v.id }); s.close(); show('Downloads') }, { kind: 'wide', icon: 'download', disabled: v.known && !v.fits }))
  draw()
  ;(async () => {
    while (!gone && !v.known) {
      await new Promise(r => setTimeout(r, 1000))
      const n = !gone && await phone.call('looked', { id: v.id })
      if (n && !gone) { v = n; draw() }
    }
  })()
}
function add() {
  const link = input('', () => 0, { placeholder: 'magnet:?…', autocapitalize: 'none', autocomplete: 'off', spellcheck: false, onkeydown: e => { if (e.key === 'Enter') go() } })
  const go = () => { const text = link.value; s.close(); return look({ text }) }
  const s = sheet('Add a download', field('Paste the link you were sent', link),
    h('div.buttons', button('Paste', async () => { link.value = (await phone.paste()).trim(); if (/magnet:/i.test(link.value)) go(); else toast('Copy an MC Share link first.') }, { kind: 'tonal', icon: 'content_paste' }), button('Next', go)),
    button('Open a .torrent file', async () => { s.close(); const [f] = await phone.pick(['*/*']); if (f) look({ path: f.path }) }, { kind: 'plain wide', icon: 'folder_open' }))
}

// ---- sharing ----------------------------------------------------------------------------------

async function share(files) {
  files = files || await phone.pick(['*/*'], true)
  if (!files.length) return
  let show_ = true
  const many = files.length > 1, name = input('Files from ' + set.name, () => 0)
  const s = sheet(many ? `Share ${files.length} files` : 'Share this?',
    many ? field('Call them', name) : h('div.what', h('span.badge', icon(kind(files[0].name))), h('div', h('div.title.two', files[0].name), h('div.dim', size(files[0].size)))),
    set.home && card(toggle('Show it at home too', true, v => { show_ = v }, 'PCs on your Wi-Fi see it and can download it.')),
    h('div.dim', 'Anyone who gets the link can download it while MC Share runs on this phone. It keeps its own copy.'),
    button('Share', async () => {
      const title = name.value
      fill(s.in, h('div', 'Getting it ready…'), progress(null))
      try {
        const r = await phone.call('share', { paths: files.map(f => f.path), name: title, home: show_ && set.home })
        s.close(); show('Shared'); linked(r.link)
      } catch (e) { s.close(); throw e }
    }, { kind: 'wide', icon: 'share' }))
}
function linked(link) {
  const s = sheet('Shared', h('div', 'Send this link to whoever should get it. They paste it into MC Share.'), h('div.link.mono.copyable', link),
    h('div.buttons', button('Copy link', () => { s.close(); phone.copy(link, 'Link copied') }, { icon: 'content_copy' }), button('Send', () => { s.close(); phone.share(link) }, { kind: 'tonal', icon: 'send' })))
}

// ---- the lists ----------------------------------------------------------------------------------

const list = h('div'), bars = {}
const says = t => t.wrong ? t.wrong : t.held && !t.paused ? 'Waiting for Wi-Fi'
  : t.checking ? 'Checking the files' : t.finished ? (t.paused ? `${size(t.size)} · done` : ['Shared', t.up > 1000 ? `sending ${size(t.up)}/s` : t.sent ? `${size(t.sent)} sent` : size(t.size), t.home && 'shown at home'].filter(Boolean).join(' · '))
    : t.paused ? `Paused · ${Math.floor(100 * t.done / (t.size || 1))}%` : !t.known ? 'Looking for someone who has it'
      : [`${Math.floor(100 * t.done / (t.size || 1))}% of ${size(t.size)}`, t.down > 1000 ? `${size(t.down)}/s · ${time((t.size - t.done) / t.down)} left` : t.peers ? 'connecting' : 'nobody has it open right now'].join(' · ')

function item(t) {
  const note = h('div.dim', { class: t.wrong ? 'wrong' : '' }), bar = !t.finished && !t.wrong && progress(0)
  bars[t.id] = [note, bar]
  tell(t)
  return h('div.row.item', h('button.play', { onclick: () => t.finished && !t.wrong ? openIt(t) : more(t) }, h('span.badge', icon(t.wrong ? 'error' : sign(t))), h('div.mid', h('div.name.two', t.name || 'Something shared'), note, bar && h('div.bar2', bar))),
    !t.finished && !t.wrong && ib(t.paused ? 'play_arrow' : 'pause', t.paused ? 'Go on' : 'Pause', () => phone.call(t.paused ? 'resume' : 'pause', { id: t.id })),
    ib('more_vert', 'More', () => more(t)))
}
function tell(t) { const [note, bar] = bars[t.id]; note.textContent = says(t); bar && bar.set(t.known ? t.done / (t.size || 1) : 0) }

const views = {
  Downloads: () => { const all = items.filter(t => t.kind === 'download'); return all.length ? [card(all.map(item))]
    : empty('download', 'No downloads yet', 'Someone sent you a link? Press Add and paste it. Things shared on PCs at home are under At home.') },
  Shared: () => { const all = items.filter(t => t.kind === 'mine' || t.finished && !t.paused); return all.length ? [card(all.map(item)), h('div.dim.side', 'Others can download these while MC Share runs. Android shows a notification meanwhile.')]
    : empty('share', 'Nothing shared yet', 'Pick files, then send the link. It works for any size, with nothing uploaded to a website.') },
  'At home': () => pcs.length ? [card(pcs.map(i => row({ icon: sign(i), name: i.n, about: `${size(i.s)} · on ${i.pc}`, end: i.have ? icon('check') : icon('download'), onclick: () => i.have ? toast('You already have this one.') : look({ key: i.key }, 'take') })))]
    : empty('wifi', 'Nothing shared at home', 'When MC Share on a PC on the same Wi-Fi shares something, it shows up here.', button('Look again', () => { phone.call('around'); toast('Asking the PCs at home…') }, { kind: 'tonal', icon: 'refresh' })),
}
let shape = ''
function draw(fresh) {
  // (only what moves is changed while things go, so nothing jumps under a finger)
  const now = JSON.stringify([tab, tab === 'At home' ? pcs : items.map(t => [t.id, t.name, t.kind, t.finished, t.paused, t.wrong, t.files])])
  if (now !== shape || fresh) { shape = now; for (const k in bars) delete bars[k]; fill(list, views[tab]()) }
  else if (tab !== 'At home') items.forEach(t => bars[t.id] && tell(t))
}
function show(name) {
  tab = name
  const main = { Downloads: button('Add', add, { icon: 'add' }), Shared: button('Share files', () => share(), { icon: 'add' }) }[name]
  home(screen({ title: name === 'Downloads' ? 'MC Share' : name === 'Shared' ? 'Shared by me' : name, big: true, actions: ib('settings', 'Settings', settings),
    tabs: tabs([['Downloads', 'download', () => show('Downloads')], ['Shared', 'share', () => show('Shared')], ['At home', 'wifi', () => show('At home')]], name) }, list, main && h('div.float', main)))
  draw(true)
}

async function openIt(t) {
  const all = await phone.call('files', { id: t.id })
  if (all.length === 1) return phone.view(all[0])
  sheet(t.name, card(all.slice(0, 300).map(f => row({ icon: kind(f.name), name: f.name, about: size(f.size), end: null, onclick: () => phone.view(f) }))))
}
async function more(t) {
  const line = (i, name, about, f) => row({ icon: i, name, about, end: null, onclick: () => { s.close(); return f() } })
  const s = sheet(t.name || 'Something shared', card(
    t.finished && !t.wrong && line('open_in_new', 'Open', t.kind === 'download' && 'It’s in Download/MC Share.', () => openIt(t)),
    line('link', 'Copy link', 'For others, to download it too.', async () => phone.copy(await phone.call('link', { id: t.id }), 'Link copied')),
    line('send', 'Send link', null, async () => phone.share(await phone.call('link', { id: t.id }))),
    t.wrong && line('refresh', 'Try again', null, () => phone.call('resume', { id: t.id })),
    t.finished && !t.wrong && !t.home && set.home && line('wifi', 'Show at home', 'PCs on your Wi-Fi can download it from this phone.', () => phone.call('show', { id: t.id, home: true })),
    t.finished && t.home && line('visibility_off', 'Hide at home', null, () => phone.call('show', { id: t.id, home: false })),
    t.finished && !t.wrong && line(t.paused ? 'share' : 'pause', t.paused ? 'Share it with others' : 'Stop sharing', t.paused ? 'Whoever has the link can get it from this phone.' : null, () => phone.call(t.paused ? 'resume' : 'pause', { id: t.id })),
    line('delete', 'Remove', null, () => remove(t))))
}
function remove(t) {
  let too = !t.finished
  const s = sheet('Remove it?', h('div', t.kind === 'mine' ? 'The link stops working. Your original file stays.' : t.name || 'Something shared'),
    t.kind === 'download' && t.finished && card(toggle('Delete the files too', false, v => { too = v })),
    h('div.buttons', button('Cancel', () => s.close(), { kind: 'tonal' }), button('Remove', () => { s.close(); return phone.call('remove', { id: t.id, too }) }, { kind: 'danger' })))
}
function settings() {
  const save = v => phone.call('settings', v).then(v => { set = v; draw(true) })
  sheet('Settings', field('This phone’s name at home', input(set.name, v => save({ name: v }))),
    card(toggle('Only use Wi-Fi', set.wifi, v => save({ wifi: v }), 'Everything waits while you’re on mobile data.'),
      toggle('Share with PCs at home', set.home, v => save({ home: v }), 'Shows them what you share. They still need MC Share.')))
}

phone.on('items', v => { items = v; draw() })
phone.on('home', v => { pcs = v; draw() })
phone.on('copying', c => { if (c) { if (!settled) toast(`Getting ${c.name} ready…`, 1500); settled = true } else settled = false })
phone.on('shared', x => {
  if (x.text) return look({ text: x.text })
  const f = x.files[0]
  return /\.torrent$/i.test(f.name) || f.mime === 'application/x-bittorrent' ? look({ path: f.path }) : share(x.files)
})
show('Downloads')
export const started = phone.call('start').then(async v => {
  items = v.items; pcs = v.home; set = v.settings; draw()
  if (v.ask) await phone.allow(['WRITE_EXTERNAL_STORAGE'])
})
