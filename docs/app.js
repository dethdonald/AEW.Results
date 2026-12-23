// Elite Archive — static single-page app. Data comes from ./data (built by the scraper).
const $app = document.getElementById('app');
const D = { years: {}, wd: {} };
window.D = D;  // used by a few inline handlers
const MONTHS = ['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'];
const CATS = ['All', 'PPV', 'Dynamite', 'Collision', 'Rampage', 'Special', 'Other'];

const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const j = async p => { const r = await fetch(p, { cache: 'no-cache' }); if (!r.ok) throw new Error(p + ' ' + r.status); return r.json(); };
const tryJ = p => j(p).catch(() => null);

function fmtDate(iso, opts = {}) {
  if (!iso) return '';
  const [y, m, d] = iso.split('-').map(Number);
  return new Date(y, m - 1, d).toLocaleDateString(undefined, { weekday: opts.weekday ? 'short' : undefined, month: 'short', day: 'numeric', year: opts.noYear ? undefined : 'numeric' });
}
const dateBox = iso => { const [y, m, d] = iso.split('-'); return `<div class="date"><b>${+d}</b><span>${MONTHS[+m - 1]}${iso.slice(0, 4) !== String(new Date().getFullYear()) ? ' ' + y.slice(2) : ''}</span></div>`; };
const chip = c => c ? `<span class="chip ${esc(c)}">${esc(c)}</span>` : '';
const name = id => (D.w[id] || ['Unknown'])[0];
const wlink = id => `<a href="#/w/${id}">${esc(name(id))}</a>`;
const label = s => esc(s).replace(/\{([^}]+)\}/g, (_, id) => wlink(id));
const plain = s => s.replace(/\{([^}]+)\}/g, (_, id) => name(id));
const initials = n => n.split(/\s+/).map(x => x[0]).join('').slice(0, 2).toUpperCase();
const portraitFor = id => D.portrait[id];
const avatar = (id, cls = 'mini', link = true) => {
  const p = D.portrait[id], n = name(id), tag = link ? 'a' : 'span';
  return `<${tag} ${link ? `href="#/w/${id}"` : ''} class="${cls}" title="${esc(n)}">${p?.img ? `<img src="${esc(p.img)}" alt="" loading="lazy" referrerpolicy="no-referrer" onerror="this.outerHTML='<span>${initials(n)}</span>'">` : `<span>${initials(n)}</span>`}</${tag}>`;
};
const logoImg = (url, cls = 'logo') => url ? `<img class="${cls}" src="${esc(url)}" alt="" loading="lazy" referrerpolicy="no-referrer" onerror="this.remove()">` : '';
const yr = d => d ? d.slice(0, 4) : '';
const badge = id => {
  const st = D.status[id];
  if (!st) return '';
  if (st.died) return ` <span class="chip rip" title="Passed away ${esc(fmtDate(st.died.length > 4 ? st.died : st.died + '-01-01'))}">R.I.P.</span>`;
  return ` <span class="chip retired">Retired</span>`;
};
const pct = r => { const t = r[0] + r[1]; return t ? Math.round(100 * r[0] / t) : 0; };

async function boot() {
  const [index, w, up, roster, portraits, teams, status, feuds, shows] = await Promise.all([j('data/index.json'), j('data/wrestlers.json'), tryJ('data/upcoming.json'), tryJ('data/roster.json'), tryJ('data/portraits.json'), tryJ('data/teams.json'), tryJ('data/status.json'), tryJ('data/feuds.json'), tryJ('data/shows.json')]);
  D.ov = (await tryJ('data/overrides.json')) || { events: {} };
  D.ov.events ||= {};
  D.teams = teams || {};
  D.status = status || {};
  D.feuds = feuds || { wrestlers: [], teams: [] };
  D.shows = shows || {};
  // each weekly show's colours, sampled from its own artwork on AEW.com
  const css = Object.entries(D.shows).map(([k, v]) => {
    const [a, b] = v.colors || [];
    return a ? `.chip.${k}{color:${a};border-color:${a}66}.titlecard.cat-${k}{border-color:${a}99;background:radial-gradient(120% 140% at 0% 0%, ${a}55 0%, #16161a 60%)}
      .chips a.on.show-${k}{background:${a};border-color:${a};color:#111}.row .bar-${k}{background:${a}}` : '';
  }).join('');
  document.head.insertAdjacentHTML('beforeend', `<style>${css}</style>`);
  window.D_teams = D.teams;
  D.index = index; D.w = w; D.up = up || { shows: [] };
  D.roster = Array.isArray(roster) ? { active: roster, former: [] } : (roster || { active: [], former: [] });
  D.member = {};
  for (const r of D.roster.active) if (r.wid) D.member[r.wid] = r;
  D.portrait = {};
  for (const [id, [img, src, file]] of Object.entries(portraits || {})) D.portrait[id] = { img, src, file };
  D.byId = new Map(index.events.map(e => [e.id, e]));
  window.addEventListener('hashchange', route);
  route();
}

async function year(y) { return D.years[y] ||= j(`data/events/${y}.json`); }
async function getEvent(id) {
  let e = null;
  const s = D.byId.get(id);
  if (s) e = (await year(s.d.slice(0, 4)))[id];
  if (!e) for (const sh of D.up.shows) for (const c of sh.cards) if (c.id == id && !c.done) e = { ...c, date: sh.date, upcoming: true };
  if (!e) for (const sh of D.up.shows) for (const a of sh.aew) if (schedId(a) === id)
    e = { id, name: a.name, date: a.date, cat: catOf(a.name), venue: a.venue, loc: a.city, matches: structuredClone(a.card || []), segs: a.segs, also: a.also, upcoming: true, poster: a.poster };
  const ov = D.ov?.events?.[id];
  if (!e && ov?.show) e = { id, ...ov.show, matches: [], upcoming: true };
  return e && ov ? applyOv(e, ov) : e;
}
async function wdetail(id) { return D.wd[id] ||= tryJ(`data/w/${id}.json`); }

function route() {
  const h = location.hash.slice(2) || '';
  const [path, qs] = h.split('?');
  const parts = path.split('/');
  const q = Object.fromEntries(new URLSearchParams(qs || ''));
  const tab = { cc: 'titles', mod: 'home', titles: 'titles', title: 'titles', '': 'home', feuds: 'home', shows: 'shows', e: 'shows', upcoming: 'upcoming', roster: 'roster', w: 'roster', t: 'roster', h2h: 'roster', search: 'roster' }[parts[0]] || 'home';
  document.querySelectorAll('.tabs a').forEach(a => a.classList.toggle('on', a.dataset.tab === tab));
  const view = { cc: ccView, mod: modView, titles: titlesView, title: titleView, '': home, feuds: feudsView, shows, e: eventView, upcoming, roster, w: wrestler, t: teamView, h2h, search }[parts[0]] || home;
  clearInterval(D.timer);
  $app.style.removeProperty('--accent');
  Promise.resolve(view(parts.slice(1), q)).catch(err => { $app.innerHTML = `<div class="empty">Couldn't load that.<br><span class="small">${esc(err.message)}</span></div>`; });
  window.scrollTo(0, 0);
}

// ------------------------------------------------------------------ views

function nextShows() {
  const today = new Date().toLocaleDateString('en-CA');
  return D.up.shows.filter(s => s.date >= today);
}
function showTitle(s) { return s.aew?.[0]?.name || s.cards.map(c => c.name).join(' / ') || 'AEW show'; }

function countdown(startUtc) {
  const t = new Date(startUtc) - Date.now();
  if (isNaN(t)) return '';
  if (t <= 0) return t > -4 * 3600e3 ? 'Live now' : '';
  const d = Math.floor(t / 864e5), h = Math.floor(t / 36e5) % 24, m = Math.floor(t / 6e4) % 60;
  return d ? `${d}d ${h}h ${m}m` : `${h}h ${m}m`;
}

// ------------------------------------------------------------------ championships

const tkey = n => n.toLowerCase().replace(/^aew\s+/, '').replace(/[^a-z0-9]+/g, '-').replace(/(^-|-$)/g, '');
async function timelines() { return D.tl ||= j('data/title_timelines.json'); }
const daysBetween = (a, b) => Math.max(1, Math.round((new Date(b) - new Date(a)) / 864e5));
const todayIso = () => new Date().toLocaleDateString('en-CA');
const vacantFace = (cls = 'mini') => `<span class="${cls} vacantface" title="Vacant"><span>?</span></span>`;
const holderFaces = (r, cls = 'mini') => (r?.ids || []).slice(0, 3).map(id => avatar(id, cls, false)).join('');

async function titlesView() {
  const [tl, cc] = await Promise.all([timelines(), D.cc ||= tryJ('data/cc.json')]);
  D.cc = cc;
  $app.innerHTML = `<h1>Championships</h1><a class="card titlecard-row cclink" href="#/cc">${cc?.logo ? `<img class="cclogo" src="${esc(cc.logo)}" alt="Continental Classic" referrerpolicy="no-referrer" onerror="this.outerHTML='<div class=ccicon>C²</div>'">` : '<div class="ccicon">C²</div>'}<div class="grow"><div class="kicker">Tournament</div><div>Continental Classic</div><div class="muted small">Points and head-to-head grid for every year</div></div></a>` + Object.values(tl).map(t => {
    const c = t.current;
    return `<a class="card titlecard-row" href="#/title/${tkey(t.name)}"><div class="faceset">${c ? holderFaces(c) : vacantFace()}</div>
      <div class="grow"><div class="kicker">${esc(t.name.replace(/^AEW /, ''))}</div>
      <div>${c ? esc(plain(c.label)) : '<span class="muted">Vacant</span>'}</div>
      <div class="muted small">${t.reigns.filter(r => !r.vacant).length} reigns since ${yr(t.first)} · ${t.matches.length} title matches</div></div></a>`;
  }).join('');
}

// one colour per champion, the same for every reign they have
const CHAMP_COLORS = ['#e8b931', '#4fa3ff', '#ff6b6b', '#3ecf8e', '#c084fc', '#ff9f43', '#2dd4bf', '#f472b6', '#a3e635', '#60a5fa', '#fb7185', '#facc15', '#34d399', '#818cf8'];
// wrestlers' own colours, matched to their gear and entrances (c = colour, pat = a CSS pattern class)
const WRESTLER_STYLE = {
  'kyle-fletcher': { c: '#ff4fa3' }, 'will-ospreay': { c: '#2ecc71' }, 'orange-cassidy': { c: '#ff8c1a' }, 'willow-nightingale': { c: '#ffd43b' },
  'maxwell-jacob-friedman': { c: '#c8a16e', pat: 'mjf' }, 'jon-moxley': { c: '#c0141c' },
  'darby-allin': { c: '#e6e6e6' }, 'kazuchika-okada': { c: '#e6b93a' }, 'mercedes-mone': { c: '#d4af37' },
  'swerve-strickland': { c: '#8f4fd1', pat: 'swerve' }, 'queen-aminata': { c: '#e2b93b' }, 'ilja-dragunov': { c: '#8a1212' },
  'kenny-omega': { c: '#2b7bff' }, 'adam-page': { c: '#d01c35' }, 'toni-storm': { c: '#bdbdbd', pat: 'toni' },
  'samoa-joe': { c: '#5a5a5a' }, 'kris-statlander': { c: '#b57cff', pat: 'statlander' }, 'thunder-rosa': { c: '#f5a623' },
  'thekla': { c: '#39ff6a' }, 'rey-fenix': { c: '#ff6a1a' }, 'chris-jericho': { c: '#e8c96a', pat: 'jericho' },
  'cm-punk': { c: '#dddddd' }, 'britt-baker': { c: '#9fe3cf' }, 'jade-cargill': { c: '#c9a227' },
  'julia-hart': { c: '#9b59ff', pat: 'julia' }, 'jamie-hayter': { c: '#e0a526', pat: 'hayter' }, 'kevin-knight': { c: '#5ec8ff' },
  'wardlow': { c: '#9aa0a6' }, 'hikaru-shida': { c: '#a8102a' }, 'sammy-guevara': { c: '#e0242a' },
  'konosuke-takeshita': { c: '#d4475a' }, 'eddie-kingston': { c: '#a8402e' }, 'christian-cage': { c: '#c9cbd1' },
  'edge': { c: '#6e0f14' }, 'cody-rhodes': { c: '#c8102e', pat: 'cody' },
  'adam-cole': { c: '#d4af37', pat: 'cole' }, 'bryan-danielson': { c: '#b3121f', pat: 'dragon' }, 'pac': { c: '#8a8d91', pat: 'pac' },
  'mariah-may': { c: '#ff7ac8', pat: 'mariah' }, 'jack-perry': { c: '#3fae4a', pat: 'perry' }, 'rusev': { c: '#e3b53c', pat: 'miro' },
  'andrade-el-idolo': { c: '#c0c4cc', pat: 'andrade' }, 'daniel-garcia': { c: '#b51a24', pat: 'garcia' }, 'dustin-rhodes': { c: '#d9a821', pat: 'dustin' },
  'brodie-lee': { c: '#2f5fb3', pat: 'brodie' }, 'ricochet': { c: '#3d8bff', pat: 'ricochet' }, 'tommaso-ciampa': { c: '#c9a227', pat: 'ciampa' },
  'nyla-rose': { c: '#d6336c', pat: 'nyla' }, 'riho': { c: '#ffb8d9', pat: 'riho' },
  'luchasaurus': { c: '#2f8a4a', pat: 'dragon2' }, 'mark-briscoe': { c: '#6b7048', pat: 'camo' }, 'mark-davis': { c: '#1f7a3e', pat: 'davis' },
  'maya-world': { c: '#b9a3e8' }, 'persephone': { c: '#8e1420', pat: 'persephone' }, 'powerhouse-hobbs': { c: '#b0703a' },
  'roderick-strong': { c: '#2a3f7a' }, 'paige': { c: '#7a3fbf', pat: 'saraya' },
  'scorpio-sky': { c: '#1fb5a8', pat: 'sky' },
  // tag/trios members use their team's look
  'cash-wheeler': { c: '#c9a227', pat: 't-ftr' }, 'dax-harwood': { c: '#c9a227', pat: 't-ftr' },
  'matthew-jackson': { c: '#e0b62c', pat: 't-bucks' }, 'nicholas-jackson': { c: '#e0b62c', pat: 't-bucks' },
  'anthony-bowens': { c: '#7a4fb0', pat: 't-acclaimed' }, 'max-caster': { c: '#7a4fb0', pat: 't-acclaimed' }, 'billy-gunn': { c: '#7a4fb0', pat: 't-acclaimed' },
  'austin-gunn': { c: '#b3121f', pat: 't-gunns' }, 'colten-gunn': { c: '#b3121f', pat: 't-gunns' },
  'pentagon-jr': { c: '#ff7a1a', pat: 't-lucha' },
  'aleister-black': { c: '#8a8d91', pat: 't-hob' }, 'buddy-matthews': { c: '#8a8d91', pat: 't-hob' },
  'bobby-lashley': { c: '#c0c4cc', pat: 't-hurt' }, 'shelton-benjamin': { c: '#c0c4cc', pat: 't-hurt' },
  'brody-king': { c: '#c8102e', pat: 't-brodido' }, 'bandido': { c: '#c8102e', pat: 't-brodido' },
  'sting': { c: '#f0f0f0', pat: 't-sting' },
  'big-bill': { c: '#2b4fd1' }, 'ricky-starks': { c: '#2b4fd1' },
  'isiah-kassidy': { c: '#1fb5a8', pat: 't-pp' }, 'marq-quen': { c: '#1fb5a8', pat: 't-pp' },
  'harley-cameron': { c: '#ffb3d1', pat: 't-harley' },
  'megan-bayne': { c: '#a8102a', pat: 't-dd' }, 'lena-kross': { c: '#a8102a', pat: 't-dd' },
  'alex-windsor': { c: '#23397a', pat: 't-windsor' },
  'mike-bailey': { c: '#6cc6ff', pat: 't-jetspeed' }, 'mistico': { c: '#6cc6ff', pat: 't-jetspeed' },
  'bishop-kaun': { c: '#4a6f8f' }, 'toa-liona': { c: '#4a6f8f' },
  'clark-connors': { c: '#b3121f', pat: 't-dogs' }, 'david-finlay': { c: '#b3121f', pat: 't-dogs' }, 'gabe-kidd': { c: '#b3121f', pat: 't-dogs' },
  'kofi-kingston': { c: '#f2c230', pat: 't-newlevel' }, 'xavier-woods': { c: '#f2c230', pat: 't-newlevel' },
  'keith-lee': { c: '#7d45c2', pat: 't-keith' },
  'frankie-kazarian': { c: '#8f949a' },
  'nick-wayne': { c: '#c9cbd1' },
  'katsuyori-shibata': { c: '#ff7a1a' },
  'kyle-oreilly': { c: '#ff8c1a' },
};
const TEAM_STYLE = {
  'cash-wheeler+dax-harwood': { c: '#c9a227', pat: 't-ftr' },
  'matthew-jackson+nicholas-jackson': { c: '#e0b62c', pat: 't-bucks' },
  'kenny-omega+matthew-jackson+nicholas-jackson': { c: '#e0b62c', pat: 't-bucks' },
  'anthony-bowens+max-caster': { c: '#7a4fb0', pat: 't-acclaimed' },
  'anthony-bowens+billy-gunn+max-caster': { c: '#7a4fb0', pat: 't-acclaimed' },
  'austin-gunn+colten-gunn': { c: '#b3121f', pat: 't-gunns' },
  'pentagon-jr+rey-fenix': { c: '#ff7a1a', pat: 't-lucha' },
  'aleister-black+brody-king+buddy-matthews': { c: '#8a8d91', pat: 't-hob' },
  'bobby-lashley+shelton-benjamin': { c: '#c0c4cc', pat: 't-hurt' },
  'bandido+brody-king': { c: '#c8102e', pat: 't-brodido' },
  'adam-page+bandido+brody-king': { c: '#c8102e', pat: 't-brodido' },
  'darby-allin+sting': { c: '#f0f0f0', pat: 't-sting' },
  'big-bill+ricky-starks': { c: '#2b4fd1' },
  'isiah-kassidy+marq-quen': { c: '#1fb5a8', pat: 't-pp' },
  'harley-cameron+willow-nightingale': { c: '#ffb3d1', pat: 't-harley' },
  'harley-cameron+kris-statlander': { c: '#ffb3d1', pat: 't-harley' },
  'lena-kross+megan-bayne': { c: '#a8102a', pat: 't-dd' },
  'alex-windsor+jamie-hayter': { c: '#23397a', pat: 't-windsor' },
  'kevin-knight+mike-bailey+mistico': { c: '#6cc6ff', pat: 't-jetspeed' },
  'adam-page+kevin-knight+mike-bailey': { c: '#6cc6ff', pat: 't-jetspeed' },
  'kevin-knight+mike-bailey': { c: '#6cc6ff', pat: 't-jetspeed' },
  'bishop-kaun+ricochet+toa-liona': { c: '#4a6f8f' },
  'clark-connors+david-finlay+gabe-kidd': { c: '#b3121f', pat: 't-dogs' },
  'kofi-kingston+swerve-strickland+xavier-woods': { c: '#f2c230', pat: 't-newlevel' },
  'keith-lee+swerve-strickland': { c: '#7d45c2', pat: 't-keith' },
  'frankie-kazarian+scorpio-sky': { c: '#8f949a' },
  'christian-cage+luchasaurus+nick-wayne': { c: '#c9cbd1' },
  'katsuyori-shibata+powerhouse-hobbs+samoa-joe': { c: '#ff7a1a' },
  'kyle-oreilly+orange-cassidy+roderick-strong': { c: '#ff8c1a' },
};
const wxClass = st => st?.pat ? `wx wx-${st.pat}` : '';
const DRIPS = '<i class="drip d1"></i><i class="drip d2"></i><i class="drip d3"></i><i class="drip d4"></i>';
const wxBand = id => { const st = WRESTLER_STYLE[id]; return st ? `<div class="wxband wx ${st.pat ? 'wx-' + st.pat : ''}" style="--c:${st.c}">${st.drip ? DRIPS : ''}</div><div class="wxshade"></div>` : ''; };
const styleOf = r => r && !r.vacant ? (TEAM_STYLE[(r.ids || []).slice().sort().join('+')] || (r.ids || []).map(id => WRESTLER_STYLE[id]).find(Boolean)) : null;
function champColors(reigns) {
  const map = {}; let k = 0, prev = null;
  for (const r of reigns) {
    if (r.vacant) continue;
    const key = (r.ids || []).slice().sort().join('+') || r.label;
    if (!(key in map) && styleOf(r)) map[key] = styleOf(r).c;
    if (!(key in map)) {
      let c = CHAMP_COLORS[k++ % CHAMP_COLORS.length];
      while (Object.values(WRESTLER_STYLE).some(st => st.c === c)) c = CHAMP_COLORS[k++ % CHAMP_COLORS.length];
      if (c === prev) c = CHAMP_COLORS[k++ % CHAMP_COLORS.length];
      map[key] = c;
    }
    prev = map[key];
  }
  return r => r && !r.vacant ? map[(r.ids || []).slice().sort().join('+') || r.label] : '#555';
}

