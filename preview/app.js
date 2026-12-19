const $ = (id) => document.getElementById(id),
  esc = (s) =>
    String(s ?? '').replace(
      /[&<>"']/g,
      (x) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[x],
    )
const paths = [
  'M3 10 12 3l9 7v10h-6v-7H9v7H3Z',
  'M7 6v12a2 2 0 0 1-4 0V6a2 2 0 0 1 4 0ZM17 6v12a2 2 0 0 0 4 0V6a2 2 0 0 0-4 0ZM7 12h10M1 10v4m22-4v4',
  'M20.6 16a9.8 9.8 0 1 0-16.9 1.5L3 22l4.8-1.6a10 10 0 0 0 12.8-4.4ZM8 11v1m4-4v7m4-5v3',
  'M12 21v-6C12 8 16 4 22 4c0 6-3 11-10 11ZM12 18C6 18 2 15 2 9c6 0 10 3 10 9Z',
  'M6 3h13a1 1 0 0 1 1 1v16H6a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2ZM4 18q0-2 2-2h14M9 3v8l2.5-2 2.5 2V3',
  'M9 6a3 3 0 0 1 6 0v6a3 3 0 0 1-6 0zM5 11a7 7 0 0 0 14 0m-7 7v4',
  'M5 12h14m-6-6 6 6-6 6',
  'M6 6l12 12M18 6 6 18',
  'M12 4v16M4 12h16',
  'M4 13l5 5L20 6',
  'M19 14A9 9 0 0 1 10 3a9 9 0 1 0 9 11Z',
  'M9 17V5l11-2v12M9 8l11-2M9 17a3.5 3 0 1 1-7 0 3.5 3 0 1 1 7 0ZM20 15a3.5 3 0 1 1-7 0 3.5 3 0 1 1 7 0Z',
  'M6 3H18Q21 3 21 6V18Q21 21 18 21H6Q3 21 3 18V6Q3 3 6 3ZM3 17l5-5 4 4 5-6 4 5M10 8a1.5 1.5 0 1 1-3 0 1.5 1.5 0 0 1 3 0Z',
  'M6 4v16l13-8Z',
  'M7 5v14M17 5v14',
  'M3 9v6h4l6 5V4L7 9ZM17 8a6 6 0 0 1 0 8M20 5a10 10 0 0 1 0 14',
  'M4 19l1-5L17 2l5 5L10 19l-6 1zm11-15 5 5M5 14l5 5M3 23h18',
  'M9 5l7 7-7 7',
  'M20 14a8 8 0 1 0-16 0 8 8 0 1 0 16 0ZM9 2h6m-3 0v4m6 2 2-2m-8 4v4l3 2',
]
function ic(n, size = 22) {
  return (
    '<svg aria-hidden="true" width="' +
    size +
    '" height="' +
    size +
    '" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"><path d="' +
    paths[n] +
    '"/></svg>'
  )
}
const titles = ['首页', '计划', '教练', '成长', '记忆']
const labels = {
  workout: '训练',
  energy: '精神', effort: '主观感受',
  sleep: '睡眠',
  weight: '体重观察',
  goal: '目标',
  routine: '习惯',
  preference: '偏好',
  feedback: '反馈',
  state: '临时状态',
  meal_note: '饮食备注',
}
const sample = '今天卧推60公斤做了四组，每组八个，最后一组特别吃力，昨天也没睡好。'
let state,
  mem = [],
  page = 0,
  advice = null,
  proposal = null,
  timerEnd = 0,
  toastTimer,
  draft,
  editId,
  voiceText,
  recording,
  question = ''
function toast(t) {
  $('toast').textContent = t
  $('toast').className = ''
  clearTimeout(toastTimer)
  toastTimer = setTimeout(() => ($('toast').className = 'hidden'), 3100)
}
async function api(path, data, method = data ? 'POST' : 'GET') {
  const audio = data instanceof ArrayBuffer
  const r = await fetch('/api/v1/' + path, {
    method,
    headers: { 'X-Evolve-Preview': 'local', 'Content-Type': audio ? 'audio/wav' : 'application/json' },
    body: audio ? data : JSON.stringify(data),
  })
  const v = r.status === 204 ? null : await r.json()
  if (!r.ok) throw Error(typeof v.detail === 'string' ? v.detail : v.message || '未能完成，请检查输入。')
  return v
}
const btn = (act, txt, cls = 'btn') =>
  '<button class="' +
  cls +
  '" data-act="' +
  act +
  '" ' +
  ({ ask: 'aria-label="发送问题"', close: 'aria-label="关闭"', record: 'aria-label="记一笔"' }[act] || '') +
  '>' +
  txt +
  '</button>'
function section(t, extra = '') {
  return '<div class="spread section"><h3>' + t + '</h3>' + extra + '</div>'
}
function card(t, cls = '') {
  return '<div class="box ' + cls + '">' + t + '</div>'
}
function line(t, sub, right = '') {
  return (
    '<div class="spread line"><div><b>' +
    t +
    '</b><div class="sub">' +
    sub +
    '</div></div>' +
    right +
    '</div>'
  )
}
function logText(m) {
  const f = m.fields
  return m.topic === 'workout'
    ? esc(f.exercise) +
        ' · ' +
        (f.weight_kg == null ? '自重' : f.weight_kg + ' kg') +
        ' × ' +
        f.sets +
        ' 组 × ' +
        (Array.isArray(f.reps_by_set) ? f.reps_by_set.join(' / ') : f.reps) +
        ' 次'
    : esc(m.evidence)
}
function tag(t) {
  return '<span class="tag">' + t + '</span>'
}
function wave(bars = [7, 15, 24, 13, 31, 20, 10, 17, 6]) {
  return (
    '<span class="wave" aria-hidden="true">' +
    bars
      .map((h, i) => '<i style="height:' + h + 'px;--delay:-' + i * 0.28 + 's"></i>')
      .join('') +
    '</span>'
  )
}
function quick() {
  return btn('record', ic(5, 22) + '<span>记一笔</span>', 'recorder')
}
const paintings = [
  { file: 'iris', title: '鸢尾花', author: '梵高', year: 1889, focus: '35% 16%' },
  { file: 'lilies', title: '睡莲', author: '莫奈', year: 1906, focus: '59% 45%' },
  { file: 'wheat', title: '麦田与柏树', author: '梵高', year: 1889, focus: '90% 47%' },
  { file: 'garden', title: '吉维尼花园', author: '莫奈', year: '约1900', focus: '53% 48%' },
  { file: 'rhone', title: '罗讷河上的星夜', author: '梵高', year: 1888, focus: '56% 54%' },
  { file: 'birch', title: '白桦林', author: '克里姆特', year: 1903, focus: '48% 52%' },
  { file: 'sunset', title: '埃特勒塔日落', author: '莫奈', year: 1883, focus: '68% 50%' },
  { file: 'almond', title: '盛开的杏树', author: '梵高', year: 1888, focus: '55% 50%' },
  { file: 'coast', title: '暮色风景', author: '克罗斯', focus: '48% 48%' },
]
const tracks = [
  { file: 'afterglow', title: '晚霞', sound: '轻柔琴声' },
  { file: 'tide', title: '听海', sound: '拨弦与潮声' },
  { file: 'spring', title: '清泉流水', sound: '浅溪流过石间' },
  { file: 'meadow', title: '风吹麦浪', sound: '微风拂过，叶片沙沙' },
  { file: 'summer-night', title: '夏夜', sound: '夜色里的虫鸣' },
]
function saved(key, fallback) {
  try {
    return localStorage.getItem('evolve.' + key) ?? fallback
  } catch {
    return fallback
  }
}
function save(key, value) {
  try {
    localStorage.setItem('evolve.' + key, value)
  } catch {
    // The gallery still works for this visit if site storage is disabled.
  }
}
let painting = -1
let requestedPainting = -1
const lastArt = saved('painting', '')
const seen = new Set(saved('seenArt', lastArt).split(',').filter(Boolean))
function showPainting(index) {
  requestedPainting = index
  const art = paintings[index]
  const img = new Image()
  img.alt = art.author + '《' + art.title + '》'
  img.style.objectPosition = art.focus
  img.fetchPriority = 'high'
  img.onload = () => {
    if (requestedPainting !== index) return
    $('app').dataset.art = art.file
    seen.add(art.file)
    save('seenArt', [...seen].join(','))
    $('painting').replaceChildren(img)
    painting = index
    save('painting', art.file)
  }
  img.onerror = () => {
    if (requestedPainting !== index) return
    if (painting === -1 && index !== 1) showPainting(1)
    else toast('这幅画暂时未能加载')
  }
  img.src = '/api/v1/evolve/media/' + art.file + '.jpg'
}
function openGallery() {
  let pool = paintings.filter((art) => !seen.has(art.file))
  if (!pool.length) {
    seen.clear()
    pool = paintings.filter((art) => art.file !== lastArt)
  }
  const pick = pool[Math.floor(Math.random() * pool.length)] || paintings[0]
  showPainting(paintings.indexOf(pick))
}
function artMenu() {
  sheet(
    '换一幅画',
    '<div class="artGrid">' + paintings.map((art, i) =>
      '<button class="picture" data-act="art-' + i + '" aria-pressed="' + (i === painting) + '">' +
      '<img alt="" loading="lazy" src="/api/v1/evolve/media/' + art.file + '.jpg" style="object-position:' + art.focus + '">' +
      '<span>' + art.title + '</span><small>' + art.author + (art.year ? ' · ' + art.year : '') + '</small>' +
      (i === painting ? ic(9, 22) : '') + '</button>',
    ).join('') + '</div><p class="caption sub">每次打开随机换一幅，看完一轮再重来。</p>',
  )
}
const music = new Audio()
const maxMusicVolume = 0.7
const trackSeconds = 5 * 60
let volumeLevel = Math.min(1, Math.max(0, Number(saved('volume', .35)) || 0))
music.volume = volumeLevel * maxMusicVolume
music.loop = true
let repeatOne = false
let elapsed = 0
let lastPosition = 0
let track = 0
let musicEnabled = true
let musicHeld = false
let needsGesture = false
music.src = '/api/v1/evolve/media/' + tracks[track].file + '.mp3'
function musicStatus() {
  const playing = !music.paused
  const control = $('musicIcon')
  control.classList.toggle('playing', playing)
  const title = playing ? '背景音乐，正在播放' + tracks[track].title : '背景音乐'
  control.setAttribute('aria-label', title)
  control.title = title
  control.innerHTML = playing ? wave([9, 17, 22, 15, 10]) : ic(11, 23)
  document.querySelectorAll('.track').forEach((row, i) => {
    const current = playing && track === i
    row.setAttribute('aria-pressed', String(current))
    row.setAttribute('aria-label', (current ? '暂停' : '播放') + tracks[i].title)
    row.firstElementChild.innerHTML = ic(current ? 14 : 13)
  })
}
music.addEventListener('play', musicStatus)
music.addEventListener('pause', musicStatus)
music.addEventListener('timeupdate', () => {
  if (music.paused || !musicEnabled || musicHeld) return
  const position = music.currentTime
  const wrap = position < lastPosition ? music.duration : 0
  const delta = position + wrap - lastPosition
  lastPosition = position
  if (repeatOne || !Number.isFinite(delta) || delta <= 0) return
  elapsed += delta
  if (elapsed >= trackSeconds) playTrack((track + 1) % tracks.length)
})
function musicMenu() {
  sheet(
    '自然声与音乐',
    tracks.map((t, i) =>
      btn('track-' + i, '<i></i><span>' + t.title + '<small>' + t.sound + '</small></span>', 'track'),
    ).join('') +
      '<label class="row volume">' + ic(15, 20) +
      '<input type="range" min="0" max="100" id="volume" aria-label="音乐音量" value="' +
      Math.round(volumeLevel * 100) + '"></label>' +
      '<div class="spread"><p class="sub">录音时自动暂停</p>' +
      btn('loop', repeatOne ? '单曲循环' : '每 5 分钟换一首', 'loopMode') + '</div>',
  )
  musicStatus()
  $('volume').oninput = (e) => {
    volumeLevel = e.target.valueAsNumber / 100
    music.volume = volumeLevel * maxMusicVolume
    save('volume', volumeLevel)
  }
}
async function resumeMusic() {
  if (!musicEnabled || musicHeld || document.hidden || !music.paused) return
  needsGesture = false
  try {
    await music.play()
  } catch (error) {
    if (error.name === 'NotAllowedError') needsGesture = true
    else if (error.name !== 'AbortError') toast('暂时无法播放，请点音符重试。')
  }
  musicStatus()
}
function playTrack(index) {
  musicEnabled = true
  if (track !== index) {
    track = index
    elapsed = lastPosition = 0
    music.src = '/api/v1/evolve/media/' + tracks[index].file + '.mp3'
  }
  resumeMusic()
}
function toggleTrack(index) {
  if (index === track && !music.paused) {
    musicEnabled = false
    music.pause()
  } else playTrack(index)
}
function holdMusic() {
  musicHeld = true
  music.pause()
}
function releaseMusic() {
  if (!musicHeld) return
  musicHeld = false
  resumeMusic()
}
function landing() {
  const mic =
    '<svg aria-hidden="true" viewBox="0 0 56 44" fill="none" stroke="currentColor" stroke-width="2.45" stroke-linecap="round">' +
    '<rect x="21" y="3" width="14" height="24" rx="7"/><path d="M15 20a13 13 0 0 0 26 0M28 33v7m-6 0h12M9 14v12M3 18v4m44-8v12m6-8v4"/></svg>'
  const today = new Date(state.today + 'T12:00:00')
  const date = state.today.slice(5).replace('-', '/') + ' · 周' + '日一二三四五六'[today.getDay()]
  return (
    '<div class="capture">' +
    '<button class="journal" data-act="record" aria-label="记一笔" title="轻点说话">' +
    mic + '记一笔<span>' + date + '</span></button>' +
    btn('type', ic(16, 18) + '打字记录', 'type') +
    '</div>' + planLinks()
  )
}
function workouts() {
  return mem.filter((m) => m.topic === 'workout')
}
const weekdays = ['', '周一', '周二', '周三', '周四', '周五', '周六', '周日']
function dayPlan(day) {
  return state.exercises.filter((x) => x.day === day)
}
function nextDay() {
  for (let offset = 0; offset < 7; ++offset) {
    const d = (state.weekday - 1 + offset) % 7 + 1
    if (dayPlan(d).length) return d
  }
  return null
}
function totalSets(plan) {
  return plan.reduce((sum, x) => sum + x.sets, 0)
}
function planButton(action, label, value) {
  return '<button class="planGlass" data-act="' + action + '" aria-label="' + label + '">' +
    '<span>' + label + '</span><small>' + esc(value) + '</small>' + ic(17, 17) + '</button>'
}
function planLinks() {
  const list = dayPlan(state.weekday)
  const today = trainingDay ? '临时训练' : !state.plan ? '自由安排' : !list.length ? '休息日' : state.plan
  const full = !state.plan ? '暂无计划' : state.duration_weeks + ' 周 · 每周 ' + state.days_per_week + ' 练'
  return '<div class="planPair">' +
    planButton('today', '今日计划', today) + planButton('overview', '总计划', full) + '</div>'
}
let planMode = 'today'
let selectedDay = null
let trainingDay = null
let timerSeconds = 90
function dayList(day, loggable) {
  const list = dayPlan(day)
  const logs = loggable ? workouts().filter((m) => m.date === state.today) : []
  return '<div class="dayList">' + list.map((x, i) => {
    const done = logs.filter((m) => m.fields.exercise === x.name).reduce((n, m) => n + m.fields.sets, 0)
    return '<div class="row exercise"><span class="number">' + String(i + 1).padStart(2, '0') +
    '</span><div><b>' + esc(x.name || '未命名动作') + '</b><p class="sub">' +
    x.sets + ' 组 × ' + esc(x.reps) + ' 次' + (done ? ' · 已记 ' + done + ' 组' : '') + '</p></div>' +
    (loggable && x.name ? btn('log' + state.exercises.indexOf(x), done ? '补记' : '记录', 'chip') :
      '<small>休息 ' + x.rest + ' 秒</small>') + '</div>'
  }).join('') + '</div>'
}
function planSummary(list) {
  return list.length + ' 个动作 · 共 ' + totalSets(list) + ' 组'
}
function overview() {
  if (!state.plan || !nextDay()) return empty('还没有训练安排。') + btn('today', '看今天', 'pill')
  const day = selectedDay || nextDay()
  const list = dayPlan(day)
  const days = weekdays.slice(1).map((name, i) => {
    const active = i + 1 === day
    const scheduled = dayPlan(i + 1).length > 0
    return '<button data-act="weekday-' + (i + 1) + '" aria-pressed="' + active + '" ' +
      'aria-label="' + name + (scheduled ? '训练' : '休息') + '">' +
      name.slice(1) + (scheduled ? ic(1, 20) : '<span>休</span>') + '</button>'
  }).join('')
  return '<div class="spread"><h2>' + esc(state.plan) + '</h2>' +
    tag(esc(state.goal || '')) + '</div><div class="metrics">' +
    [[state.duration_weeks, '周', '计划周期'], [state.days_per_week, '次', '每周训练'],
      [totalSets(state.exercises), '组', '每周总组数']].map(([n, unit, label]) =>
        '<div><span>' + n + '</span> ' + unit + '<p class="sub">' + label + '</p></div>',
    ).join('') + '</div>' +
    section('每周安排') + '<div class="week" role="group" aria-label="选择星期">' + days + '</div>' +
    (list.length
      ? '<div class="spread dayCaption"><b>' + weekdays[day] + ' · ' + list.length + ' 个动作</b>' +
        btn('practice', (day === state.weekday ? '查看今日计划' : '今天练这套') + ic(17, 15), 'textAction') +
        '</div>' + dayList(day, false)
      : empty(weekdays[day] + '休息，没安排训练。'))
}
function empty(text) {
  return '<p class="empty">' + text + '</p>'
}
function daily() {
  const today = state.weekday
  const date = +state.today.slice(5, 7) + ' 月 ' + +state.today.slice(8) + ' 日 · ' + weekdays[today]
  const day = trainingDay || nextDay()
  const list = dayPlan(day)
  const off = !trainingDay && day !== today
  if (!list.length) return '<h2>今天自由安排</h2>' + empty(date) + quick() + btn('type', '打字记录', 'type wide')
  if (!timerEnd) timerSeconds = list[0].rest
  let intro = ''
  if (off)
    intro = '<div class="spread"><div><h2>今天休息</h2><p class="sub">' + date + '</p></div>' +
      '<span class="moon">' + ic(10, 31) + '</span></div>' +
      section('下一练 · ' + weekdays[day], btn('practice', '今天练这套' + ic(17, 15), 'textAction')) +
      '<p class="sub">' + esc(state.plan) + ' · ' + planSummary(list) + '</p>'
  else
    intro = '<div class="spread"><h2>' + esc(state.plan) + '</h2>' +
      (trainingDay ? btn('resetDay', '回到原安排', 'textAction') : tag(date)) +
      '</div><p class="sub">' + (trainingDay ? '临时练' + weekdays[day] + '的动作 · ' : '') +
      planSummary(list) + '</p>'
  const tools = '<div class="spread timerRow"><div class="row">' + ic(18, 20) +
    '<span>组间休息</span><span class="timer" id="timer"></span></div>' +
    btn('timer', timerEnd ? '重置' : '开始计时', 'chip') + '</div>'
  return intro + dayList(day, !off) + (!off || timerEnd ? tools : '') +
    '<div class="recordRow">' + quick() + btn('type', ic(16, 18) + '打字记录', 'type') + '</div>'
}

function coachPanel() {
  const shortcuts = '<div class="suggestions">' +
    btn('last', '上次卧推练得怎么样？' + ic(17, 17), 'spread') +
    btn('next', '下一练怎么安排？' + ic(17, 17), 'spread') +
    btn('pref', '还记得我的习惯吗？' + ic(17, 17), 'spread') + '</div>'
  const prompt = '<div class="row askBox"><input id="question" aria-label="向教练提问" maxlength="300" ' +
    'placeholder="问问训练、休息或最近的状态">' + btn('ask', ic(6, 20), 'circle') + '</div>'
  const pending = state.pending
    ? btn('review', '<span>有一份计划调整，等你确认</span>' + ic(17, 18), 'spread pending')
    : ''
  if (!advice) return '<h2>想聊点什么？</h2>' + prompt + pending + shortcuts
  const evidence = advice.evidence.length || advice.history.length || advice.journal?.length
    ? '<details><summary class="spread">教练参考了什么？<span class="expand">' + ic(8, 18) +
      '</span></summary>' + advice.evidence.map((x) =>
        line(esc(x.text), x.date, tag(labels[x.topic] || '记录'))).join('') +
      (advice.journal || []).map((x) => line(esc(x.text), x.date)).join('') +
      advice.history.map((x) => line(esc(x.exercise) + ' · ' + x.sets + ' 组 / ' + x.reps + ' 次', x.date)).join('') +
      '</details>'
    : ''
  return '<div class="spread"><h3>' + esc(question) + '</h3>' +
    btn('resetCoach', '换个话题', 'textAction') + '</div>' +
    card('<p>' + esc(advice.reply).replace(/。(考虑到|暂时没有|你已经确认|你上次拒绝|与\s*\d{4})/g, '。</p><p>$1') + '</p>' +
      (advice.reflection ? '<small>待验证 · ' + esc(advice.reflection.text) + '</small>' : '') +
      (advice.action === 'suggest' && !state.pending
        ? '<div class="actions">' + btn('propose', '预览计划调整', 'cta') + '</div>' : ''), 'coach') +
    pending + evidence + (advice.history.length && !advice.proposal ? btn('earlier', '再上一次呢？', 'textAction') : '') + prompt
}
let activity = ''
function growth() {
  const rows = workouts()
  if (!rows.length) return empty('还没有训练记录，想记的时候再来。') + quick()
  const options = [...new Set(rows.map((m) => m.fields.exercise))]
  if (!options.includes(activity)) activity = options[0]
  const series = rows.filter((x) => x.fields.exercise === activity)
  const latest = series[0].fields
  const field = latest.weight_kg == null ? 'reps' : 'weight_kg'
  const points = series.filter((x) => field === 'weight_kg' ? x.fields.weight_kg != null : x.fields.weight_kg == null)
    .slice(0, 7).reverse()
  const max = Math.max(1, ...points.map((m) => m.fields[field]))
  const pick = options.length === 1 ? '<h2>' + esc(activity) + '</h2>' :
    '<select aria-label="选择动作" id="activity">' +
    options.map((name) => '<option' + (name === activity ? ' selected' : '') + '>' + esc(name) + '</option>').join('') +
    '</select>'
  const stat = field === 'weight_kg' ? '公斤' : '次 / 组'
  return '<div class="spread">' + pick + tag('最近一次 · ' + series[0].date.slice(5).replace('-', '/')) +
    '</div><p><span class="metric">' + latest[field] + '</span> ' + stat +
    '</p><div class="chart">' + points.map((m) =>
      '<div class="bar">' + m.fields[field] + '<i style="height:' + (m.fields[field] / max) * 65 +
      '%"></i><span class="meta">' + m.date.slice(5).replace('-', '/') + '</span></div>',
    ).join('') + '</div>' + section('训练记录') +
    series.slice(0, 4).map(historyLine).join('') +
    (series.length > 4 ? '<details><summary class="spread">更早的记录<span class="expand">' + ic(8, 16) +
      '</span></summary>' + series.slice(4).map(historyLine).join('') + '</details>' : '')
}
function historyLine(m) {
  return line(logText(m), m.date, btn('edit' + mem.indexOf(m), '纠正', 'link'))
}
let memoryFilter = 0
function journal() {
  const categories = ['全部', '训练', '日常', '关于我']
  const filter = '<div class="filters" role="group" aria-label="记忆分类">' +
    categories.map((label, i) => '<button data-act="filter-' + i + '" aria-pressed="' +
      (memoryFilter === i) + '">' + label + '</button>').join('') + '</div>'
  const items = mem.map((m, i) => {
    const category = m.topic === 'workout' ? 1 : ['goal', 'preference', 'routine'].includes(m.topic) ? 3 : 2
    if (memoryFilter && memoryFilter !== category) return ''
    const label = m.fields.verbatim ? '随记' : labels[m.topic] || '记录'
    return '<details class="memory"><summary class="spread"><div><small>' + label + '　' +
      m.date + '</small><p>' + logText(m) + '</p></div><span class="expand">' +
      ic(8, 16) + '</span></summary><div class="spread line"><small>' +
      (m.valid_until ? new Date(m.valid_until).toLocaleDateString('zh-CN', { timeZone: 'Asia/Shanghai' }) +
        ' 到期' : '已确认 · 长期保留') + '</small><div class="row">' +
      (m.source === 'proposal' ? '' : btn('edit' + i, '纠正', 'link')) +
      btn('delete' + i, '删除', 'link danger') + '</div></div></details>'
  }).join('')
  return filter + (items || empty('这里还没有记录。')) +
    '<div class="actions">' + btn('export', '导出示例记忆 ↓', 'link') + '</div>'
}
function render() {
  const home = page === 0
  const all = planMode === 'overview'
  $('app').classList.toggle('gallery', home)
  $('content').classList.toggle('home', home)
  $('nav').innerHTML = titles.map((t, i) => home && i < 2 ? '' :
    btn('go' + i, ic(i, home ? 27 : 21) + t, page === i ? 'on' : ''),
  ).join('')
  if (!home) $('nav').children[page].setAttribute('aria-current', 'page')
  const label = page === 1 ? (all ? '总计划' : '今日计划') : titles[page]
  $('sectionTitle').innerHTML = home ? '' : '<h1>' + label + '</h1>' +
    (page === 1 ? btn(all ? 'today' : 'overview', (all ? '今日计划' : '总计划') + ic(17, 15), 'textAction') : '')
  const views = [landing, all ? overview : daily, coachPanel, growth, journal]
  $('content').innerHTML = '<div class="enter">' + views[page]() + '</div>'
  $('content').scrollTop = 0
  if ($('activity')) $('activity').onchange = (event) => {
    activity = event.target.value
    render()
  }
  tick()
}

function tick() {
  if (timerEnd && Date.now() >= timerEnd) {
    timerEnd = 0
    toast('休息结束')
    if (page === 1) render()
  }
  let seconds = timerEnd ? Math.ceil((timerEnd - Date.now()) / 1000) : timerSeconds
  if ($('timer'))
    $('timer').textContent = [Math.floor(seconds / 60), seconds % 60]
      .map((x) => ('0' + x).slice(-2))
      .join(':')
}
setInterval(tick, 500)
async function readMemories() {
  const results = []
  for (;;) {
    const batch = await api('evolve/memories?limit=200&offset=' + results.length)
    results.push(...batch)
    if (batch.length < 200) return results
  }
}
async function refresh() {
  const [latest, memories] = await Promise.all([api('evolve/dashboard'), readMemories()])
  if (state?.today !== latest.today) {
    selectedDay = null
    trainingDay = null
  }
  state = latest
  mem = memories
  if (trainingDay && !dayPlan(trainingDay).length) trainingDay = null
  render()
}
let returnFocus
function sheet(title, html) {
  if ($('shade').style.display !== 'flex') returnFocus = document.activeElement
  $('shade').style.display = 'flex'
  $('header').inert = true
  $('content').inert = true
  $('nav').inert = true
  $('sheet').innerHTML =
    '<div class="spread"><h2 id="dialogTitle">' + title + '</h2>' + btn('close', ic(7, 20), 'circle') + '</div>' + html
  $('sheet').scrollTop = 0
  $('sheet').focus({ preventScroll: true })
}
async function close() {
  voiceAttempt++
  if (recording) await stop(true)
  if (draft?.proposal_id)
    try {
      await decision('reject')
    } catch (e) {
      toast(e.message)
    }
  draft = null
  $('shade').style.display = 'none'
  $('sheet').replaceChildren()
  releaseMusic()
  $('header').inert = false
  $('content').inert = false
  $('nav').inert = false
  if (returnFocus?.isConnected) returnFocus.focus({ preventScroll: true })
}
function editor(text = '', old = null, source = null) {
  editId = old?.memory_id
  voiceText = source
  sheet(
    old ? '纠正这条记忆' : source ? '听到的是这些，对吗？' : '记一笔',
    '<p class="sub">模拟体验，请勿输入真实健康信息</p><textarea id="input" aria-label="记录内容" placeholder="想怎么说，就怎么说。">' +
      esc(text) +
      '</textarea>' +
      '<div class="spread">' +
      btn('voice', ic(5, 18) + (source ? '再说一句' : '语音输入'), 'btn row') +
      (old ? tag(old.fields.verbatim ? '随记' : labels[old.topic]) : btn('example', '填入示例', 'link')) +
      '</div>' +
      '<div id="events" role="status"></div><div class="actions">' +
      (!old || old.fields?.verbatim ? btn('note', '只记原话') : '') +
      btn('preview', '整理一下', 'cta') +
      '</div>',
  )
  if (old?.fields?.verbatim) document.querySelector('[data-act="preview"]').hidden = true
}
async function decision(action) {
  let d = draft
  await api('evolve/preview/' + d.proposal_id + '/decision', { action, expected_version: d.version })
  draft = null
}
function logExercise(index) {
  const exercise = state.exercises[index]
  voiceText = null
  editId = null
  const input = (id, label, value, max) =>
    '<label>' + label + '<input id="' + id + '" value="' + esc(value) +
    '" required type="number" max="' + max + '" ' +
    (id === 'kg' ? 'inputmode="decimal" min="0.01" step="0.01" placeholder="公斤"'
      : 'inputmode="numeric" min="1" step="1"') + '></label>'
  sheet('记录' + esc(exercise.name),
    '<p class="sub">按实际完成的情况填写 · 模拟体验</p>' +
    '<form id="actual">' + input('kg', '重量（kg）', '', 1000) +
    input('sets', '组数', exercise.sets, 30) +
    input('reps', '每组次数', /^\d+$/.test(exercise.reps) ? exercise.reps : '', 1000) +
    '</form><div id="events" role="status"></div><div class="actions">' +
    btn('voice', ic(5, 18) + '直接说', 'btn') + btn('check-' + index, '核对记录', 'cta') + '</div>',
  )
  $('actual').onsubmit = (event) => {
    event.preventDefault()
    dispatch('check-' + index)
  }
  $('kg').focus()
}
async function preview(asNote = false, inputText = null) {
  if (recording) await stop()
  const text = inputText ?? $('input').value.trim()
  if (!text) return toast('请先说话或输入文字')
  draft = await api('evolve/preview', {
    text,
    source: voiceText ? (text === voiceText ? 'voice' : 'voice_edited') : 'text',
    replace_id: editId,
    as_note: asNote,
  })
  if (draft.questions.length) {
    $('events').innerHTML = draft.questions.map((q) => '<div class="warn">' + esc(q) + '</div>').join('')
    return
  }
  sheet(
    asNote ? '记下这段话？' : '确认这 ' + draft.events.length + ' 条记录',
    (asNote
      ? '<p class="sub">只保留原话，不计入训练量，也不会变成长期偏好。</p>'
      : '<p class="sub">核对一下，确认后才会记住。</p>') +
      draft.events
        .map((m) =>
          card(
            '<div class="spread">' +
              tag(m.fields.verbatim ? '随记' : labels[m.topic]) +
              '<small>' +
              m.date +
              '</small></div><p>' +
              logText(m) +
              '</p><small>' +
              (m.ttl_days ? '发生日起 ' + m.ttl_days + ' 天内有效' : '长期保留') +
              (m.operation === 'DELETE' ? ' · 将删除记录及关联补记' : m.replaces ? ' · 将替换「' + esc(m.previous_text) + '」' : '') +
              (m.topic === 'weight' ? ' · 不改个人档案' : '') +
              '</small>',
          ),
        )
        .join('') +
      '<div class="actions">' +
      btn('revise', '返回编辑') +
      btn('confirm', draft.events.some(x => x.operation === 'DELETE') ? '确认删除' : '确认记录', 'cta') +
      '</div>',
  )
  draft.text = text
}
async function review() {
  let p = await api('proposals/' + state.pending)
  proposal = p
  let rows = p.payload.after.exercises
    .map((x, i) =>
      x.sets === p.payload.before.exercises[i]?.sets
        ? ''
        : line(esc(x.exercise_name), p.payload.before.exercises[i].sets + ' 组 → ' + x.sets + ' 组', ''),
    )
    .join('')
  sheet(
    '确认调整计划',
    card(rows + '<p>这将更新后续计划。不会改动已完成的训练记录。</p>') +
      '<div class="actions">' +
      btn('rejectPlan', '保留原计划') +
      btn('confirmPlan', '确认调整', 'cta') +
      '</div>',
  )
}
async function ask(q, propose = false) {
  if (!q?.trim()) return toast('想聊什么？写一句就好。')
  const ref = advice?.history[0]
  advice = await api('evolve/coach', {
    question: q.trim(), propose,
    reference_session_id: ref?.session_id, reference_exercise_id: ref?.exercise_id,
  })
  question = q.trim()
  page = 2
  await refresh()
  if (advice.proposal) await review()
}
let voiceAttempt = 0
function openMic() {
  holdMusic()
  const attempt = ++voiceAttempt
  const last = $('input')?.value || ''
  const old = mem.find((m) => m.memory_id === editId)
  const sourceText = voiceText
  sheet(
    '记一笔',
    '<div class="voiceNow"><div id="listening" role="status">正在打开麦克风…</div><div id="levels"></div><div class="time" id="elapsed">00:00</div><p class="sub">最多 30 秒 · 本机转写，不保存录音<br>模拟体验，请勿讲述真实健康信息</p>' +
      btn('finish', '<i class="square"></i>说好了', 'cta') +
      '</div>',
  )
  const done = document.querySelector('[data-act="finish"]')
  done.disabled = true
  start(attempt, { last, old, sourceText }, done).catch((err) => {
    if (attempt !== voiceAttempt) return
    releaseMusic()
    editor(last, old, sourceText)
    $('events').textContent =
      err.name === 'NotAllowedError'
        ? '麦克风未获授权。可以先打字，或在浏览器里允许录音。'
        : '暂时用不了麦克风，可以先打字。'
  })
}
async function start(attempt, previous, done) {
  const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
  let ctx
  try {
    if (attempt !== voiceAttempt) {
      stream.getTracks().forEach((t) => t.stop())
      return
    }
    ctx = new AudioContext({ sampleRate: 16000 })
    await ctx.resume()
    if (attempt !== voiceAttempt) {
      stream.getTracks().forEach((t) => t.stop())
      await ctx.close()
      return
    }
    const source = ctx.createMediaStreamSource(stream),
      node = ctx.createScriptProcessor(2048, 1, 1),
      chunks = []
    node.onaudioprocess = (e) => chunks.push(e.inputBuffer.getChannelData(0).slice())
    source.connect(node)
    node.connect(ctx.destination)
    const began = performance.now()
    recording = {
      ctx,
      stream,
      node,
      chunks,
      previous,
      attempt,
      clock: setInterval(() => {
        if ($('elapsed'))
          $('elapsed').textContent =
            '00:' + String(Math.floor((performance.now() - began) / 1000)).padStart(2, '0')
      }, 250),
      limit: setTimeout(() => dispatch('finish'), 30000),
    }
    $('levels').innerHTML = wave()
    $('listening').textContent = '我在听，慢慢说。'
    done.disabled = false
  } catch (err) {
    stream.getTracks().forEach((t) => t.stop())
    if (ctx) await ctx.close()
    throw err
  }
}
async function stop(cancel = false) {
  const r = recording
  if (!r) return
  recording = null
  clearTimeout(r.limit)
  clearInterval(r.clock)
  r.stream.getTracks().forEach((t) => t.stop())
  r.node.disconnect()
  releaseMusic()
  await r.ctx.close()
  if (cancel || r.attempt !== voiceAttempt) return
  $('listening').textContent = '正在整理…'
  $('levels').replaceChildren()
  document.querySelector('[data-act="finish"]').disabled = true
  const { last, old, sourceText } = r.previous
  try {
    const n = Math.min(
        480000,
        r.chunks.reduce((a, c) => a + c.length, 0),
      ),
      buf = new ArrayBuffer(44 + n * 2),
      view = new DataView(buf)
    function write(i, t) {
      for (let k = 0; k < t.length; k++) view.setUint8(i + k, t.charCodeAt(k))
    }
    write(0, 'RIFF')
    write(8, 'WAVEfmt ')
    write(36, 'data')
    for (let [i, v] of [
      [4, 36 + n * 2],
      [16, 16],
      [24, 16000],
      [28, 32000],
      [40, n * 2],
    ])
      view.setUint32(i, v, true)
    for (let [i, v] of [
      [20, 1],
      [22, 1],
      [32, 2],
      [34, 16],
    ])
      view.setUint16(i, v, true)
    let j = 0
    for (let chunk of r.chunks)
      for (let f of chunk) if (j < n) view.setInt16(44 + 2 * j++, Math.max(-1, Math.min(1, f)) * 32767, true)
    const v = await api('evolve/transcribe', buf)
    if (r.attempt === voiceAttempt) {
      const text = last.trim() ? last + '，' + v.text : v.text
      editor(text, old, last.trim() ? sourceText || v.text : text)
    }
  } catch (err) {
    if (r.attempt !== voiceAttempt) return
    editor(last, old, sourceText)
    $('events').textContent = err.message
  }
}
async function act(a) {
  if (a === 'art') return artMenu()
  if (a.startsWith('art-')) {
    showPainting(Number(a.slice(4)))
    return close()
  }
  if (a === 'music') return musicMenu()
  if (a === 'loop') {
    repeatOne = !repeatOne
    elapsed = 0
    document.querySelector('.loopMode').textContent = repeatOne ? '单曲循环' : '每 5 分钟换一首'
    return
  }
  if (a.startsWith('track-')) return toggleTrack(Number(a.slice(6)))
  if (a === 'overview' || a === 'today') {
    page = 1
    planMode = a
    if (a === 'overview') selectedDay = null
    return refresh()
  }
  if (a.startsWith('weekday-')) {
    selectedDay = Number(a.slice(8))
    const top = $('content').scrollTop
    render()
    $('content').scrollTop = top
    document.querySelector('.week [aria-pressed="true"]').focus({preventScroll: true})
    return
  }
  if (a === 'practice' || a === 'resetDay') {
    const chosen = planMode === 'overview' ? selectedDay || nextDay() : nextDay()
    trainingDay = a === 'resetDay' || chosen === state.weekday ? null : chosen
    planMode = 'today'
    return render()
  }
  if (a.startsWith('go')) {
    page = Number(a.slice(2))
    if (page === 1) planMode = 'today'
    return refresh()
  }
  if (a.startsWith('filter-')) {
    memoryFilter = Number(a.slice(7))
    return render()
  }
  if (a === 'resetCoach') {
    advice = null
    return render()
  }
  if (a === 'record') {
    editId = null
    voiceText = null
    return openMic()
  }
  if (a === 'voice') return openMic()
  if (a === 'finish') return stop()
  if (a === 'type') {
    editor()
    $('input').focus()
    return
  }
  if (a === 'note') return preview(true)
  if (a === 'close') return close()
  if (a === 'example') {
    voiceText = null
    $('input').value = sample
    return
  }
  if (a === 'preview') return preview()
  if (a === 'revise') {
    let t = draft.text
    await decision('reject')
    return editor(
      t,
      mem.find((x) => x.memory_id === editId),
      voiceText,
    )
  }
  if (a === 'confirm') {
    const hasWorkout = draft.events.some((x) => x.topic === 'workout')
    await decision('confirm')
    await close()
    advice = null
    memoryFilter = 0
    if (page !== 0 && page !== 1 && page !== 4) page = hasWorkout ? 3 : 4
    await refresh()
    toast('记好了。')
    return
  }
  if (a.startsWith('edit')) {
    const m = mem[+a.slice(4)]
    return editor(m.evidence, m)
  }
  if (a.startsWith('delete')) {
    const i = +a.slice(6)
    return sheet(
      '删除这条记忆？',
      card(logText(mem[i]) + '<p>相关训练或体重记录也会删除，未确认的教练调整将失效。</p>') +
        '<div class="actions">' +
        btn('close', '取消') +
        btn('erase' + i, '确认删除', 'btn danger') +
        '</div>',
    )
  }
  if (a.startsWith('erase')) {
    let m = mem[+a.slice(5)]
    advice = null
    await api('evolve/memories/' + m.memory_id + '?version=' + m.version, undefined, 'DELETE')
    await close()
    await refresh()
    return toast('已删除')
  }
  if (a === 'timer') {
    timerEnd = timerEnd ? 0 : Date.now() + timerSeconds * 1000
    document.querySelector('[data-act="timer"]').textContent = timerEnd ? '重置' : '开始计时'
    return tick()
  }
  if (a.startsWith('log')) return logExercise(Number(a.slice(3)))
  if (a.startsWith('check-')) {
    const exercise = state.exercises[Number(a.slice(6))]
    if (!$('actual').reportValidity()) return
    const kg = $('kg').value
    const text = '今天' + exercise.name + kg + '公斤做了' + $('sets').value + '组，每组' + $('reps').value + '次'
    return preview(false, text)
  }
  if (a === 'earlier') return ask('再上一次呢？')
  if (a === 'ask') return ask($('question').value)
  if (a === 'last') return ask('上次卧推练得怎么样？')
  if (a === 'pref') return ask('还记得我的习惯吗？')
  if (a === 'next') return ask('下一练怎么安排？')
  if (a === 'propose') return ask(question, true)
  if (a === 'review') return review()
  if (a === 'confirmPlan' || a === 'rejectPlan') {
    const yes = a === 'confirmPlan'
    await api('proposals/' + proposal.id + '/' + (yes ? 'confirm' : 'reject'), {
      expected_version: proposal.version,
      client_request_id: crypto.randomUUID(),
    })
    await close()
    advice = null
    page = 1
    planMode = 'overview'
    selectedDay = null
    await refresh()
    toast(yes ? '计划已更新' : '已保留原计划')
    return
  }
  if (a === 'export') {
    let link = document.createElement('a')
    link.href = URL.createObjectURL(new Blob([JSON.stringify(mem, null, 2)], { type: 'application/json' }))
    link.download = 'evolve-demo.json'
    link.click()
    URL.revokeObjectURL(link.href)
  }
}
let busy = false
async function dispatch(a) {
  if (busy) return
  busy = true
  try {
    await act(a)
  } catch (e) {
    toast(e.name === 'NotAllowedError' ? '无法使用麦克风，请改用文字' : e.message)
  } finally {
    busy = false
  }
}
document.addEventListener('click', (e) => {
  const b = e.target.closest('button')
  const action = b?.dataset.act || ''
  // A microphone tap must never start music just before capture.
  if (needsGesture && !/^(record$|voice$|track-)/.test(action)) resumeMusic()
  if (b) dispatch(action)
  if (e.target === $('shade')) dispatch('close')
})
document.addEventListener('keydown', (e) => {
  if (e.key === 'Escape' && $('shade').style.display === 'flex') dispatch('close')
  if (!e.isComposing && e.key === 'Enter' && e.target.id === 'question') dispatch('ask')
})
document.addEventListener('visibilitychange', () => {
  if (document.hidden) music.pause()
  else resumeMusic()
})
window.addEventListener('pagehide', () => {
  music.pause()
  voiceAttempt++
  if (recording) stop(true)
})
$('back').innerHTML = ic(17, 23)
$('insideMic').innerHTML = ic(5, 22)
$('artIcon').innerHTML = ic(12, 22)
musicStatus()
resumeMusic()
openGallery()
refresh().catch(() => {
  $('content').innerHTML = '<div class="enter">暂时无法读取示例，请刷新再试。</div>'
})