const RES = { retained: ['retained', 'Retained'], new: ['new', 'New champion'], won: ['new', 'Won vacant title'], auto: ['auto', 'Result auto-read'], draw: ['draw', 'Draw'], unknown: ['auto', 'Result not recorded'] };

function defenseLine(m, r) {
  const names = ids => ids.map(id => esc(name(id))).join(' & ');
  const others = m.chall.map((ids, k) => ids.length ? names(ids) : esc(plain(m.chl?.[k] || ''))).filter(Boolean).join(', ') || '—';
  if (m.res === 'new' || m.res === 'won') {
    if (r.interim && m.winner.some(id => r.ids.includes(id)))
      return m.date === r.date ? `Won the interim title (vs. ${m.chall.filter(sd => sd.length && !sd.some(id => m.winner.includes(id))).map(names).join(', ') || '—'})` : `Beat lineal champion ${names(m.champ)} to become undisputed champion`;
    if (m.wiki) return m.winner.some(id => r.ids.includes(id)) ? (m.res === 'won' ? 'Won the vacant title' : 'Became champion') : `Title went to ${names(m.winner)}`;
    if (r.vacant) return `${names(m.winner)} won the vacant title`;
    const wonIt = m.winner.some(id => r.ids.includes(id));
    if (wonIt) return m.champ.length ? `Won it from ${names(m.champ)}` : `Won the vacant title (vs. ${m.chall.filter(sd => !sd.some(id => m.winner.includes(id))).map(names).join(', ') || '—'})`;
    return `Lost it to ${names(m.winner)}`;
  }
  return `vs. ${others}`;
}

async function titleView([key]) {
  const tl = await timelines();
  const t = Object.values(tl).find(x => tkey(x.name) === key);
  if (!t) { $app.innerHTML = '<div class="empty">Title not found.</div>'; return; }
  const reigns = t.reigns.map(r => ({ ...r, end2: r.end || todayIso() }));
  const real = reigns.filter(r => !r.vacant);
  const longest = real.slice().sort((a, b) => daysBetween(b.date, b.end2) - daysBetween(a.date, a.end2))[0];
  const most = {};
  real.forEach(r => { const k = r.label; most[k] = (most[k] || 0) + 1; });
  const mostK = Object.entries(most).sort((a, b) => b[1] - a[1])[0];

  // horizontal timeline geometry
  const start = reigns[0]?.date || t.first, end = todayIso();
  const PX = 1.7, W = daysBetween(start, end) * PX + 140;
  const x = d => daysBetween(start, d) * PX + 20;
  const years = [];
  for (let y = +start.slice(0, 4) + 1; y <= +end.slice(0, 4); y++) years.push(y);
  // stack match markers into rows so they don't overlap
  const rows = [];
  const marks = t.matches.map(m => {
    const mx = x(m.date);
    let row = rows.findIndex(last => mx - last > 30);
    if (row < 0) { row = rows.length; rows.push(mx); } else rows[row] = mx;
    return { ...m, mx, row };
  });
  const laneH = 64, markTop = laneH + 34, H = markTop + Math.max(1, rows.length) * 34 + 10;

  const colorOf = champColors(reigns);
  const reignAt = (d, champ) => reigns.find(r => !r.vacant && champ.some(id => r.ids.includes(id)) && r.date <= d && d <= r.end2);
  const blocks = reigns.map((r, i) => {
    const l = x(r.date), w = Math.max(3, daysBetween(r.date, r.end2) * PX);
    const href = r.ids.length === 1 ? `#/w/${r.ids[0]}` : '';
    const col = colorOf(r), st = styleOf(r), pat = st?.pat;
 return `<div class="reign ${r.vacant ? 'vacant' : ''} ${wxClass(st)}" style="left:${l}px;width:${w}px;${r.vacant ? '' : `--c:${col}`}" ${href ? `onclick="location.hash='${href}'"` : ''}
      title="${esc(plain(r.label))}: ${esc(fmtDate(r.date))} – ${r.end ? esc(fmtDate(r.end)) : 'now'}">
      ${st?.drip ? DRIPS : ''}
      ${w > 46 ? `<div class="rf">${r.vacant ? vacantFace() : holderFaces(r)}</div>` : ''}${w > 70 ? `<div class="rn">${esc(plain(r.label).replace(/\s*\(.*\)$/, ''))}</div>` : ''}</div>`;
  }).join('');
  const dots = marks.map(m => {
    const changed = m.res === 'new' || m.res === 'won';
    const who = (changed ? m.winner : m.chall.flat())[0];
    // ring = colour of the champion involved: the one who defended, or for a title change the new champion
    const ring = changed ? colorOf(reigns.find(r => !r.vacant && m.winner.some(id => r.ids.includes(id)) && r.date === m.date) || reignAt(m.date, m.winner))
      : colorOf(reignAt(m.date, m.champ));
    const tip = `${m.sides.map(plain).join(' vs. ')} · ${m.event} · ${RES[m.res][1]}`;
    return `<a class="tmark ${RES[m.res][0]}" style="left:${m.mx - 13}px;top:${markTop + m.row * 34}px;--c:${ring || '#777'}" href="${m.e ? `#/e/${m.e}` : `#/title/${key}`}" title="${esc(tip)}">
      ${who ? avatar(who, 'mini', false) : '<span class="mini"><span>?</span></span>'}${changed ? '<span class="star">★</span>' : ''}</a>`;
  }).join('');
  const axis = years.map(y => `<div class="ytick" style="left:${x(y + '-01-01')}px">${y}</div>`).join('');

  // reign list (newest first) with each reign's title matches
  const list = reigns.slice().reverse().map(r => {
    const ms = t.matches.filter(m => m.date >= r.date && (r.end ? m.date <= r.end : true) && (r.vacant || m.champ.some(id => r.ids.includes(id)) || m.winner.some(id => r.ids.includes(id))));
 return `<div class="card reigncard ${r.vacant ? 'vacant' : ''} ${styleOf(r)?.pat === 'mjf' ? 'stripe-tanplaid' : styleOf(r)?.pat === 'moxley' ? 'stripe-bloody' : ''}" style="${r.vacant ? '' : `--c:${colorOf(r)}`}"><div class="row" style="border:0;padding:0 0 6px">
      <div class="faceset">${r.vacant ? vacantFace() : holderFaces(r)}</div><div class="grow">
      <div><b>${r.vacant ? esc(r.label) : label(r.label)}</b>${r.interim ? ' <span class="chip">Interim</span>' : ''}${r.end ? '' : ' <span class="chip on-roster">Current</span>'}</div>
      <div class="muted small">${fmtDate(r.date)} – ${r.end ? fmtDate(r.end) : 'now'} · ${daysBetween(r.date, r.end2)} day${daysBetween(r.date, r.end2) === 1 ? '' : 's'}${r.event ? ' · ' + esc(r.event) : ''}</div></div>
      ${r.n && !r.vacant ? `<span class="muted small">#${esc(r.n)}</span>` : ''}</div>
      ${ms.map(m => `<a class="row defense" href="${m.e ? `#/e/${m.e}` : `#/title/${key}`}"><span class="dot ${RES[m.res][0]}">${m.res === 'new' || m.res === 'won' ? '★' : m.res === 'retained' ? '✓' : ''}</span><div class="grow">
        <div class="small">${defenseLine(m, r)}</div>
        <div class="muted small">${fmtDate(m.date)} · ${esc(m.event)} · ${r.interim && m.date === r.date && m.res === 'won' ? 'Won interim title' : RES[m.res][1]}${m.wiki ? ' · match not in the results' : ''}</div></div></a>`).join('') || '<div class="muted small">No title matches on record.</div>'}</div>`;
  }).join('');

  $app.innerHTML = `<div class="kicker"><a href="#/titles">Championships</a></div><h1>${esc(t.name.replace(/^AEW /, 'AEW '))}</h1>
    <div class="muted small champline">${t.current ? `${holderFaces(t.current)} Champion: ${label(t.current.label)}` : `${vacantFace()} Currently vacant`}</div>
    <div class="stats"><div class="stat"><b>${real.length}</b><span>Reigns</span></div><div class="stat"><b>${t.matches.length}</b><span>Title matches</span></div>
      <div class="stat"><b>${longest ? daysBetween(longest.date, longest.end2) : 0}</b><span>Longest (days)</span></div><div class="stat"><b>${mostK ? mostK[1] : 0}</b><span>Most reigns</span></div></div>
    <div class="muted small">Longest: ${longest ? label(longest.label) : '—'} · Most reigns: ${mostK ? label(mostK[0]) : '—'}</div>
    <h2>Timeline</h2>
    <div class="legend small">Each champion has their own colour. Under the reigns, every title match shows the challenger, ringed in the colour of the champion they faced. <span class="star inline">★</span> = new champion (their face is shown). Dashed = result not confirmed.</div>
    <div class="tl" id="tl"><div class="tl-in" style="width:${W}px;height:${H}px">${axis}${blocks}${dots}</div></div>
    <div class="muted small">Scroll sideways through the title's history. Top: each reign. Below: every title match, showing the challenger. Tap one to open it.</div>
    <h2>Reigns</h2>${list}`;
  const el = document.getElementById('tl');
  el.scrollLeft = el.scrollWidth;  // start at today
}

function feudCard(f, team) {
  const nm = id => team ? (D.teams[id]?.name || id) : name(id);
  const href = id => team ? `#/t/${id}` : `#/w/${id}`;
  const facesOf = ids => team ? ids.map(id => (D.teams[id]?.core || []).slice(0, 2).map(x => avatar(x, 'mini', false)).join('')).join('') : ids.slice(0, 4).map(id => avatar(id, 'mini', false)).join('');
  const side = ids => ids.map(id => `<a href="${href(id)}">${esc(nm(id))}</a>`).join(' & ');
  const lead = f.rec[0] === f.rec[1] ? `Series tied ${f.rec[0]}-${f.rec[1]}` : `${f.rec[0] > f.rec[1] ? side(f.A) : side(f.B)} lead ${Math.max(f.rec[0], f.rec[1])}-${Math.min(f.rec[0], f.rec[1])}`;
  return `<div class="card feud"><div class="feudfaces"><div class="faceset">${facesOf(f.A)}</div><span class="vsdot">vs</span><div class="faceset">${facesOf(f.B)}</div></div>
    <div class="feudnames">${side(f.A)} <span class="muted">vs</span> ${side(f.B)}</div>
    <div class="muted small">${f.recent} meeting${f.recent === 1 ? '' : 's'} in the last 5 months · ${f.n} all-time · ${lead}</div>
    ${f.next ? `<div class="small" style="margin-top:4px"><span class="chip PPV">Next</span> <a href="#/upcoming">${esc(f.next.event)}</a> · ${fmtDate(f.next.date)}</div>` : `<div class="muted small">Last met ${fmtDate(f.last)}</div>`}</div>`;
}

function loadD3() {
  if (window.d3) return Promise.resolve(window.d3);
  return D.d3 ||= new Promise((ok, fail) => {
    const sc = document.createElement('script');
    sc.src = 'https://cdnjs.cloudflare.com/ajax/libs/d3/7.9.0/d3.min.js';
    sc.onload = () => ok(window.d3); sc.onerror = fail;
    document.head.appendChild(sc);
  });
}

function graphData(mode, layers) {
  const links = [], seen = new Set();
  const add = (a, b, w, kind, hot) => {
    const k = [a, b].sort().join('|') + kind;
    if (seen.has(k)) return;
    seen.add(k);
    links.push({ source: a, target: b, w, kind, hot });
  };
  if (layers.feuds) {
    if (mode === 'all') for (const r of D.feuds.rivalries || []) add(r.a, r.b, r.n, 'feud', false);
    else for (const f of D.feuds.wrestlers) for (const a of f.A) for (const b of f.B) add(a, b, f.recent + 1, 'feud', !!f.next);
  }
  if (layers.allies) {
    for (const r of (mode === 'all' ? D.feuds.allies_all : D.feuds.allies) || [])
      add(r.a, r.b, mode === 'all' ? Math.max(1, r.n / 4) : r.recent, r.kind === 'manager' ? 'manager' : 'ally', false);
  }
  const deg = {};
  for (const l of links) { deg[l.source] = (deg[l.source] || 0) + l.w; deg[l.target] = (deg[l.target] || 0) + l.w; }
  return { nodes: Object.keys(deg).map(id => ({ id, deg: deg[id] })), links };
}

async function drawGraph(mode, layers) {
  const box = document.getElementById('graph');
  if (!box) return;
  let d3;
  try { d3 = await loadD3(); } catch { box.innerHTML = '<div class="empty">Couldn\'t load the graph.</div>'; return; }
  const { nodes, links } = graphData(mode, layers);
  if (!nodes.length) { box.innerHTML = '<div class="empty">Nothing to show. Turn on Feuds or Allies.</div>'; return; }
  box.innerHTML = '';
  const W = box.clientWidth || 360, H = box.clientHeight || 480;
  const rOf = n => 12 + Math.min(14, Math.sqrt(n.deg) * 3.2);
  const svg = d3.select(box).append('svg').attr('width', '100%').attr('height', '100%');
  const defs = svg.append('defs');
  const g = svg.append('g');
  const zoom = d3.zoom().scaleExtent([0.08, 8]).on('zoom', ev => g.attr('transform', ev.transform));
  svg.call(zoom).on('dblclick.zoom', null);
  const fit = (ms = 600) => {  // zoom so the whole web is in view
    const b = g.node().getBBox();
    const w = box.clientWidth, h = box.clientHeight;
    if (!b.width || !b.height) return;
    const k = Math.min(2, 0.92 / Math.max(b.width / w, b.height / h));
    svg.transition().duration(ms).call(zoom.transform,
      d3.zoomIdentity.translate(w / 2, h / 2).scale(k).translate(-(b.x + b.width / 2), -(b.y + b.height / 2)));
  };
  D.graphFit = fit;
  const link = g.append('g').selectAll('line').data(links).join('line')
    .attr('class', d => `edge ${d.kind}` + (d.hot ? ' hot' : '')).attr('stroke-width', d => 1 + Math.min(6, d.w * 0.9));
  const node = g.append('g').selectAll('g').data(nodes).join('g').attr('class', 'node')
    .on('click', (ev, d) => { location.hash = `#/w/${d.id}`; });
  node.each(function (d) {
    const el = d3.select(this), r = rOf(d), p = D.portrait[d.id], cid = 'c-' + d.id.replace(/[^a-z0-9]/gi, '');
    defs.append('clipPath').attr('id', cid).append('circle').attr('r', r);
    el.append('circle').attr('r', r + 2).attr('class', 'ring');
    el.append('text').attr('class', 'ini').attr('dy', '0.35em').text(initials(name(d.id)));
    if (p?.img) el.append('image').on('error', function () { this.remove(); }).attr('href', p.img).attr('x', -r).attr('y', -r).attr('width', r * 2).attr('height', r * 2)
      .attr('preserveAspectRatio', 'xMidYMin slice').attr('clip-path', `url(#${cid})`).attr('referrerpolicy', 'no-referrer');
    el.append('text').attr('class', 'lbl').attr('y', r + 12).text(name(d.id));
  });
  node.call(d3.drag()
    .on('start', (ev, d) => { if (!ev.active) sim.alphaTarget(0.3).restart(); d.fx = d.x; d.fy = d.y; })
    .on('drag', (ev, d) => { d.fx = ev.x; d.fy = ev.y; })
    .on('end', (ev, d) => { if (!ev.active) sim.alphaTarget(0); d.fx = null; d.fy = null; }));
  const sim = d3.forceSimulation(nodes)
    .force('link', d3.forceLink(links).id(d => d.id)
      .distance(d => d.kind === 'feud' ? 80 + 40 / d.w : 45 + 20 / d.w)   // allies sit close, rivals further apart
      .strength(d => d.kind === 'feud' ? 0.5 : 0.8))
    .force('charge', d3.forceManyBody().strength(-220))
    .force('collide', d3.forceCollide().radius(d => rOf(d) + 14))
    .force('x', d3.forceX(W / 2).strength(0.03)).force('y', d3.forceY(H / 2).strength(0.03))
    .on('end', () => fit())
    .on('tick', () => {
      link.attr('x1', d => d.source.x).attr('y1', d => d.source.y).attr('x2', d => d.target.x).attr('y2', d => d.target.y);
      node.attr('transform', d => `translate(${d.x},${d.y})`);
    });
}

function feudsView(_, q) {
  const mode = q.g === 'rivalries' || q.g === 'all' ? 'all' : 'now';
  const layers = { feuds: q.f !== '0', allies: q.a !== '0' };
  const link = (o) => {
    const p = { g: mode, f: layers.feuds ? '1' : '0', a: layers.allies ? '1' : '0', ...o };
    return `#/feuds?g=${p.g}&f=${p.f}&a=${p.a}`;
  };
  $app.innerHTML = `<h1>Feuds &amp; allies</h1><div class="muted small">Worked out from the results: who keeps facing each other, and who keeps teaming up.</div>
    <div class="chips" style="margin-top:10px"><a href="${link({ g: 'now' })}" class="${mode === 'now' ? 'on' : ''}">Right now</a><a href="${link({ g: 'all' })}" class="${mode === 'all' ? 'on' : ''}">All-time</a></div>
    <div class="chips"><a href="${link({ f: layers.feuds ? '0' : '1' })}" class="toggle feudt ${layers.feuds ? 'on' : ''}">${layers.feuds ? '✓ ' : ''}Feuds</a>
      <a href="${link({ a: layers.allies ? '0' : '1' })}" class="toggle allyt ${layers.allies ? 'on' : ''}">${layers.allies ? '✓ ' : ''}Allies</a></div>
    <div class="graphwrap" id="gwrap"><div id="graph" class="graph"><div class="loading">Drawing…</div></div>
      <div class="graphbtns"><button class="btn" onclick="D.graphFit && D.graphFit()">Fit</button>
      <button class="btn" onclick="const w=document.getElementById('gwrap');w.classList.toggle('full');document.body.classList.toggle('noscroll');setTimeout(()=>D.graphFit&&D.graphFit(300),50);this.textContent=w.classList.contains('full')?'Close':'Full screen'">Full screen</button></div></div>
    <div class="legend small"><span class="ln feud"></span>feud${mode === 'now' ? ' <span class="ln hot"></span>rematch booked' : ''} <span class="ln ally"></span>teammates <span class="ln manager"></span>manager</div>
    <div class="muted small">${mode === 'now' ? 'Feuds: repeat meetings in the last 5 months. Allies: teamed up repeatedly in the last 5 months.' : 'Feuds: 3+ matches against each other. Allies: 4+ matches as partners.'} Thicker lines = more matches. Drag the background to pan, pinch to zoom, tap someone to open them.</div>
    ${layers.feuds ? `<h2>Singles &amp; groups</h2>${D.feuds.wrestlers.slice(0, 25).map(f => feudCard(f, false)).join('') || '<div class="empty">None right now.</div>'}
    <h2>Tag teams &amp; factions</h2>${D.feuds.teams.slice(0, 12).map(f => feudCard(f, true)).join('') || '<div class="empty">None right now.</div>'}` : ''}
    ${layers.allies ? `<h2>${mode === 'now' ? 'Current alliances' : 'Longest-running partnerships'}</h2><div class="card">${((mode === 'all' ? D.feuds.allies_all : D.feuds.allies) || []).slice(0, 20).map(r => `<div class="row">
      <div class="faceset">${avatar(r.a, 'mini', false)}${avatar(r.b, 'mini', false)}</div><div class="grow"><div><a href="#/w/${r.a}">${esc(name(r.a))}</a> &amp; <a href="#/w/${r.b}">${esc(name(r.b))}</a>${r.kind === 'manager' ? ' <span class="chip">manager</span>' : ''}</div>
      <div class="muted small">${r.n} matches together${r.recent ? ` · ${r.recent} recently` : ''}${r.rec ? ` · ${r.rec[0]}-${r.rec[1]}` : ''} · last ${fmtDate(r.last)}</div></div></div>`).join('')}</div>` : ''}`;
  drawGraph(mode, layers);
}

function home() {
  const up = nextShows();
  const next = up[0];
  const recent = D.index.events.filter(e => e.k && !['Pre-show', 'House Show', 'Dark', 'Elevation'].includes(e.c)).slice(0, 5);
  let html = '';
  if (next) {
    const a = next.aew?.[0];
    html += `<a class="card hero" href="#/upcoming">
      ${a?.poster ? `<img src="${esc(a.poster)}" alt="" referrerpolicy="no-referrer" onerror="this.remove()">` : ''}
      <div class="body"><div class="kicker">Next show · ${fmtDate(next.date, { weekday: 1 })}${a?.time ? ' · ' + esc(a.time) : ''}${a?.on?.length ? ' · ' + esc(a.on.join(' & ')) : ''}</div>
      <h1>${esc(showTitle(next))}</h1>
      <div class="muted small">${esc([a?.venue, a?.city].filter(Boolean).join(' · ') || next.cards[0]?.loc || '')}</div>
      ${a?.start_utc ? `<div class="countdown" id="cd">${countdown(a.start_utc)}</div>` : ''}</div></a>`;
    if (a?.start_utc) D.timer = setInterval(() => { const el = document.getElementById('cd'); if (el) el.textContent = countdown(a.start_utc); }, 30e3);
  }
  // what's announced for the next show, right under it
  if (next) {
    const cardsHtml = next.cards.filter(c => !c.done).map(c => D.ov.events[c.id] ? applyOv({ ...c, date: next.date }, D.ov.events[c.id]) : c)
      .filter(c => (c.matches || []).length || segsHtml(c)).map(c => (next.cards.length > 1 ? `<div class="kicker">${esc(c.name)}</div>` : '') + (c.matches || []).map(matchHtml).join('') + segsHtml(c)).join('')
      || (next.aew || []).filter(x => x.card?.length || segsHtml(x)).map(x => ((next.aew || []).length > 1 ? `<div class="kicker">${esc(x.name)}</div>` : '') + (x.card || []).map(matchHtml).join('') + segsHtml(x)).join('');
    html += `<h2>Announced for ${esc(showTitle(next).replace(/^AEW /, ''))}</h2><div class="card">${cardsHtml || '<div class="muted small">Nothing announced yet.</div>'}</div>`;
  }
  if (modToken() && liveShows().length) {
    html += `<div class="card modcall"><div class="kicker">Moderator</div>${liveShows().map(x => `<a class="btn gold" href="#/e/${esc(x.id)}?edit=1">✎ ${esc(x.name)}</a>`).join('')}</div>`;
  }
  // latest news from AEW.com, three at a time
  html += `<div class="newshead"><h2>Latest news</h2><div class="newsnav"><button class="btn" id="newsprev" aria-label="Previous news">‹</button><button class="btn" id="newsnext" aria-label="Next news">Next ›</button></div></div>
    <div class="newsstrip" id="newsstrip"><div class="muted small">Loading AEW news…</div></div>`;
  if (up.length > 1) {
    html += `<h2>Coming up</h2><div class="card">` + up.slice(1, 6).map(s => `<a class="row" href="#/upcoming">${dateBox(s.date)}<div class="grow"><div class="ellipsis">${esc(showTitle(s))}</div><div class="muted small ellipsis">${esc(s.aew?.[0]?.city || s.cards[0]?.loc || '')}</div></div></a>`).join('') + `<a class="row muted small" href="#/upcoming">Full schedule →</a></div>`;
  }
  html += `<h2>Latest results</h2>`;
  html += recent.map(e => `<a class="card" href="#/e/${e.id}">
      ${e.p ? `<img class="thumb" src="${esc(e.p)}" alt="" loading="lazy" referrerpolicy="no-referrer" onerror="this.remove()">`
        : D.shows[e.c]?.bg ? `<div class="thumb showthumb" style="background-image:linear-gradient(180deg,rgba(0,0,0,.1),rgba(0,0,0,.55)),url('${esc(D.shows[e.c].bg)}')">${logoImg(D.shows[e.c].logo, 'thumblogo')}</div>` : logoImg(e.lg, 'cardlogo')}
      <div class="kicker">${fmtDate(e.d, { weekday: 1 })} ${chip(e.c)}</div>
      <h3 style="margin-top:4px">${esc(e.n)}</h3>
      ${e.me ? `<div class="muted small ellipsis">Main event: ${esc(e.me)}</div>` : ''}</a>`).join('') || '<div class="empty">No results yet — the first data run is still going.</div>';
  if (D.feuds.wrestlers.length) {
    html += `<h2>Hot feuds</h2>` + D.feuds.wrestlers.slice(0, 3).map(f => feudCard(f, false)).join('')
      + (D.feuds.teams[0] ? feudCard(D.feuds.teams[0], true) : '') + `<a class="btn" href="#/feuds">All feuds</a>`;
  }
  html += footer();
  $app.innerHTML = html;
  loadNews();
}

async function loadNews() {
  const box = document.getElementById('newsstrip');
  if (!box) return;
  const news = D.news ||= await tryJ('data/news.json');
  if (!news?.length) { box.innerHTML = `<a class="btn" href="https://www.allelitewrestling.com/news" target="_blank" rel="noopener">AEW news on AEW.com</a>`; return; }
  box.innerHTML = news.map(n => `<a class="newscard" href="${esc(n.u)}" target="_blank" rel="noopener" title="${esc(n.s || n.t)}">
      <div class="newsimg">${n.img ? `<img src="${esc(n.img)}" alt="" loading="lazy" referrerpolicy="no-referrer" onerror="this.remove()">` : ''}</div>
      <div class="newsdate">${fmtDate(n.d)}</div><div class="newstitle">${esc(n.t)}</div></a>`).join('')
    + `<a class="newscard more" href="https://www.allelitewrestling.com/news" target="_blank" rel="noopener"><div class="newstitle">All news on AEW.com →</div></a>`;
  const step = dir => {
    const card = box.querySelector('.newscard');
    const w = card ? card.getBoundingClientRect().width + parseFloat(getComputedStyle(box).columnGap || 10) : box.clientWidth / 3;
    const atEnd = box.scrollLeft + box.clientWidth >= box.scrollWidth - 4;
    box.scrollTo({ left: dir > 0 && atEnd ? 0 : box.scrollLeft + dir * w, behavior: 'smooth' });  // Next wraps back to the start
  };
  document.getElementById('newsnext').onclick = () => step(1);
  document.getElementById('newsprev').onclick = () => step(-1);
}

const REGIONS = { AL: 'Alabama', AK: 'Alaska', AZ: 'Arizona', AR: 'Arkansas', CA: 'California', CO: 'Colorado', CT: 'Connecticut', DE: 'Delaware',
  DC: 'Washington DC', FL: 'Florida', GA: 'Georgia', HI: 'Hawaii', ID: 'Idaho', IL: 'Illinois', IN: 'Indiana', IA: 'Iowa', KS: 'Kansas', KY: 'Kentucky',
  LA: 'Louisiana', ME: 'Maine', MD: 'Maryland', MA: 'Massachusetts', MI: 'Michigan', MN: 'Minnesota', MS: 'Mississippi', MO: 'Missouri', MT: 'Montana',
  NE: 'Nebraska', NV: 'Nevada', NH: 'New Hampshire', NJ: 'New Jersey', NM: 'New Mexico', NY: 'New York', NC: 'North Carolina', ND: 'North Dakota',
  OH: 'Ohio', OK: 'Oklahoma', OR: 'Oregon', PA: 'Pennsylvania', RI: 'Rhode Island', SC: 'South Carolina', SD: 'South Dakota', TN: 'Tennessee',
  TX: 'Texas', UT: 'Utah', VT: 'Vermont', VA: 'Virginia', WA: 'Washington', WV: 'West Virginia', WI: 'Wisconsin', WY: 'Wyoming',
  ON: 'Ontario', QC: 'Quebec', BC: 'British Columbia', AB: 'Alberta', MB: 'Manitoba', SK: 'Saskatchewan', NS: 'Nova Scotia', NB: 'New Brunswick' };
const ABBR = Object.fromEntries(Object.entries(REGIONS).map(([k, v]) => [v.toLowerCase(), k]));
// "Philadelphia, PA" also matches "Pennsylvania", and "Chicago, Illinois" also matches "IL"
function placeText(e) {
  const raw = [e.v, e.l].filter(Boolean).join(' ');
  const extra = [];
  for (const m of raw.matchAll(/,\s*([A-Z]{2})\b/g)) if (REGIONS[m[1]]) extra.push(REGIONS[m[1]]);
  for (const [full, ab] of Object.entries(ABBR)) if (raw.toLowerCase().includes(full)) extra.push(ab);
  return (raw + ' ' + extra.join(' ')).toLowerCase();
}
function locMatch(e, q) {
  const hay = placeText(e);
  return q.toLowerCase().split(/[\s,]+/).filter(Boolean).every(w => w.length === 2 ? new RegExp(`\\b${w}\\b`).test(hay) : hay.includes(w));
}

function shows(_, q) {
  const y = q.y || D.index.years[0];
  const c = q.c || 'All';
  const keep = e => c === 'All' || (c === 'Other' ? !['PPV', 'Dynamite', 'Collision', 'Rampage', 'Special'].includes(e.c) : e.c === c);
  const lq = (q.loc || '').trim();
  const list = D.index.events.filter(e => (lq ? locMatch(e, lq) : e.d.startsWith(y)) && keep(e) && !zhParent(e.id));
  const link = (yy, cc) => `#/shows?y=${yy}&c=${encodeURIComponent(cc)}${lq ? '&loc=' + encodeURIComponent(lq) : ''}`;
  const places = lq ? [...new Set(list.map(e => e.v).filter(Boolean))].slice(0, 5) : [];
  $app.innerHTML = `<h1>Results</h1>
    <form id="locf" class="locsearch"><input class="search" id="locq" placeholder="Search a city, venue or state…" value="${esc(lq)}" enterkeyhint="search">
      ${lq ? `<a class="btn" href="#/shows?y=${y}&c=${encodeURIComponent(c)}">Clear</a>` : ''}</form>
    ${lq ? `<div class="muted small">${list.length} show${list.length === 1 ? '' : 's'} matching “${esc(lq)}”${places.length ? ' · venues: ' + places.map(esc).join(', ') : ''}</div>` : `<div class="chips">${D.index.years.map(yy => `<a href="${link(yy, c)}" class="${yy === y ? 'on' : ''}">${yy}</a>`).join('')}</div>`}
    <div class="chips">${CATS.map(cc => `<a href="${link(y, cc)}" class="${cc === c ? 'on' : ''} show-${cc}">${cc}</a>`).join('')}</div>
    <div class="card">${list.slice(0, 400).map(e => `<a class="row" href="#/e/${e.id}">${dateBox(e.d)}<div class="grow">
      <div class="ellipsis">${esc(e.n)}</div><div class="muted small ellipsis">${chip(e.c)} ${esc([lq ? e.v : null, e.l].filter(Boolean).join(', ') || '')}${lq ? ' · ' + e.d.slice(0, 4) : ''}${zhOf(e.id) ? ' · + Zero Hour' : ''}</div></div>${logoImg(e.lg, 'rowlogo')}</a>`).join('') || '<div class="empty">No shows here.</div>'}</div>`;
  document.getElementById('locf').addEventListener('submit', ev => {
    ev.preventDefault();
    const v = document.getElementById('locq').value.trim();
    location.hash = v ? `#/shows?c=${encodeURIComponent(c)}&loc=${encodeURIComponent(v)}` : `#/shows?y=${y}&c=${encodeURIComponent(c)}`;
  });
}

function faces(m) {
  const sides = m.ids.filter(x => x.length);
  if (!sides.length) return '';
  const many = sides.flat().length > 10;
  return `<div class="faces">${sides.map(side => `<div class="faceset">${side.slice(0, many ? 3 : 6).map(id => avatar(id)).join('')}${many && side.length > 3 ? `<span class="more">+${side.length - 3}</span>` : ''}</div>`).join('<span class="vsdot">vs</span>')}</div>`;
}
const withLine = (m, i) => m.mgr?.[i] ? `<div class="with">with ${label(m.mgr[i])}</div>` : '';

function matchHtml(m) {
  const forShot = /\bfor an? (?:[\w'’ ]+ )?(?:match|shot|opportunity)\b|eliminator|contender/i.test(m.type || '');  // not a title match itself
  const belt = m.title && !forShot ? `<span class="belt">${esc(m.title)}</span> ` : '';
  const rest = m.title && !forShot ? m.type.replace(m.title, '').replace(m.title.replace(/Title$/, 'Championship'), '').replace(/^\s*(Match)?\s*[:–-]?\s*/i, '').trim() : m.type;
  let body;
  if (m.res === 'W') {
    body = `<div class="winner">${label(m.sides[0])}</div>${withLine(m, 0)}<div class="def">def.</div><div class="loser">${m.sides.slice(1).map((x, i) => label(x) + withLine(m, i + 1)).join('<br>')}</div>`;
  } else {
    body = m.sides.map((x, i) => `<div class="side">${label(x)}</div>${withLine(m, i)}`).join('<div class="vs">vs.</div>');
  }
  const meta = [m.res === 'D' ? esc(m.method || 'Draw') : (m.method ? 'by ' + esc(m.method) : ''), m.time ? esc(m.time) : '', m.tc ? '<span class="tc">TITLE CHANGE</span>' : '',
    m.inferred && m.res === 'W' ? '<span class="chip auto" title="Winner read automatically from AEW\'s play-by-play recap; not confirmed by a second source, so not counted in records">auto-read</span>' : '',
    m.res === 'O' ? '<span class="muted">Result not recorded</span>' : '',
    m.mod && m.res !== 'U' ? '<span class="chip modok" title="Result entered by the site\'s moderator">✓ confirmed</span>' : ''].filter(Boolean);
  return `<div class="match">${belt || rest ? `<div class="mtype">${belt}${esc(rest)}</div>` : ''}${faces(m)}${body}${meta.length ? `<div class="meta">${meta.join(' · ')}</div>` : ''}</div>`;
}

// promos, appearances, interviews… announced for a coming show
const SEG_ICON = { Promo: '🎤', 'Face to face': '⚡', Interview: '🎙️', Ceremony: '🎉', Return: '↩️', 'Contract signing': '✍️', 'In action': '🤼', Announcement: '📢', Appearance: '⭐' };
function segsHtml(x) {
  const segs = x?.segs || [], also = x?.also || [];
  if (!segs.length && !also.length) return '';
  return `<div class="segs">${segs.map(g => `<div class="seg"><div class="segi" aria-hidden="true">${SEG_ICON[g.kind] || '⭐'}</div>
      <div class="grow"><div class="mtype">${esc(g.kind)}</div><div>${label(g.text)}</div>${g.url ? `<a class="small muted" href="${esc(g.url)}" target="_blank" rel="noopener">Details on AEW.com ↗</a>` : ''}</div>
      <div class="segf">${(g.ids || []).slice(0, 3).map(i => avatar(i, 'mini', false)).join('')}</div></div>`).join('')}
    ${also.length ? `<div class="seg"><div class="segi" aria-hidden="true">📍</div><div class="grow"><div class="mtype">Also advertised</div><div>${label(also.map(i => `{${i}}`).join(', '))}</div></div></div>` : ''}</div>`;
}
const cardCount = a => [[a.card?.length, 'match', 'matches'], [a.segs?.length, 'segment', 'segments']].filter(x => x[0]).map(([n, o, m]) => `${n} ${n === 1 ? o : m}`).join(' · ') || 'Advertised';

// a PPV's Zero Hour pre-show lives on the PPV's page
const zhParent = id => /-zero-hour$/.test(id) && D.index.events.find(x => x.id === id.replace(/-zero-hour$/, '')) ? id.replace(/-zero-hour$/, '') : null;
const zhOf = id => D.index.events.find(x => x.id === `${id}-zero-hour`);

async function eventView([id], q = {}) {
  if (q.edit && modToken()) return modEdit(id);
  const parent = zhParent(id);
  if (parent) {
    history.replaceState(null, '', `#/e/${parent}`);
    await eventView([parent], { zh: 1 });
    document.getElementById('zerohour')?.scrollIntoView({ block: 'start' });
    return;
  }
  const e = await getEvent(id);
  const acc = e?.accent || D.shows[e?.cat]?.colors?.[0];
  if (acc) $app.style.setProperty('--accent', acc);
  if (!e) { $app.innerHTML = '<div class="empty">Show not found.</div>'; return; }
  const zhIdx = zhOf(e.id);
  const zh = zhIdx ? await getEvent(zhIdx.id).catch(() => null) : null;
  const zhHtml = zh ? `<h2 id="zerohour">Zero Hour <span class="muted small" style="text-transform:none;letter-spacing:0">· pre-show</span></h2>
    <div class="card zerohour">${zh.matches.length ? zh.matches.map(matchHtml).join('') : '<div class="empty">Nothing announced yet.</div>'}</div>
    ${modToken() ? `<a class="btn gold" href="#/e/${esc(zh.id)}?edit=1">✎ Edit Zero Hour results</a>` : ''}` : '';
  $app.innerHTML = `${header(e)}
    ${zhHtml}
    ${e.upcoming ? `<h2>${zh ? 'Main card' : 'Announced card'}</h2>` : `<h2>${zh ? 'Main show' : 'Results'}</h2>`}
    ${(zh ? [...e.matches, ...zh.matches] : e.matches).some(m => m.inferred) ? `<div class="muted small">Results marked <span class="chip auto">auto-read</span> were read automatically from AEW's play-by-play recap and haven't been confirmed by a second source yet, so they aren't counted in records. New shows are usually confirmed within a day or two.</div>` : ''}
    <div class="card">${e.matches.length ? e.matches.map(matchHtml).join('') : `<div class="empty">${e.upcoming ? 'No matches announced yet.' : 'Nothing announced yet.'}</div>`}</div>
    ${e.upcoming && segsHtml(e) ? `<h2>Promos &amp; appearances</h2><div class="card">${segsHtml(e)}</div>` : ''}
    ${modToken() ? `<a class="btn gold" href="#/e/${esc(e.id)}?edit=1">✎ Edit results</a>` : ''}
    <div id="ccbox"></div>
    <div class="foot">${sourceLink(e)}</div>`;
  ccOnShow(e).catch(() => {});
}

// Continental Classic: on a show with tournament matches, the standings and grid as they stood after it
async function ccOnShow(e) {
  if (!/^(11|12|01)/.test(e.date.slice(5))) return;
  const hasCC = e.matches.some(m => /continental classic|\bC2\b|gold league|blue league/i.test(m.type || ''));
  if (e.cat === 'Pre-show' && !hasCC) return;
  const cc = D.cc = await (D.cc ||= tryJ('data/cc.json'));
  const y = cc?.years?.find(y => y.matches?.some(m => m.d === e.date));
  const box = document.getElementById('ccbox');
  if (!y || !box) return;
  const done = y.matches.filter(m => m.d <= e.date && !m.pending);
  const today = y.matches.filter(m => m.d === e.date);
  const leagueStageOver = !y.matches.some(m => (m.st === 'G' || m.st === 'B') && m.d > e.date);
  const stageLine = today.some(m => m.st === 'F') ? 'the final' : today.some(m => m.st === 'SF') ? 'the semifinals' : null;
  const html = y.leagues.map(lg => {
    const L = lg.name[0].toUpperCase(), col = LEAGUE_COLOR(lg.name);
    const ms = done.filter(m => m.st === L);
    const tab = new Map(lg.rows.map(r => [r.id, { id: r.id, name: r.name, pts: 0, rec: [0, 0, 0] }]));
    const cell = new Map(), now = new Set();
    for (const m of ms) {
      const [a, b] = m.ids;
      for (const [me, opp] of [[a, b], [b, a]]) {
        const t = tab.get(me); if (!t) continue;
        const r = m.draw ? 'D' : m.w === me ? 'W' : 'L';
        t.rec[{ W: 0, L: 1, D: 2 }[r]]++;
        t.pts += r === 'W' ? 3 : r === 'D' ? 1 : 0;
        cell.set(me + '|' + opp, { r, t: m.t });
        if (m.d === e.date) now.add(me + '|' + opp);
      }
    }
    if (leagueStageOver) for (const r of lg.rows) if (r.pts != null) tab.get(r.id).pts = r.pts;  // official totals (count walkovers)
    const rows = [...tab.values()].sort((p, q) => q.pts - p.pts || q.rec[0] - p.rec[0] || ccName(p.id).localeCompare(ccName(q.id)));
    const fought = new Set(today.filter(m => m.st === L).flatMap(m => m.ids));
    const standings = rows.map((r, i) => `<a class="row ccrow ${fought.has(r.id) ? 'q' : ''}" href="#/w/${esc(r.id)}" style="--lc:${col}">
        <div class="ccpos">${i + 1}</div>${avatar(r.id, 'mini', false)}<div class="grow"><div class="ellipsis">${esc(ccName(r.id, r.name))}</div>
        <div class="muted small">${r.rec[0]}W ${r.rec[1]}L${r.rec[2] ? ` ${r.rec[2]}D` : ''}${fought.has(r.id) ? ' · wrestled tonight' : ''}</div></div>
        <div class="ccpts">${r.pts}<small>pts</small></div></a>`).join('');
    const ids = lg.rows.map(r => r.id);
    const short = id => (lg.short && lg.cols ? lg.short[lg.cols.indexOf(id)] : null) || ccName(id).split(' ').slice(-1)[0];
    const grid = `<div class="ccgrid"><table><tr><th class="corner" style="color:${col}">${esc(lg.name.replace(/ League/i, ''))}</th>${ids.map(id => `<th>${avatar(id, 'mini', false)}<div>${esc(short(id))}</div></th>`).join('')}<th>Pts</th></tr>
      ${ids.map(me => `<tr><th class="rowh">${avatar(me, 'mini', false)}<span>${esc(short(me))}</span></th>${ids.map(opp => {
        if (me === opp) return '<td class="self"></td>';
        const c = cell.get(me + '|' + opp);
        if (!c) return '<td class="tbd" title="Not wrestled yet">·</td>';
        return `<td class="${c.r}${now.has(me + '|' + opp) ? ' now' : ''}" title="${esc(`${ccName(me)} ${c.r === 'W' ? 'beat' : c.r === 'L' ? 'lost to' : 'drew with'} ${ccName(opp)}`)}"><b>${c.r}</b>${c.t ? `<small>${esc(c.t)}</small>` : ''}</td>`;
      }).join('')}<td class="ptscol">${tab.get(me).pts}</td></tr>`).join('')}</table></div>`;
    return `<h3 style="color:${col};margin:14px 0 6px">${esc(lg.name)}</h3><div class="card">${standings}</div>${grid}`;
  }).join('');
  box.innerHTML = `<h2>Continental Classic ${y.year}</h2>
    <div class="muted small">${stageLine ? `League standings going into ${stageLine}.` : leagueStageOver ? 'Final league standings.' : 'Standings after this show. Results from tonight are outlined.'} <a href="#/cc?y=${y.year}">Full tournament</a></div>${html}`;
}

function placeLink(e) {
  const city = (e.loc || '').split(',')[0].trim();
  const txt = esc([e.venue, e.loc].filter(Boolean).join(' · '));
  return city ? `<a class="placelink" href="#/shows?loc=${encodeURIComponent(city)}" title="Every show in ${esc(city)}">📍 ${txt}</a>` : txt;
}

function header(e) {
  const meta = `<div class="kicker">${fmtDate(e.date, { weekday: 1 })} ${chip(e.cat)}</div>
    <h1>${esc(e.name)}</h1><div class="muted small">${placeLink(e)}</div>`;
  if (!e.poster) return `<div class="titlecard cat-${esc(e.cat)}${e.banner ? ' has-banner' : ''}" ${e.banner ? `style="background-image:linear-gradient(180deg, rgba(11,11,13,.25), rgba(11,11,13,.92)), url('${esc(e.banner)}')"` : ''}>${logoImg(e.logo, 'tc-logo')}<div class="tc-name">${esc(e.name.replace(/^AEW /, ''))}</div>
    <div class="tc-sub">${fmtDate(e.date, { weekday: 1 })} ${chip(e.cat)}</div><div class="tc-sub">${placeLink(e)}</div></div>`;
  if (e.poster) return `<div class="card hero"><img src="${esc(e.poster)}" alt="" referrerpolicy="no-referrer" onerror="this.remove()"><div class="body">${meta}</div></div>`;
  return `<div class="titlecard cat-${esc(e.cat)}">${logoImg(e.logo, 'tc-logo')}<div class="tc-name">${esc(e.name.replace(/^AEW /, ''))}</div>
    <div class="tc-sub">${fmtDate(e.date)}${e.loc ? ' · ' + esc(e.loc) : ''}</div></div>${meta}`;
}

function upcoming() {
  const up = nextShows();
  $app.innerHTML = `<h1>Upcoming</h1>` + (up.map(s => {
    const a = s.aew?.[0];
    const live = modToken() && s.date >= ydayIso() && s.date <= todayIso();
    const cards = s.cards.map(c => D.ov.events[c.id] && !c.done ? applyOv({ ...c, date: s.date }, D.ov.events[c.id]) : c).map(c => c.done
      ? `<a class="btn" href="#/e/${c.id}">${esc(c.name)} — results</a>`
      : `<div style="margin-top:10px">${logoImg(c.logo, 'cardlogo')}<div class="kicker">${esc(c.name)} ${chip(c.cat)}</div>${(c.matches || []).length ? c.matches.map(matchHtml).join('') : '<div class="muted small">No matches announced yet.</div>'}${segsHtml(c)}${c.wiki ? `<div class="meta">${sourceLink(c)}</div>` : ''}${live ? `<a class="btn gold" href="#/e/${esc(c.id)}?edit=1">✎ Enter results</a>` : ''}</div>`).join('')
      + (!s.cards.length ? (s.aew || []).filter(a => a.card?.length || segsHtml(a)).map(a => `<div style="margin-top:10px"><div class="kicker">Announced · <a href="#/e/${esc(schedId(a))}">${cardCount(a)}</a></div>${(a.card || []).map(matchHtml).join('')}${segsHtml(a)}</div>`).join('') : '')
      + (live && !s.cards.length ? (s.aew || []).map(a => `<a class="btn gold" href="#/e/${esc(schedId(a))}?edit=1">✎ Enter results: ${esc(a.name)}</a>`).join('') : '');
    const banners = (s.aew || []).filter(x => x.poster).map(x => `<a href="#/e/${esc(schedId(x))}"><img class="upbanner" src="${esc(x.poster)}" alt="${esc(x.name)}" loading="lazy" referrerpolicy="no-referrer" onerror="this.remove()"></a>`).join('');
    return `<div class="card">
      ${banners}
      <div class="kicker">${fmtDate(s.date, { weekday: 1 })}${a?.time ? ' · ' + esc(a.time) : ''}${a?.on?.length ? ' · ' + esc(a.on.join(' & ')) : ''}</div>
      <h3 style="margin:4px 0 2px">${esc(showTitle(s))}</h3>
      <div class="muted small">${esc([a?.venue, a?.city].filter(Boolean).join(' · ') || s.cards[0]?.loc || '')}</div>
      ${cards}
      ${a?.url ? `<div class="meta"><a class="btn" href="${esc(a.url)}" target="_blank" rel="noopener">Event page</a>${a.tickets ? `<a class="btn gold" href="${esc(a.tickets)}" target="_blank" rel="noopener">Tickets</a>` : ''}</div>` : ''}
    </div>`;
  }).join('') || '<div class="empty">No upcoming shows found yet.</div>') + footer();
}

const ROLES = ['Wrestlers', 'Men', 'Women', 'Tag team', 'Trio', 'Faction', 'Managers', 'Referees', 'Broadcast Team', 'Coaches'];
const ROLE_LABEL = { Wrestlers: 'All wrestlers', 'Tag team': 'Tag teams', Trio: 'Trios', Faction: 'Factions' };
const TEAM_TYPES = ['Tag team', 'Trio', 'Faction'];
const isWrestler = r => !['Broadcast Team', 'Referees', 'Coaches', 'Managers'].includes(r.role) && !r.team;

function teamTile(k, t) {
  return `<a class="tile team" href="#/t/${k}"><div class="teamfaces">${t.core.slice(0, 4).map(id => avatar(id, 'face', false)).join('')}</div>
    <div class="cap">${esc(t.name)}<small>${esc(t.type)} · ${t.rec[0]}-${t.rec[1]}${t.rec[2] ? '-' + t.rec[2] : ''}</small></div></a>`;
}

function roster(_, q) {
  const tab = q.s === 'inactive' ? 'inactive' : 'active';
  const roles = tab === 'active' ? ROLES : ['Wrestlers', 'Men', 'Women', 'Tag team', 'Trio', 'Faction', 'Managers', 'Retired', 'R.I.P.'];
  const role = roles.includes(q.f) ? q.f : 'Wrestlers';
  const nActive = D.roster.active.filter(isWrestler).length;
  const link = (s2, f) => `#/roster?${s2 === 'inactive' ? 's=inactive&' : ''}f=${encodeURIComponent(f)}`;
  $app.innerHTML = `<h1>Roster</h1>
    <div class="chips"><a href="#/roster" class="${tab === 'active' ? 'on' : ''}">Active (${nActive})</a>
      <a href="#/roster?s=inactive" class="${tab === 'inactive' ? 'on' : ''}">Inactive (${D.roster.former.length})</a></div>
    <div class="chips">${roles.map(r => `<a href="${link(tab, r)}" class="${r === role ? 'on' : ''}">${ROLE_LABEL[r] || r}</a>`).join('')}</div>
    ${tab === 'inactive' ? `<div class="muted small">People with AEW PPV matches on record who aren't on AEW's current roster, including guests from other promotions.</div>` : ''}
    <input class="search" placeholder="Filter…" id="f">
    <div id="g"></div>`;
  const gender = id => D.member[id]?.role;
  const draw = f => {
    const k = f.toLowerCase();
    const g = document.getElementById('g');
    if (TEAM_TYPES.includes(role)) {
      const list = Object.entries(D.teams).filter(([, t]) => t.type === role && t.active === (tab === 'active') && t.name.toLowerCase().includes(k))
        .sort((a, b) => (b[1].last || '').localeCompare(a[1].last || ''));
      g.className = 'grid';
      g.innerHTML = list.map(([key, t]) => teamTile(key, t)).join('') || '<div class="empty">Nobody here.</div>';
    } else if (tab === 'active') {
      // team cards (Young Bucks, a trios team…) are left out: their members have their own cards
      const isTeamCard = x => x.team || (x.wid && D.teams[x.wid]);
      const list = D.roster.active.filter(x => !isTeamCard(x) && (role === 'Wrestlers' ? isWrestler(x) : x.role === role) && x.name.toLowerCase().includes(k))
        .map((x, i) => [x, i]).sort((a, b) => champRank(a[0]) - champRank(b[0]) || a[1] - b[1]).map(([x]) => x);
      g.className = 'grid';
      g.innerHTML = list.map(x => {
        const href = x.wid ? `#/w/${x.wid}` : x.team ? `#/t/${x.team}` : x.url;
        const ext = !x.wid && !x.team;
        return `<a class="tile" href="${esc(href)}" ${ext ? 'target="_blank" rel="noopener"' : ''}>
          ${x.img ? `<img src="${esc(x.img)}" alt="" loading="lazy" referrerpolicy="no-referrer" onerror="this.outerHTML='<div class=&quot;noimg&quot;>${initials(x.name)}</div>'">` : `<div class="noimg">${initials(x.name)}</div>`}
          <div class="cap">${esc(x.name)}${x.wid ? badge(x.wid) : ''}${x.champ ? champText(x.champ) : x.sub ? `<small>${esc(x.sub)}</small>` : ''}</div></a>`;
      }).join('') || '<div class="empty">Nobody here.</div>';
    } else {
      const want = (r, id) => role === 'Retired' ? D.status[id]?.retired && !D.status[id]?.died : role === 'R.I.P.' ? !!D.status[id]?.died
        : role === 'Wrestlers' ? r !== 'Managers' : role === 'Managers' ? r === 'Managers' : false;
      // gender for inactive people comes from their tag partners' / opponents' divisions isn't known, so Men/Women use AEW's list only
      const list = D.roster.former.filter(x => x[1].toLowerCase().includes(k) && (want(x[7], x[0]) || (['Men', 'Women'].includes(role) && x[8] === role))).slice(0, 400);
      g.className = 'card';
      g.innerHTML = list.map(([id, n, w, l, d, first, last, r]) => `<a class="row" href="#/w/${id}">
          ${D.portrait[id] ? avatar(id, 'avatar', false) : `<div class="avatar">${initials(n)}</div>`}<div class="grow"><div class="ellipsis">${esc(n)}${badge(id)}</div>
          <div class="muted small">${r === 'Managers' ? 'Manager · last seen' : 'Last AEW match'} ${fmtDate(last)}${w + l + d ? ` · ${w}-${l}-${d}` : ''}</div></div></a>`).join('') || '<div class="empty">Nobody here.</div>';
    }
  };
  document.getElementById('f').addEventListener('input', ev => draw(ev.target.value));
  draw('');
}

async function teamView([key]) {
  const t = D.teams[key];
  if (!t) { $app.innerHTML = '<div class="empty">Team not found.</div>'; return; }
  const others = t.members.filter(x => !t.core.includes(x));
  $app.innerHTML = `<div class="teamhead">${t.img ? `<img class="portrait" src="${esc(t.img)}" alt="" referrerpolicy="no-referrer" onerror="this.remove()">` : `<div class="teamfaces big">${t.core.slice(0, 4).map(id => avatar(id, 'face', false)).join('')}</div>`}
    <div><h1>${esc(t.name)}</h1><span class="chip ${t.active ? 'on-roster' : ''}">${t.active ? 'Active' : 'Inactive'} ${esc(t.type.toLowerCase())}</span>
    <div class="muted small" style="margin-top:4px">${t.first.slice(0, 4)}${t.last.slice(0, 4) !== t.first.slice(0, 4) ? '–' + t.last.slice(0, 4) : ''}</div></div></div>
    <div class="stats"><div class="stat w"><b>${t.rec[0]}</b><span>Wins</span></div><div class="stat l"><b>${t.rec[1]}</b><span>Losses</span></div>
      <div class="stat"><b>${t.rec[2]}</b><span>Draws</span></div><div class="stat"><b>${t.m.length}</b><span>PPV matches</span></div></div>
    <h2>Members</h2><div class="card">${t.core.map(id => `<a class="row" href="#/w/${id}">${avatar(id, 'mini', false)}<div class="grow">${esc(name(id))}</div>${D.member[id] ? '<span class="chip on-roster">Active</span>' : ''}</a>`).join('')}
      ${others.length ? `<div class="muted small" style="padding-top:10px">Also teamed: ${others.map(id => wlink(id)).join(', ')}</div>` : ''}</div>
    ${(t.rivals || []).length ? `<h2>Rivals</h2><div class="card">${t.rivals.map(r => `<a class="row" href="#/t/${r.id}"><div class="grow"><div>${esc(D.teams[r.id]?.name || r.id)}</div>
      <div class="muted small">${r.n} matches · last ${fmtDate(r.last)}</div></div><b class="small">${r.rec.join('-')}</b></a>`).join('')}</div>` : ''}
    <h2>Matches</h2><div class="card" id="recent"><div class="loading">Loading…</div></div>
    ${t.url ? `<div class="foot"><a href="${esc(t.url)}" target="_blank" rel="noopener">AEW profile</a></div>` : ''}`;
  const rows = await matchRows(t.m.slice(0, 30), t.core[0]);
  const el = document.getElementById('recent');
  if (el) el.innerHTML = rows || '<div class="empty">—</div>';
}

function search(_, q) {
  $app.innerHTML = `<h1>Search</h1><input class="search" placeholder="Wrestler name…" id="s" autofocus value="${esc(q.q || '')}"><div class="card" id="res"></div>`;
  const all = Object.entries(D.w);
  const draw = v => {
    const k = v.trim().toLowerCase();
    const hits = k.length < 2 ? [] : all.filter(([, w]) => w[0].toLowerCase().includes(k))
      .sort((a, b) => (b[1][1] + b[1][2] + b[1][3]) - (a[1][1] + a[1][2] + a[1][3])).slice(0, 40);
    document.getElementById('res').innerHTML = hits.map(([id, w]) => `<a class="row" href="#/w/${id}">
      <div class="grow"><div>${esc(w[0])}</div><div class="muted small">${w[1]}-${w[2]}-${w[3]} in AEW</div></div></a>`).join('') || `<div class="empty">${k.length < 2 ? 'Type at least 2 letters.' : 'No matches.'}</div>`;
    document.querySelectorAll('#res a').forEach(a => { if (q.vs) a.href = `#/h2h/${q.vs}/${a.getAttribute('href').split('/')[2]}`; });
  };
  const s = document.getElementById('s');
  s.addEventListener('input', ev => draw(ev.target.value));
  draw(s.value); s.focus();
}

function recBlock(r) {
  const t = r[0] + r[1] + r[2] || 1;
  return `<div class="bar"><i class="w" style="width:${100 * r[0] / t}%"></i><i class="l" style="width:${100 * r[1] / t}%"></i><i class="d" style="width:${100 * r[2] / t}%"></i></div>`;
}

// AEW champions first, in this title order
const CHAMP_ORDER = ['World', "Women's World", 'Unified', 'International', 'Continental', 'TNT', 'TBS', 'National', 'World Tag Team', "Women's World Tag Team", 'World Trios'];
const champRank = x => Math.min(...(x.champ || []).filter(c => c.startsWith('AEW ')).map(c => {
  const i = CHAMP_ORDER.indexOf(c.replace(/^AEW /, '').replace(/ Champion$/, ''));
  return i < 0 ? 50 : i;
}), 99);
const champText = list => list.map(c => `<small class="champline-txt${c.startsWith('ROH') ? ' roh' : ''}">${esc(c)}</small>`).join('');
const champTags = (list, big) => list.map(c => `<span class="champtag${c.startsWith('ROH') ? ' roh' : ''}${big ? ' big' : ''}">${c.startsWith('ROH') ? esc(c.replace(/^ROH /, '')) : '★ ' + esc(c.replace(/^AEW /, ''))}</span>`).join('');
const profTabs = (id, on) => `<div class="chips subtabs"><a href="#/w/${esc(id)}" class="${on === 'profile' ? 'on' : ''}">Profile</a><a href="#/w/${esc(id)}/timeline" class="${on === 'timeline' ? 'on' : ''}">Timeline</a></div>`;

async function wrestler([id, sub], q = {}) {
  if (sub === 'timeline') return wrestlerTimeline(id, q);
  const w = await wdetail(id);
  const nm = name(id);
  const p = portraitFor(id);
  const mem = D.member[id];
  const memorial = D.status[id]?.died ? ' memorial' : '';
  const img = p?.img ? `<img class="portrait${memorial}" src="${esc(p.img)}" alt="" referrerpolicy="no-referrer" onerror="this.outerHTML='<div class=&quot;portrait none&quot;>${initials(nm)}</div>'">` : `<div class="portrait none">${initials(nm)}</div>`;
  if (!w) {
    $app.innerHTML = `<div class="profile">${img}<div><h1>${esc(nm)}</h1>${mem?.sub ? `<div class="kicker">${esc(mem.sub)}</div>` : ''}</div></div><div class="empty">No AEW matches on record yet.</div>`;
    return;
  }
  const a = w.all;
  const last = (D.w[id] || [])[5];
  const st = D.status[id] || {};
  const legacy = st.died ? `<span class="chip rip">R.I.P.</span> <span class="muted small">Passed away ${st.died.length > 4 ? fmtDate(st.died) : st.died}</span><br>`
    : st.retired ? `<span class="chip retired">Retired</span> <span class="muted small">${st.retired.length > 4 ? fmtDate(st.retired) : st.retired}</span><br>` : '';
  const status = legacy + (st.died ? '' : mem ? `<span class="chip on-roster">Active roster${mem.role && !['Men', 'Women', 'Wrestlers'].includes(mem.role) ? ' · ' + esc(mem.role.replace(/s$/, '')) : ''}</span>` : `<span class="chip">Inactive</span>${last ? ` <span class="muted small">last AEW match ${fmtDate(last)}</span>` : ''}`);
  const champ = w.champ || mem?.champ;
  let html = `<div class="profile ${WRESTLER_STYLE[id] ? 'haswx' : ''}">${wxBand(id)}${img}<div><h1>${esc(nm)}</h1>${champ ? champ.map(c => `<div class="kicker${c.startsWith('ROH') ? ' roh' : ''}">${esc(c)}</div>`).join('') : mem?.sub ? `<div class="kicker">${esc(mem.sub)}</div>` : ''}<div style="margin:4px 0">${status}</div>
      <div class="muted small">${a[0] + a[1] ? pct(a) + '% win rate' : (w.managed ? 'Manager' : '')}</div></div></div>
    ${profTabs(id, 'profile')}
    ${themeLine(w, id)}
    ${a[0] + a[1] + a[2] ? `<div class="stats"><div class="stat w"><b>${a[0]}</b><span>Wins</span></div><div class="stat l"><b>${a[1]}</b><span>Losses</span></div>
      <div class="stat"><b>${a[2]}</b><span>Draws</span></div><div class="stat"><b>${a[0] + a[1] + a[2]}</b><span>Matches</span></div></div>
    ${recBlock(a)}
    <div class="card small"><div class="row"><div class="grow">PPV record</div><b>${w.ppv.join('-')}</b></div>
      ${Object.entries(w.year).map(([y, r]) => `<div class="row"><div class="grow">${y}</div><b>${r.join('-')}</b></div>`).join('')}</div>` : ''}
    ${reignsHtml(w.reigns)}
    ${teamsHtml(w.teams)}
    ${w.managed ? `<h2>As a manager</h2><div class="card small"><div class="row"><div class="grow">Matches at ringside</div><b>${w.managed.n}</b></div>
      <div class="row"><div class="grow">Clients' record</div><b>${w.managed.rec.join('-')}</b></div>
      ${w.managed.clients.map(([c, k]) => `<a class="row" href="#/w/${c}">${avatar(c, 'mini', false)}<div class="grow">${esc(name(c))}</div><span class="muted">${k}</span></a>`).join('')}</div>` : ''}
    ${w.managers?.length ? `<h2>Managed by</h2><div class="card small">${w.managers.map(([c, k]) => `<a class="row" href="#/w/${c}">${avatar(c, 'mini', false)}<div class="grow">${esc(name(c))}</div><span class="muted">${k} matches</span></a>`).join('')}</div>` : ''}
    ${a[0] + a[1] + a[2] ? `<h2>Recent matches</h2><div class="card" id="recent"><div class="loading">Loading…</div></div>` : ''}
    ${(w.feuds || []).length ? `<h2>Active feuds</h2>${w.feuds.map(f => feudCard(f, false)).join('')}` : ''}
    ${(w.rivals || []).length ? `<h2>Greatest rivals</h2><div class="card">${w.rivals.map(r => `<a class="row" href="#/h2h/${id}/${r.id}">${avatar(r.id, 'mini', false)}<div class="grow"><div>${esc(name(r.id))}${badge(r.id)}</div>
      <div class="muted small">${r.n} matches${r.singles ? ` (${r.singles} one-on-one)` : ''} · last ${fmtDate(r.last)}</div></div><b class="small">${r.rec.join('-')}</b></a>`).join('')}</div>` : ''}
    <h2>Most faced</h2><div class="card">${w.opp.map(([o, ww, l, d]) => `<a class="row" href="#/h2h/${id}/${o}"><div class="grow">${esc(name(o))}</div><span class="small muted">${ww}-${l}-${d}</span></a>`).join('') || '<div class="empty">—</div>'}
      <div class="row"><a class="btn gold" href="#/search?vs=${id}">Head-to-head with anyone…</a></div></div>
    ${w.partners.length ? `<h2>Top partners</h2><div class="card">${w.partners.map(([o, c]) => `<a class="row" href="#/w/${o}"><div class="grow">${esc(name(o))}</div><span class="small muted">${c} matches</span></a>`).join('')}</div>` : ''}
    <div class="foot"><a href="https://aewresults.com/wrestler/${esc(id)}/" target="_blank" rel="noopener">aewresults.com profile</a>${mem?.url ? ` · <a href="${esc(mem.url)}" target="_blank" rel="noopener">AEW profile</a>` : ''}${credit(p)}</div>`;
  $app.innerHTML = html;
  const rows = await matchRows(w.m.slice(0, 25), id);
  const el = document.getElementById('recent');
  if (el) el.innerHTML = rows || '<div class="empty">—</div>';
}

function credit(p) {
  return p?.src === 'c' && p.file ? `<br>Photo: <a href="https://commons.wikimedia.org/wiki/File:${encodeURIComponent(p.file)}" target="_blank" rel="noopener">Wikimedia Commons</a> (see file page for author &amp; license)` : '';
}

function reignsHtml(rs) {
  if (!rs?.length) return '';
  const days = r => Math.round(((r.end ? new Date(r.end) : new Date()) - new Date(r.date)) / 864e5);
  return `<h2>Title history</h2><div class="card">${rs.map(r => `<div class="row" style="cursor:pointer" onclick="location.hash='#/title/${tkey(r.title)}'"><span class="belt-ic">🏆</span><div class="grow">
    <div>${esc(r.title)}${r.end ? '' : ' <span class="chip on-roster">Current</span>'}</div>
    <div class="muted small">${fmtDate(r.date)} – ${r.end ? fmtDate(r.end) : 'now'} · ${days(r)} days${r.event ? ' · won at ' + esc(r.event) : ''}</div>
    ${r.with ? `<div class="muted small">with ${label(r.with)}</div>` : ''}</div></div>`).join('')}</div>`;
}

function teamsHtml(ts) {
  if (!ts?.length) return '';
  return `<h2>Factions &amp; teams</h2><div class="card">${ts.map(([t, n, first, last, mates, key]) => `<div class="row" onclick="if(D_teams['${key}'])location.hash='#/t/${key}'" style="cursor:pointer"><div class="grow">
    <div>${esc(t)}</div><div class="muted small">${first.slice(0, 4)}${last.slice(0, 4) !== first.slice(0, 4) ? '–' + last.slice(0, 4) : ''} · ${n} PPV match${n > 1 ? 'es' : ''}</div>
    <div class="faces" style="margin-top:6px">${mates.slice(0, 8).map(id => avatar(id)).join('')}</div></div></div>`).join('')}</div>`;
}

async function matchRows(refs, me) {
  const out = [];
  for (const [eid, idx, code] of refs) {
    const s = D.byId.get(eid); if (!s) continue;
    const ev = (await year(s.d.slice(0, 4)))[eid]; const m = ev?.matches[idx]; if (!m) continue;
    const mine = m.ids.findIndex(side => side.includes(me));
    const opp = m.sides.filter((_, i) => i !== mine).map(plain).join(' / ');
    out.push(`<a class="row" href="#/e/${eid}"><span class="badge ${code}">${code}</span><div class="grow">
      <div class="ellipsis">vs. ${esc(opp)}</div><div class="muted small ellipsis">${fmtDate(s.d)} · ${esc(s.n)}${m.tc ? ' · title change' : ''}</div></div></a>`);
  }
  return out.join('');
}

async function h2h([a, b]) {
  const [wa, wb] = await Promise.all([wdetail(a), wdetail(b)]);
  const ia = a, ib = b;
  const pa = portraitFor(a), pb = portraitFor(b);
  const pic = (p, id) => p?.img ? `<img class="portrait" style="width:100%;height:auto;aspect-ratio:4/5" src="${esc(p.img)}" alt="" referrerpolicy="no-referrer">` : `<div class="portrait none" style="width:100%;height:auto;aspect-ratio:4/5">${initials(name(id))}</div>`;
  const setB = new Set((wb?.m || []).map(([e, i]) => e + ':' + i));
  const shared = (wa?.m || []).filter(([e, i]) => setB.has(e + ':' + i));
  let rec = [0, 0, 0], team = [];
  const against = [];
  for (const ref of shared) {
    const [eid, idx, code] = ref;
    const s = D.byId.get(eid); const ev = (await year(s.d.slice(0, 4)))[eid]; const m = ev.matches[idx];
    const sa = m.ids.findIndex(x => x.includes(ia)), sb = m.ids.findIndex(x => x.includes(ib));
    if (sa === sb) { team.push(ref); continue; }
    against.push(ref);
    rec[{ W: 0, L: 1, D: 2 }[code]]++;
  }
  $app.innerHTML = `<h1>Head to head</h1>
    <div class="h2h"><a href="#/w/${a}">${pic(pa, a)}<div style="margin-top:6px;font-weight:600">${esc(name(a))}</div></a>
      <div><div class="big"><span style="color:var(--win)">${rec[0]}</span>–<span style="color:var(--loss)">${rec[1]}</span></div><div class="muted small">${rec[2]} draws</div></div>
      <a href="#/w/${b}">${pic(pb, b)}<div style="margin-top:6px;font-weight:600">${esc(name(b))}</div></a></div>
    <h2>Against each other</h2><div class="card">${await matchRows(against, ia) || '<div class="empty">Never faced each other in AEW.</div>'}</div>
    ${team.length ? `<h2>As partners (${team.length})</h2><div class="card">${await matchRows(team, ia)}</div>` : ''}`;
}

function sourceLink(e) {
  if (e.wiki) return `<a href="https://en.wikipedia.org/wiki/${encodeURIComponent(e.wiki.replace(/ /g, '_'))}" target="_blank" rel="noopener">View on Wikipedia</a>`;
  if (e.aew_url) return `<a href="${esc(e.aew_url)}" target="_blank" rel="noopener">Full recap on AEW.com</a>`;
  if (e.src === 'tsh') return `<a href="https://www.thesmackdownhotel.com/events-results/aew/aew-${e.cat.toLowerCase()}-${e.date.slice(0, 4)}" target="_blank" rel="noopener">Results from TheSmackDownHotel</a>`;
  if (e.date && e.src === 'aewresults') return `<a href="https://aewresults.com/${e.date.replace(/-/g, '/')}/" target="_blank" rel="noopener">View on aewresults.com</a>`;
  return '';
}

function footer() {
  const u = D.index.updated ? new Date(D.index.updated).toLocaleString() : '';
  return `<div class="foot">Results from <a href="https://www.allelitewrestling.com/news" target="_blank" rel="noopener">AEW.com</a> &amp; <a href="https://en.wikipedia.org/wiki/List_of_All_Elite_Wrestling_pay-per-view_events" target="_blank" rel="noopener">Wikipedia</a>, checked against <a href="https://www.thesmackdownhotel.com/events-results/aew/" target="_blank" rel="noopener">TheSmackDownHotel</a> · schedule &amp; photos from <a href="https://www.allelitewrestling.com" target="_blank" rel="noopener">AEW</a><br>Updated ${esc(u)} · <a href="#/mod">${modToken() ? 'Moderator ✓' : 'Moderator'}</a></div>`;
}

// ------------------------------------------------------------------ wrestler timeline

const TITLE_HUES = { 'AEW World Title': '#e8b931', "AEW Women's World Title": '#f472b6', 'AEW World Tag Team Title': '#4fa3ff', "AEW Women's World Tag Team Title": '#c084fc',
  'AEW World Trios Title': '#2dd4bf', 'AEW TNT Title': '#ff6b6b', 'AEW TBS Title': '#a78bfa', 'AEW International Title': '#3ecf8e', 'AEW Continental Title': '#ff9f43',
  'AEW National Title': '#60a5fa', 'AEW Unified Title': '#facc15' };
const dayN = d => Math.round(new Date(d + 'T12:00:00Z') / 864e5);
const dayIso = n => new Date(n * 864e5).toISOString().slice(0, 10);
function packRows(items, gap = 6) {  // items need .x0 .x1; sets .row, returns row count
  const ends = [];
  for (const it of items.sort((a, b) => a.x0 - b.x0)) {
    let r = ends.findIndex(e => e + gap <= it.x0);
    if (r < 0) { r = ends.length; ends.push(0); }
    ends[r] = it.x1; it.row = r;
  }
  return ends.length;
}
const evName = id => (D.byId.get(id)?.n || id.slice(11).replace(/-/g, ' ')).replace(/^AEW /, '');
const shortTitle = t => t.replace(/^AEW /, '').replace(/ Title$/, '');

async function wrestlerTimeline(id, q = {}) {
  const [w, cc] = await Promise.all([wdetail(id), D.cc ||= tryJ('data/cc.json')]);
  D.cc = await cc;
  const nm = name(id);
  const head = `<div class="profile mini-profile ${WRESTLER_STYLE[id] ? 'haswx' : ''}">${wxBand(id)}${avatar(id, 'face', false)}<div><h1>${esc(nm)}</h1><div class="muted small">Everything in AEW, left to right · scroll sideways</div></div></div>${profTabs(id, 'timeline')}`;
  if (!w?.tl?.length) { $app.innerHTML = head + '<div class="empty">No AEW matches on record yet.</div>'; return; }
  const tl = w.tl, today = todayIso();
  const active = !!D.member[id];
  const firstD = [tl[0][0], ...(w.reigns || []).map(r => r.date), ...(w.teams || []).map(t => t[2])].sort()[0];
  const lastD = active ? today : [tl[tl.length - 1][0], ...(w.reigns || []).map(r => r.end || today)].sort().pop();
  const d0 = dayN(firstD) - 25, d1 = dayN(lastD) + 8;
  const PX = Math.max(1.2, Math.min(7, 2600 / (d1 - d0))), LEFT = 96;
  const X = d => LEFT + (dayN(d) - d0) * PX;
  const W = LEFT + (d1 - d0) * PX + 12;
  let y = 0;
  const lanes = [];
  const lane = (label, h, inner, cls = '') => { lanes.push(`<div class="tlane ${cls}" style="height:${h}px;width:${W}px"><div class="tlabel">${label}</div>${inner}</div>`); y += h; };

  // axis
  let axis = '';
  for (let yy = +firstD.slice(0, 4); yy <= +lastD.slice(0, 4) + 1; yy++) {
    for (let mo = 1; mo <= 12; mo++) {
      const d = `${yy}-${String(mo).padStart(2, '0')}-01`;
      if (dayN(d) < d0 || dayN(d) > d1) continue;
      axis += mo === 1 ? `<div class="tyear" style="left:${X(d)}px" id="tly-${yy}">${yy}</div>` : PX * 30 > 26 ? `<div class="tmonth" style="left:${X(d)}px">${MONTHS[mo - 1][0]}</div>` : `<div class="ttick" style="left:${X(d)}px"></div>`;
    }
  }
  lane('', 26, axis, 'axis');

  // milestones
  const ms = [];
  const decided = tl.filter(t => 'WwLlD'.includes(t[3]));
  ms.push({ d: tl[0][0], icon: '🎬', t: `AEW debut · ${evName(tl[0][1])}`, href: `#/e/${tl[0][1]}` });
  const fw = tl.find(t => t[3] === 'W' || t[3] === 'w'); if (fw) ms.push({ d: fw[0], icon: '✅', t: 'First win', href: `#/e/${fw[1]}` });
  const fp = tl.find(t => t[4]); if (fp) ms.push({ d: fp[0], icon: '🎟️', t: `First PPV · ${evName(fp[1])}`, href: `#/e/${fp[1]}` });
  const fpw = tl.find(t => t[4] && (t[3] === 'W' || t[3] === 'w')); if (fpw && fpw !== fp) ms.push({ d: fpw[0], icon: '🎟️', t: 'First PPV win', href: `#/e/${fpw[1]}` });
  let wins = 0;
  for (const t of tl) if (t[3] === 'W' && [25, 50, 100, 150, 200, 300].includes(++wins)) ms.push({ d: t[0], icon: '💯', t: `${wins}th win`, href: `#/e/${t[1]}` });
  for (const r of w.reigns || []) ms.push({ d: r.date, icon: '★', t: `Won ${shortTitle(r.title)}${r.with ? ' (tag)' : ''}`, href: `#/title/${tkey(r.title)}`, gold: true });
  for (const yv of D.cc?.years || []) {
    const fin = yv.matches?.find(m => m.st === 'F');
    if (yv.winner === id) ms.push({ d: fin?.d || `${yv.year}-12-31`, icon: '🏆', t: `Won Continental Classic ${yv.year}`, href: `#/cc?y=${yv.year}`, gold: true });
    else if (yv.leagues?.some(l => l.rows.some(r => r.id === id))) ms.push({ d: (yv.matches?.find(m => m.ids.includes(id)) || {}).d || `${yv.year}-11-20`, icon: 'C²', t: `Continental Classic ${yv.year}`, href: `#/cc?y=${yv.year}` });
  }
  for (const th of w.music || []) if (th.from) ms.push({ d: th.from, icon: '🎵', t: `New theme: “${th.song}”${th.artist ? ` by ${th.artist}` : ''}${th.team ? ` (with ${th.team})` : ''}` });
  for (const m of ms) { m.x0 = X(m.d); m.x1 = m.x0 + 26 + m.t.length * 6.2; }
  const mRows = packRows(ms, 8);
  lane('Milestones', 12 + mRows * 26, ms.map(m => `<a class="tflag${m.gold ? ' gold' : ''}" ${m.href ? `href="${m.href}"` : ''} style="left:${m.x0}px;top:${6 + m.row * 26}px" title="${esc(fmtDate(m.d) + (m.approx ? ' (approx.)' : '') + ' · ' + m.t)}"><i>${m.icon}</i>${esc(m.t)}</a>`).join(''));

  // titles
  const rs = (w.reigns || []).map(r => ({ ...r, x0: X(r.date), x1: Math.max(X(r.end || today), X(r.date) + 8) }));
  if (rs.length) {
    const rows = packRows(rs, 2);
    const me = WRESTLER_STYLE[id];
    lane('Titles', 8 + rows * 30, rs.map(r => `<a class="tbar title ${wxClass(me)}" href="#/title/${tkey(r.title)}" style="left:${r.x0}px;width:${r.x1 - r.x0}px;top:${4 + r.row * 30}px;--c:${me?.c || TITLE_HUES[r.title] || '#e8b931'}" title="${esc(`${r.title} · ${fmtDate(r.date)} – ${r.end ? fmtDate(r.end) : 'now'}${r.with ? ' · ' + plain(r.with) : ''}`)}"><span>★ ${esc(shortTitle(r.title))}${r.n ? ` <small>#${esc(r.n)}</small>` : ''}</span></a>`).join(''));
  }

  // matches
  const RES_TXT = { W: 'Won', w: 'Won (auto-read)', L: 'Lost', l: 'Lost (auto-read)', D: 'Draw', '?': 'Result not recorded' };
  const dots = tl.map(t => { const sz = t[4] ? 14 : 10; const x0 = X(t[0]) - sz / 2; return { t, sz, x0, x1: x0 + sz }; });
  const drows = Math.min(packRows(dots, 1), 14);
  lane('Matches', 10 + drows * 15, dots.map(o => {
    const t = o.t, opp = t[6].map(name).join(', '), part = t[7].length ? ` with ${t[7].map(name).join(', ')}` : '';
    const tip = `${fmtDate(t[0])} · ${evName(t[1])}\n${RES_TXT[t[3]]}${opp ? ' vs. ' + opp : ''}${part}${t[5] ? '\n' + t[5] + ' match' : ''}`;
    return `<a class="tdot r${t[3] === '?' ? 'u' : t[3]}${t[5] ? ' tt' : ''}" href="#/e/${t[1]}" style="left:${o.x0}px;top:${5 + Math.min(o.row, 13) * 15 + (14 - o.sz) / 2}px;width:${o.sz}px;height:${o.sz}px" title="${esc(tip)}"></a>`;
  }).join(''));

  // form: rolling win % over the last 10 decided matches
  const pts = [];
  decided.forEach((t, i) => {
    const win = decided.slice(Math.max(0, i - 9), i + 1);
    const pctv = win.filter(z => z[3] === 'W' || z[3] === 'w').length / win.length;
    pts.push(`${X(t[0]).toFixed(1)},${(6 + (1 - pctv) * 44).toFixed(1)}`);
  });
  lane('Form<small>win % · last 10</small>', 56, `<svg class="tform" width="${W}" height="56"><line x1="${LEFT}" x2="${W}" y1="28" y2="28" class="mid"/><polyline points="${pts.join(' ')}"/></svg>`);

  // spans built from the match list: managers, partners, rivals
  const span = (key, get) => {
    const m = new Map();
    for (const t of tl) for (const k of get(t)) {
      const o = m.get(k) || { id: k, n: 0, w: 0, l: 0, first: t[0], last: t[0] };
      o.n++; o.last = t[0]; if (t[3] === 'W' || t[3] === 'w') o.w++; if (t[3] === 'L' || t[3] === 'l') o.l++;
      m.set(k, o);
    }
    return [...m.values()];
  };
  const bars = (label, list, cls, text, href, rowH = 26) => {
    if (!list.length) return;
    const items = list.map(o => ({ ...o, x0: X(o.first), x1: Math.max(X(o.last), X(o.first) + 6) }));
    for (const it of items) it.x1 = Math.max(it.x1, it.x0 + 18 + text(it).replace(/<[^>]+>/g, '').length * 6.4);
    const rows = packRows(items, 4);
    lane(label, 6 + rows * rowH, items.map(o => `<a class="tbar ${cls}" href="${href(o)}" style="left:${o.x0}px;width:${Math.max(X(o.last), o.x0 + 6) - o.x0}px;top:${4 + o.row * rowH}px" title="${esc(`${fmtDate(o.first)} – ${fmtDate(o.last)}`)}"><span>${text(o)}</span></a>`).join(''));
  };
  bars('Teams &amp; factions', (w.teams || []).map(t => ({ name: t[0], n: t[1], first: t[2], last: t[3], key: t[5] })), 'team',
    o => `${esc(o.name)} <small>${o.n}</small>`, o => `#/t/${esc(o.key)}`);
  bars('Tag partners', span('p', t => t[7]).filter(o => o.n >= 3).sort((a, b) => b.n - a.n).slice(0, 10), 'partner',
    o => `${esc(name(o.id))} <small>${o.w}-${o.l}</small>`, o => `#/w/${esc(o.id)}`);
  bars('Managers', span('m', t => t[8]).filter(o => o.id !== id), 'manager',
    o => `${esc(name(o.id))} <small>${o.n}</small>`, o => `#/w/${esc(o.id)}`);
  bars('Rivalries', span('o', t => t[6]).filter(o => o.n >= 3).sort((a, b) => b.n - a.n).slice(0, 10), 'rival',
    o => `vs ${esc(name(o.id))} <small>${o.w}-${o.l}</small>`, o => `#/h2h/${esc(id)}/${esc(o.id)}`);
  const themed = (w.music || []).filter(t => t.from);
  if (themed.length) bars('Themes', themed.map(t => ({ ...t, first: t.from, last: t.to || today })), 'theme',
    o => `🎵 ${esc(o.song)}`, () => `#/w/${esc(id)}/timeline?s=themes`);

  const years = [];
  for (let yy = +firstD.slice(0, 4); yy <= +lastD.slice(0, 4); yy++) years.push(yy);
  const totals = tl.reduce((a, t) => (a[t[3]] = (a[t[3]] || 0) + 1, a), {});
  $app.innerHTML = `${head}
    <div class="chips tlyears">${years.map(yy => `<a href="javascript:void 0" onclick="D.tlJump(${yy})">${yy}</a>`).join('')}<a href="javascript:void 0" onclick="D.tlJump('end')">Now</a></div>
    <div class="tlwrap" id="tlwrap"><div class="tlcanvas" style="width:${W}px">${lanes.join('')}</div></div>
    <div class="legend small tllegend"><span class="tdot rW"></span>win <span class="tdot rL"></span>loss <span class="tdot rD"></span>draw <span class="tdot rw"></span><span class="tdot rl"></span>auto-read <span class="tdot ru"></span>no result · big dot = PPV · gold ring = title match</div>
    <div class="stats"><div class="stat w"><b>${(totals.W || 0) + (totals.w || 0)}</b><span>Wins</span></div><div class="stat l"><b>${(totals.L || 0) + (totals.l || 0)}</b><span>Losses</span></div>
      <div class="stat"><b>${totals.D || 0}</b><span>Draws</span></div><div class="stat"><b>${(w.reigns || []).length}</b><span>Title reigns</span></div></div>
    <h2 id="themes">Theme songs in AEW</h2>
    ${themeSection(w, nm)}`;
  const wrap = document.getElementById('tlwrap');
  D.tlJump = yy => { const el = yy === 'end' ? null : document.getElementById('tly-' + yy); wrap.scrollTo({ left: el ? el.offsetLeft - LEFT - 10 : wrap.scrollWidth, behavior: 'smooth' }); };
  wrap.scrollLeft = wrap.scrollWidth;  // start at the most recent
  if (q.s === 'themes') setTimeout(() => document.getElementById('themes')?.scrollIntoView(), 50);
}
// "Aug 2024 – now", "2021 – 2024"
function themeDates(t) {
  const f = d => new Date(d + 'T12:00').toLocaleDateString('en-US', { month: 'short', year: 'numeric' });
  const span = (a, b) => !b ? `${f(a)} – now` : f(a) === f(b) ? f(a) : `${f(a)} – ${f(b)}`;
  return [[t.from, t.to], ...(t.also || [])].filter(x => x[0]).map(x => span(...x)).join('<br>');
}
const ytSearch = (nm, t) => `https://www.youtube.com/results?search_query=${encodeURIComponent(t.artist && !/rukus|ruckus/i.test(t.artist) ? `${t.song} ${t.artist.replace(/\(.*\)/, '')}` : `AEW ${nm} ${t.song} theme`)}`;
function themeLine(w, id) {
  const t = (w.music || []).find(x => x.main) || (w.music || []).find(x => x.from) || (w.music || []).find(x => x.kind === 'entrance');
  if (!t) return '';
  const n = w.music.filter(x => x.kind !== 'variant').length;
  return `<div class="card themeline"><div class="row theme"><div class="tnote">🎵</div><div class="grow"><div class="kicker">Entrance theme</div><b>${esc(t.song)}</b>${t.artist ? `<div class="muted small">by ${esc(t.artist)}</div>` : ''}${t.team ? `<div class="muted small">with ${esc(t.team)}</div>` : ''}</div>${t.yt ? `<button class="btn gold" onclick="D.playTheme(this,'${esc(t.yt)}')">▶ Play</button>` : `<a class="btn" href="${ytSearch(w.name, t)}" target="_blank" rel="noopener">Find it ↗</a>`}</div><a class="small" href="#/w/${esc(id)}/timeline?s=themes">${n > 1 ? `All ${n} themes` : 'Theme details'}</a></div>`;
}

function themeSection(w, nm) {
  const all = w.music || [], extra = all.filter(t => t.kind === 'variant');
  const dated = all.filter(t => t.from), rest = all.filter(t => !t.from && t.kind !== 'variant');
  const row = t => `<div class="row theme"><div class="tnote">${t.main ? '★' : '🎵'}</div><div class="grow"><b>${esc(t.song)}</b>
      ${t.now ? ' <span class="chip on-roster">In use</span>' : ''}${t.artist ? `<div class="muted small">by ${esc(t.artist)}</div>` : ''}
      ${t.team ? `<div class="muted small">with ${t.team_key ? `<a href="#/t/${esc(t.team_key)}">${esc(t.team)}</a>` : esc(t.team)}</div>` : ''}
      ${t.from ? `<div class="muted small">${themeDates(t)}</div>` : t.published ? `<div class="muted small">Released ${fmtDate(t.published)}</div>` : ''}${t.note ? `<div class="muted small">${esc(t.note)}</div>` : ''}${t.ver ? `<div class="muted small">${esc(t.ver)}</div>` : ''}</div>
      ${t.yt ? `<button class="btn gold" onclick="D.playTheme(this,'${esc(t.yt)}')">▶ Play</button>` : `<a class="btn" href="${ytSearch(nm, t)}" target="_blank" rel="noopener">Find it ↗</a>`}</div>`;
  if (!all.length) return '<div class="muted small">No AEW theme songs on record for this wrestler yet.</div>';
  const wiki = all.find(t => t.wiki)?.wiki;
  return `${dated.length ? `<div class="card">${dated.map(row).join('')}</div>` : ''}
    ${rest.length ? `${dated.length ? `<h3 class="small muted">${wiki ? '' : 'Also released by AEW Music'}</h3>` : ''}<div class="card">${rest.map(row).join('')}</div>` : ''}
    ${extra.length ? `<details class="card"><summary>Other versions (${extra.length}) · symphony, acoustic, 8-bit…</summary>${extra.map(row).join('')}</details>` : ''}
    <div class="foot">${dated.length ? 'Songs and dates from <a href="https://www.thesmackdownhotel.com/roster/wrestlers-entrance-themes" target="_blank" rel="noopener">TheSmackDownHotel</a>, limited to their time in AEW. ' : ''}Play buttons use official uploads from <a href="https://www.youtube.com/@aewmusic" target="_blank" rel="noopener">AEW Music</a>; the rest open a YouTube search.${wiki ? ` Songs from the <a href="https://prowrestling.fandom.com/wiki/${encodeURIComponent(wiki.replace(/ /g, '_'))}" target="_blank" rel="noopener">Pro Wrestling Wiki</a> (CC BY-SA).` : ''}</div>`;
}
D.playTheme = (btn, vid) => {
  const row = btn.closest('.theme');
  row.insertAdjacentHTML('afterend', `<div class="ytwrap"><iframe src="https://www.youtube-nocookie.com/embed/${encodeURIComponent(vid)}?autoplay=1" allow="autoplay; encrypted-media" allowfullscreen title="Theme song"></iframe></div>`);
  btn.remove();
};

// ------------------------------------------------------------------ Continental Classic

const LEAGUE_COLOR = n => /gold/i.test(n) ? '#e8b931' : /blue/i.test(n) ? '#4fa3ff' : '#9aa0a6';
const ccName = (id, fallback) => D.w[id]?.[0] || fallback || id;
async function ccView(_, q) {
  const cc = D.cc = await (D.cc ||= tryJ('data/cc.json'));
  if (!cc?.years?.length) { $app.innerHTML = '<h1>Continental Classic</h1><div class="empty">The tournament data arrives with the next update.</div>'; return; }
  const yr = +q.y || cc.years[0].year;
  const y = cc.years.find(x => x.year === yr) || cc.years[0];
  const who = (id, n) => `<a href="#/w/${esc(id)}">${esc(ccName(id, n))}</a>`;
  const mline = m => m.pending ? `${who(m.ids[0], m.names[0])} vs. ${who(m.ids[1], m.names[1])} <span class="muted">— not wrestled yet</span>` : m.draw ? `${who(m.ids[0], m.names[0])} drew with ${who(m.ids[1], m.names[1])}`
    : `${who(m.w, m.names[m.ids.indexOf(m.w)])} def. ${who(m.ids.find(i => i !== m.w), m.names[m.ids.findIndex(i => i !== m.w)])}${m.method ? ` <span class="muted">by ${esc(m.method)}</span>` : ''}`;
  // the knockout stage: one row per match, winner on the left with a face each side
  const brow = (m, stage) => {
    if (!m) return '';
    const [a, b] = m.w ? [m.w, m.ids.find(i => i !== m.w)] : m.ids;
    const nmOf = id => m.names[m.ids.indexOf(id)];
    const res = m.pending ? 'vs.' : m.draw ? 'drew' : 'def.';
    return `<div class="ccb ${stage === 'Final' ? 'final' : ''}">
      <div class="ccb-stage">${stage}</div>
      <div class="ccb-m">
        <a class="ccb-p ${m.w === a ? 'won' : ''}" href="#/w/${esc(a)}">${avatar(a, 'mini', false)}<span>${esc(ccName(a, nmOf(a)))}</span></a>
        <span class="ccb-res">${res}</span>
        <a class="ccb-p" href="#/w/${esc(b)}">${avatar(b, 'mini', false)}<span>${esc(ccName(b, nmOf(b)))}</span></a>
      </div>
      ${m.method ? `<div class="ccb-how">${esc(m.method.replace(/^./, c => c.toUpperCase()))}</div>` : m.pending ? '<div class="ccb-how">Not wrestled yet</div>' : ''}
    </div>`;
  };
  const knockout = `${brow(y.final, 'Final')}${y.semis.map(m => brow(m, 'Semifinal')).join('')}`;
  const summary = y.winner
    ? `<div class="card ccwin">
        <div class="ccwin-top">${avatar(y.winner, 'face', false)}<div><div class="kicker">🏆 ${y.year} winner</div><h2>${who(y.winner)}</h2>
          <div class="muted small">Continental Classic champion</div></div></div>
        <div class="ccbracket">${knockout}</div></div>`
    : `<div class="card ccwin"><div class="kicker">${y.year} · in progress</div>
        ${knockout ? `<div class="ccbracket">${knockout}</div>` : '<div class="small muted">League stage. The top of each league goes through.</div>'}</div>`;
  const leagues = y.leagues.map(lg => {
    const col = LEAGUE_COLOR(lg.name);
    const pos = new Map((lg.order || []).map((id, i) => [id, i]));
    const standings = lg.rows.map((r, i) => `<a class="row ccrow ${r.q ? 'q' : ''}" href="#/w/${esc(r.id)}" style="--lc:${col}">
        <div class="ccpos">${i + 1}</div>${avatar(r.id, 'mini', false)}<div class="grow"><div class="ellipsis">${esc(ccName(r.id, r.name))}${r.c ? ' <span class="muted small">(c)</span>' : ''}${r.out ? ' <span class="muted small">(injured)</span>' : ''}</div>
        <div class="muted small">${r.rec ? `${r.rec[0]}W ${r.rec[1]}L${r.rec[2] ? ` ${r.rec[2]}D` : ''}` : ''}${r.finish && r.finish !== 'League' ? ` · ${r.finish === 'Winner' ? '🏆 Winner' : r.finish === 'Qualified' ? 'Qualified' : 'Reached ' + r.finish.toLowerCase()}` : ''}</div></div>
        <div class="ccpts">${r.pts ?? '–'}<small>pts</small></div></a>`).join('');
    let grid = '';
    if (lg.grid?.length) {
      const head = `<tr><th class="corner" style="color:${col}">${esc(lg.name.replace(/ League/i, ''))}</th>${lg.cols.map((id, i) => `<th>${id ? avatar(id, 'mini', false) : ''}<div>${esc(lg.short[i])}</div></th>`).join('')}<th>Pts</th></tr>`;
      const body = lg.grid.map((line, ri) => {
        const me = lg.order[ri], row = lg.rows.find(r => r.id === me);
        return `<tr><th class="rowh">${me ? avatar(me, 'mini', false) : ''}<span>${esc(lg.short[lg.cols.indexOf(me)] || ccName(me))}</span></th>${line.map((c, ci) => {
          if (!c) return '<td class="self"></td>';
          if (!c.r) return '<td class="tbd" title="Not wrestled yet">·</td>';
          const opp = ccName(lg.cols[ci]);
          const lab = c.r === 'W' ? 'W' : c.r === 'L' ? 'L' : 'D';
          return `<td class="${lab}" title="${esc(`${ccName(me)} ${c.r === 'W' ? 'beat' : c.r === 'L' ? 'lost to' : 'drew with'} ${opp}${c.t ? ' (' + c.t + ')' : ''}`)}"><b>${lab}</b>${c.t ? `<small>${esc(c.t)}</small>` : ''}</td>`;
        }).join('')}<td class="ptscol">${row?.pts ?? ''}</td></tr>`;
      }).join('');
      grid = `<div class="ccgrid"><table>${head}${body}</table></div>`;
    }
    return `<h2 style="color:${col}">${esc(lg.name)}</h2><div class="card">${standings}</div>${grid}`;
  }).join('');
  const yrs = cc.years.map(x => x.year).sort();
  const allRows = cc.all.slice(0, 60).map(a => `<tr><th><a href="#/w/${esc(a.id)}">${avatar(a.id, 'mini', false)}<span>${esc(ccName(a.id, a.name))}</span></a></th>
      ${yrs.map(yy => `<td class="${a.years[yy] == null ? 'none' : ''}${cc.years.find(x => x.year === yy)?.winner === a.id ? ' won' : ''}">${a.years[yy] ?? '·'}</td>`).join('')}
      <td class="ptscol">${a.total}</td><td class="small">${a.wins ? '🏆'.repeat(a.wins) : { Final: 'F', Semifinal: 'SF', Qualified: 'Q' }[a.best] || ''}</td></tr>`).join('');
  $app.innerHTML = `${cc.logo ? `<div class="cchead"><img src="${esc(cc.logo)}" alt="" referrerpolicy="no-referrer" onerror="this.remove()"></div>` : ''}<h1>Continental Classic</h1>
    <div class="chips">${cc.years.map(x => `<a href="#/cc?y=${x.year}" class="${x.year === y.year ? 'on' : ''}">${x.year}</a>`).join('')}</div>
    ${summary}
    <div class="muted small">Round robin in two leagues: 3 points for a win, 1 for a draw. Grid reads across: the row wrestler's result against each column. <span class="cckey W">W</span> win <span class="cckey L">L</span> loss <span class="cckey D">D</span> draw (20-minute time limit).</div>
    ${leagues}
    <h2>Points over the years</h2>
    <div class="ccgrid ccall"><table><tr><th>Wrestler</th>${yrs.map(yy => `<th>${yy}</th>`).join('')}<th>Tot</th><th>Best</th></tr>${allRows}</table></div>
    <div class="muted small">Best: 🏆 won · F reached the final · SF semifinal · Q qualified from the league</div>
    <div class="foot"><a href="https://en.wikipedia.org/wiki/${encodeURIComponent(y.page.replace(/ /g, '_'))}" target="_blank" rel="noopener">${esc(y.page)} on Wikipedia</a></div>`;
}

// ------------------------------------------------------------------ moderator mode
// Results a moderator enters are committed to docs/data/overrides.json through GitHub's API with the
// moderator's own token. The site applies them straight away; the next build also counts them in records.
const REPO = 'dethdonald/AEW.Results', OV_PATH = 'docs/data/overrides.json', TOKEN_KEY = 'aew-mod-token';
const modToken = () => { try { return localStorage.getItem(TOKEN_KEY) || ''; } catch { return ''; } };
const ydayIso = () => { const d = new Date(); d.setDate(d.getDate() - 1); return d.toLocaleDateString('en-CA'); };
const slugId = s => s.toLowerCase().normalize('NFKD').replace(/[\u0300-\u036f]/g, '').replace(/['’.]/g, '').replace(/[^a-z0-9]+/g, '-').replace(/(^-|-$)/g, '');
const schedId = a => `${a.date}-${slugId(a.name)}`;
function catOf(n) {
  n = n.toLowerCase();
  if (/zero hour|buy[ -]in|pre[ -]show/.test(n)) return 'Pre-show';
  for (const w of ['Dynamite', 'Collision', 'Rampage', 'Elevation', 'Dark', 'Battle of the Belts']) if (n.startsWith('aew ' + w.toLowerCase())) return w;
  return 'Special';
}
const sideKey = (ids, i) => ids?.length ? [...ids].sort().join('+') : '#' + i;
const matchKey = m => (m.ids || m.sides.map(() => [])).map((s, i) => sideKey(s, i)).sort().join('|');

function applyResult(m, r) {
  if (!['W', 'D', 'NC'].includes(r?.res)) return;
  const ids = m.ids || m.sides.map(() => []);
  if (r.res === 'W') {
    const win = ids.findIndex((s, i) => (m._sk ? m._sk[i] : sideKey(s, i)) === r.w);
    if (win < 0) return;
    const order = [win, ...m.sides.map((_, i) => i).filter(i => i !== win)];
    for (const f of ['sides', 'ids', 'mgr', 'mgr_ids', '_sk']) if (Array.isArray(m[f]) && m[f].length === order.length) m[f] = order.map(i => m[f][i]);
    m.method = r.method || (m.res === 'W' ? m.method : null);
    m.res = 'W';
  } else {
    m.res = 'D';
    m.method = r.method || (r.res === 'NC' ? 'No contest' : 'Draw');
  }
  delete m.inferred;
  m.mod = true;
}
function applyOv(e, ov) {
  e = structuredClone(e);
  const tag = m => { m._k = matchKey(m); m._sk = (m.ids || m.sides.map(() => [])).map((s, i) => sideKey(s, i)); return m; };
  e.matches.forEach(tag);
  const keys = new Map(e.matches.map(m => [m._k, m]));
  for (const a of ov.add || []) {
    const k = a.k || matchKey(a);
    if (!keys.has(k) && a.sides?.length) {
      const m = { type: a.type || 'Match', title: a.title || null, res: 'U', sides: [...a.sides], ids: (a.ids || a.sides.map(() => [])).map(x => [...x]), added: true };
      tag(m); m._k = k; e.matches.push(m); keys.set(k, m);
    }
  }
  for (const [k, r] of Object.entries(ov.m || {})) if (keys.has(k)) applyResult(keys.get(k), r);
  if (e.matches.some(m => m.res === 'W' || m.res === 'D')) { e.upcoming = false; e.mod = true; }
  return e;
}

function liveShows() {  // shows today (or last night, for late finishes) a moderator may want to call
  const out = [], seen = new Set();
  for (const sh of D.up.shows) {
    if (sh.date < ydayIso() || sh.date > todayIso()) continue;
    for (const c of sh.cards) if (!seen.has(c.id)) { seen.add(c.id); out.push({ id: c.id, name: c.name }); }
    if (!sh.cards.length) for (const a of sh.aew) out.push({ id: schedId(a), name: a.name });
  }
  for (const e of D.index.events) if (e.d >= ydayIso() && !seen.has(e.id) && !out.some(o => o.name === e.n)) out.push({ id: e.id, name: e.n });
  return out;
}

async function gh(path, opts = {}) {
  const r = await fetch(`https://api.github.com/repos/${REPO}${path}`, { cache: 'no-store', ...opts,
    headers: { Authorization: `Bearer ${modToken()}`, Accept: 'application/vnd.github+json', 'X-GitHub-Api-Version': '2022-11-28', ...(opts.body ? { 'Content-Type': 'application/json' } : {}) } });
  if (!r.ok) { const t = await r.json().catch(() => ({})); throw Object.assign(new Error(`${r.status} ${t.message || ''}`.trim()), { status: r.status }); }
  return r.json();
}
const b64e = s => { const b = new TextEncoder().encode(s); let o = ''; for (let i = 0; i < b.length; i += 0x8000) o += String.fromCharCode(...b.subarray(i, i + 0x8000)); return btoa(o); };
const b64d = s => new TextDecoder().decode(Uint8Array.from(atob(s.replace(/\s/g, '')), c => c.charCodeAt(0)));
async function fetchOv() {
  try { const f = await gh(`/contents/${OV_PATH}?ref=main`); const v = JSON.parse(b64d(f.content)); v.events ||= {}; return { v, sha: f.sha }; }
  catch (err) { if (err.status === 404) return { v: { events: {} }, sha: null }; throw err; }
}
// one save at a time; each one re-reads the file so edits from another device aren't lost
function saveOv(eid, title) {
  D.saveQ = (D.saveQ || Promise.resolve()).then(async () => {
    for (let attempt = 0; ; attempt++) {
      const { v, sha } = await fetchOv();
      const mine = D.ov.events[eid];
      if (mine) {
        v.events[eid] = mine;
        for (const [k, o] of Object.entries(v.events))  // the same show saved earlier under another name
          if (k !== eid && o.show && mine.show && o.show.date === mine.show.date && o.show.cat === mine.show.cat) delete v.events[k];
      } else delete v.events[eid];
      try {
        await gh(`/contents/${OV_PATH}`, { method: 'PUT', body: JSON.stringify({ message: `Moderator: ${title}`, branch: 'main', content: b64e(JSON.stringify(v, null, 1) + '\n'), ...(sha ? { sha } : {}) }) });
        D.ov = v;
        return;
      } catch (err) { if (![409, 422].includes(err.status) || attempt >= 2) throw err; }
    }
  });
  return D.saveQ;
}

function keyHelp(err) {
  if (err.status === 403 && /personal access token/i.test(err.message))
    return 'Your key can read the site but isn\'t allowed to change it. On GitHub: Settings → Developer settings → Personal access tokens → Fine-grained tokens → your key → Edit → Repository permissions → Contents → “Read and write” → Update. No need to paste it again.';
  if (err.status === 401) return 'Your key has expired or was deleted. Make a new one and paste it under Moderator.';
  if (err.status === 404) return 'Your key can\'t see the AEW.Results repo. Edit the key on GitHub and add AEW.Results under Repository access.';
  return err.message;
}

async function modView() {
  const t = modToken();
  if (!t) {
    $app.innerHTML = `<h1>Moderator</h1>
      <div class="card"><p>Moderator mode lets you enter and fix winners on any show, including one that's on right now. Your calls are saved to the site's GitHub repo and override every other source.</p>
      <p class="small muted">It needs a GitHub key that can edit only this repo. Make one once:</p>
      <ol class="small">
        <li>Open <a href="https://github.com/settings/personal-access-tokens/new" target="_blank" rel="noopener">GitHub → new fine-grained token</a>.</li>
        <li>Name it “Elite Archive moderator” and pick an expiry.</li>
        <li>Repository access: <b>Only select repositories</b> → <b>AEW.Results</b>.</li>
        <li>Permissions → Repository → <b>Contents: Read and write</b>. Nothing else.</li>
        <li>Generate, copy it, and paste it below. It's kept only in this browser.</li>
      </ol>
      <form id="tokf"><input class="search" id="tok" type="password" autocomplete="off" autocapitalize="off" spellcheck="false" placeholder="github_pat_…">
      <button class="btn gold" type="submit">Turn on moderator mode</button></form><div id="tokmsg" class="small"></div></div>`;
    document.getElementById('tokf').addEventListener('submit', async ev => {
      ev.preventDefault();
      const v = document.getElementById('tok').value.trim(), msg = document.getElementById('tokmsg');
      if (!v) return;
      try { localStorage.setItem(TOKEN_KEY, v); } catch { msg.textContent = "This browser won't store the key."; return; }
      msg.textContent = 'Checking…';
      try {
        const r = await gh('');
        if (!r.permissions?.push) throw new Error("this key can't write to AEW.Results");
        route();
      } catch (err) { localStorage.removeItem(TOKEN_KEY); msg.textContent = `That key didn't work (${err.message}). Check it's for AEW.Results with Contents: Read and write.`; }
    });
    return;
  }
  const live = liveShows();
  $app.innerHTML = `<h1>Moderator</h1>
    <div class="card"><div class="kicker">On today</div>
      ${live.length ? live.map(x => `<a class="btn gold" href="#/e/${esc(x.id)}?edit=1">✎ ${esc(x.name)}</a>`).join('') : '<div class="muted small">No show today. Open any show and tap “Edit results” to fix it.</div>'}</div>
    <div class="card small muted">Tap a winner as each match ends. It's on the site within about a minute, and records, feuds and title histories catch up a couple of minutes later.
      ${Object.keys(D.ov.events).length} show${Object.keys(D.ov.events).length === 1 ? ' has' : 's have'} moderator results.</div>
    <button class="btn" id="modoff">Turn off moderator mode on this device</button>`;
  document.getElementById('modoff').onclick = () => { localStorage.removeItem(TOKEN_KEY); route(); };
}

const METHODS = ['Pinfall', 'Submission', 'Disqualification', 'Count-out', 'Knockout', 'Referee stoppage', 'Escape', 'Last eliminated', 'Forfeit'];
const TITLE_NAMES = ['AEW World Title', "AEW Women's World Title", 'AEW World Tag Team Title', "AEW Women's World Tag Team Title", 'AEW World Trios Title', 'AEW TNT Title', 'AEW TBS Title', 'AEW International Title', 'AEW Continental Title', 'AEW National Title'];
function nameIndex() {
  if (D.nameIdx) return D.nameIdx;
  const idx = new Map();
  for (const [id, w] of Object.entries(D.w)) idx.set(w[0].toLowerCase(), id);
  for (const r of D.roster.active) if (r.wid) idx.set(r.name.toLowerCase(), r.wid);
  return D.nameIdx = idx;
}
function parseSide(txt) {  // "Darby Allin & Sting" -> side text with {id} markers, ids
  const parts = txt.split(/\s*(?:&|,|\band\b|\+)\s*/i).map(x => x.trim()).filter(Boolean);
  const ids = [], out = [];
  for (const p of parts) { const id = nameIndex().get(p.toLowerCase()); if (id) { ids.push(id); out.push(`{${id}}`); } else out.push(p); }
  return { side: out.join(' & '), ids };
}

async function modEdit(id) {
  $app.innerHTML = '<div class="empty">Loading the latest moderator file…</div>';
  let base = await getEventRaw(id);
  try { D.ov = (await fetchOv()).v; } catch (err) {
    $app.innerHTML = `<div class="empty">Couldn't reach GitHub (${esc(err.message)}).<br><a class="btn" href="#/mod">Moderator settings</a></div>`; return;
  }
  if (!base && D.ov.events[id]?.show) base = { id, ...D.ov.events[id].show, matches: [] };
  if (!base) { $app.innerHTML = '<div class="empty">Show not found.</div>'; return; }
  let lastSaved = structuredClone(D.ov.events[id] ?? null);
  const entry = () => (D.ov.events[id] ||= { show: { name: base.name, date: base.date, cat: base.cat, type: base.type || null, venue: base.venue || null, loc: base.loc || null }, m: {}, add: [] });
  let status = '';
  const save = async () => {
    entry().at = new Date().toISOString();
    status = 'Saving…'; paint();
    try { await saveOv(id, base.name); status = '✓ Saved — on the site in about a minute.'; lastSaved = structuredClone(D.ov.events[id] ?? null); }
    catch (err) {
      // put the screen back to what is really saved, so nothing looks confirmed that isn't
      if (lastSaved) D.ov.events[id] = structuredClone(lastSaved); else delete D.ov.events[id];
      status = `✗ Not saved. ${keyHelp(err)}`;
    }
    paint();
  };
  const paint = () => {
    const ov = D.ov.events[id];
    const e = applyOv(base, ov || {});
    const rows = e.matches.map(m => {
      const k = m._k, r = ov?.m?.[k], sk = m._sk;
      const cur = r?.res === 'W' ? r.w : r?.res || (m.res === 'W' ? sk[0] : m.res === 'D' ? 'D' : '');
      const btn = (val, txt, attr) => `<button type="button" class="mb ${cur === val ? 'on' : ''}" ${attr}>${txt}</button>`;
      return `<div class="modmatch">${matchHtml(m)}
        <div class="modbar" data-k="${esc(k)}">
          ${m.sides.map((sd, i) => btn(sk[i], esc(plain(sd).replace(/\s*\(c\)/, '')) + ' won', `data-w="${esc(sk[i])}"`)).join('')}
          ${btn('D', 'Draw', 'data-r="D"')}${btn('NC', 'No contest', 'data-r="NC"')}
          <select data-method><option value="">How? (optional)</option>${METHODS.map(x => `<option ${(r?.method || '') === x ? 'selected' : ''}>${x}</option>`).join('')}</select>
          ${r ? '<button type="button" class="mb ghost" data-r="clear">Undo my call</button>' : ''}
          ${m.added ? '<button type="button" class="mb ghost" data-del>Remove match</button>' : ''}
        </div></div>`;
    }).join('');
    $app.innerHTML = `${header(e)}
      <div class="modhead"><b>Moderator</b> · tap the winner as each match ends<a class="btn" href="#/e/${esc(id)}">Done</a></div>
      ${status ? `<div class="modstatus ${status.startsWith('✗') ? 'bad' : ''}">${esc(status)}</div>` : ''}
      <div class="card">${rows || '<div class="empty">No matches on the card yet. Add them below as they happen.</div>'}</div>
      <h2>Add a match</h2>
      <form class="card addm" id="addm">
        <input class="search" name="type" placeholder="Match type (e.g. Singles match, Tag team match)">
        <input class="search" name="title" list="titlelist" placeholder="Championship on the line (optional)">
        <input class="search" name="a" list="wlist" placeholder="Side 1 — e.g. Darby Allin" required>
        <input class="search" name="b" list="wlist" placeholder="Side 2 — e.g. FTR, or Dax Harwood & Cash Wheeler" required>
        <input class="search" name="c" list="wlist" placeholder="Side 3 (optional)">
        <div class="small muted">Join partners with “&”. Names that match the roster get linked and counted in records.</div>
        <button class="btn gold" type="submit">Add match</button>
      </form>
      <datalist id="titlelist">${TITLE_NAMES.map(x => `<option value="${esc(x)}">`).join('')}</datalist>
      <datalist id="wlist">${D.roster.active.filter(r => r.wid).map(r => `<option value="${esc(r.name)}">`).join('')}</datalist>`;
    $app.querySelectorAll('.modbar').forEach(bar => {
      const k = bar.dataset.k;
      bar.querySelectorAll('[data-w]').forEach(b => b.onclick = () => { const o = entry(); o.m[k] = { res: 'W', w: b.dataset.w, method: o.m[k]?.method || null }; save(); });
      bar.querySelectorAll('[data-r]').forEach(b => b.onclick = () => {
        const o = entry();
        if (b.dataset.r === 'clear') delete o.m[k]; else o.m[k] = { res: b.dataset.r, method: null };
        save();
      });
      bar.querySelector('[data-method]').onchange = ev => {
        const o = entry(); const r = o.m[k];
        if (!r) { status = 'Pick the winner first, then how they won.'; paint(); return; }
        r.method = ev.target.value || null; save();
      };
      const del = bar.querySelector('[data-del]');
      if (del) del.onclick = () => { const o = entry(); o.add = (o.add || []).filter(a => (a.k || matchKey(a)) !== k); delete o.m[k]; save(); };
    });
    document.getElementById('addm').onsubmit = ev => {
      ev.preventDefault();
      const f = new FormData(ev.target);
      const sides = ['a', 'b', 'c'].map(n => (f.get(n) || '').trim()).filter(Boolean).map(parseSide);
      if (sides.length < 2) return;
      const title = (f.get('title') || '').trim() || null;
      let type = (f.get('type') || '').trim() || (sides.every(x => x.ids.length <= 1) ? 'Singles match' : 'Tag team match');
      if (title && !type.toLowerCase().includes('title')) type = `${type} for the ${title}`;
      const a = { type, title, sides: sides.map(x => x.side), ids: sides.map(x => x.ids) };
      a.k = matchKey(a);
      const o = entry(); (o.add ||= []).push(a);
      save();
    };
  };
  paint();
}
async function getEventRaw(id) {  // the show as the sources have it, before moderator edits
  const ov = D.ov; D.ov = { events: {} };
  try { return await getEvent(id); } finally { D.ov = ov; }
}

boot().catch(err => { $app.innerHTML = `<div class="empty">No data yet — the first update is still running.<br><span class="small">${esc(err.message)}</span></div>`; });
