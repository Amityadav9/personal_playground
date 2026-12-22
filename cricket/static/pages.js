/* Schedule, player search/profile and compare pages. Uses helpers from index.html (api, esc, localGet, localSet, stamp). */

const profileCache = {};
async function getProfile(id){
  if(!profileCache[id]) profileCache[id] = await api(`/api/player/${id}/profile`);
  return profileCache[id];
}

function setHeader(title, back){
  document.getElementById('title').textContent = title;
  document.getElementById('back').hidden = !back;
}

/* ---------------------------------------------------------------- schedule */
async function showSchedule(kind){
  kind = kind || localGet('schedKind') || 'international';
  localSet('schedKind', kind);
  setHeader('📅 Schedule', false);
  const kinds = [['international','International'],['league','Leagues'],['domestic','Domestic'],['women','Women']];
  const tabs = `<div class="tabs">${kinds.map(([k,l]) => `<a class="tab ${k===kind?'on':''}" href="#/schedule/${k}">${l}</a>`).join('')}</div>`;
  $app.innerHTML = tabs + '<div class="empty">Loading…</div>';
  try{
    const days = await api('/api/schedule?kind=' + kind); stamp();
    if(!days.length){ $app.innerHTML = tabs + '<div class="empty">No upcoming matches listed.</div>'; return; }
    $app.innerHTML = tabs + days.map(d => `<h2>${esc(d.date)}</h2>` + d.matches.map(m => `
      <a class="card" href="#/m/${m.id}">
        <div class="meta"><span class="badge">${esc(m.format)}</span><span>${esc(m.desc)} · ${esc(m.series)}</span></div>
        <div class="team"><span>${esc(m.team1)} <span class="small">vs</span> ${esc(m.team2)}</span></div>
        <div class="status">${esc(new Date(m.start).toLocaleTimeString([], {hour:'2-digit', minute:'2-digit'}))} · ${esc(m.venue)}</div>
      </a>`).join('')).join('');
  }catch(e){ $app.innerHTML = tabs + `<div class="card err">Couldn't load schedule: ${esc(e.message)}</div>`; }
}

/* ------------------------------------------------------------ search widget */
function searchBox(key, placeholder){
  return `<div class="search"><input class="txt" data-search="${key}" placeholder="${esc(placeholder)}" autocomplete="off" enterkeyhint="search">
    <div class="results" data-results="${key}"></div></div>`;
}
function bindSearch(key, onPick){
  const input = $app.querySelector(`[data-search="${key}"]`), box = $app.querySelector(`[data-results="${key}"]`);
  if(!input) return;
  let t = null, seq = 0;
  input.oninput = () => {
    clearTimeout(t);
    const q = input.value.trim();
    if(q.length < 2){ box.innerHTML = ''; return; }
    t = setTimeout(async () => {
      const my = ++seq;
      box.innerHTML = '<div class="res small">Searching…</div>';
      try{
        const rows = await api('/api/players/search?q=' + encodeURIComponent(q));
        if(my !== seq) return;
        box.innerHTML = rows.length ? rows.map(p => `<div class="res" data-pid="${p.id}"><b>${esc(p.name)}</b> <span class="small">${esc(p.team)}</span></div>`).join('')
          : '<div class="res small">No player found. Only current international squads and players from opened matches are searchable.</div>';
        box.querySelectorAll('[data-pid]').forEach(el => el.onclick = () => { box.innerHTML = ''; input.value = ''; onPick(+el.dataset.pid); });
      }catch(e){ box.innerHTML = `<div class="res err">${esc(e.message)}</div>`; }
    }, 250);
  };
}

/* ----------------------------------------------------------------- players */
function showPlayers(){
  setHeader('👤 Players', false);
  const recent = JSON.parse(localGet('recentPlayers') || '[]');
  $app.innerHTML = `<div class="card">${searchBox('p', 'Search a player, e.g. Kohli, Bumrah…')}</div>
    ${recent.length ? `<h2>Recently viewed</h2><div class="card">${recent.map(p => `<a class="res" href="#/p/${p.id}"><b>${esc(p.name)}</b> <span class="small">${esc(p.country||'')}</span></a>`).join('')}</div>` : ''}`;
  bindSearch('p', id => location.hash = '#/p/' + id);
  $app.querySelector('[data-search="p"]').focus();
}

function rememberPlayer(p){
  let r = JSON.parse(localGet('recentPlayers') || '[]').filter(x => x.id !== p.id);
  r.unshift({id: p.id, name: p.name, country: p.country});
  localSet('recentPlayers', JSON.stringify(r.slice(0, 8)));
}

const RANK_FMT = [['test','Test'],['odi','ODI'],['t20','T20I']];
function rankChips(r){
  const row = (label, o) => {
    if(!o) return '';
    const cells = RANK_FMT.map(([k,l]) => o[k+'Rank'] ? `<span class="rk"><b>#${esc(o[k+'Rank'])}</b> ${l}</span>` :
      o[k+'BestRank'] ? `<span class="rk dim">best #${esc(o[k+'BestRank'])} ${l}</span>` : '').join('');
    return cells ? `<div class="rkrow"><span class="small">${label}</span>${cells}</div>` : '';
  };
  return row('Batting', r.bat) + row('Bowling', r.bowl) + row('All-round', r.all);
}

function careerTables(p){
  const fm = Object.keys(p.batting || {}).filter(f => p.batting[f].Matches && p.batting[f].Matches !== '0');
  const bfm = Object.keys(p.bowling || {}).filter(f => p.bowling[f].Balls && p.bowling[f].Balls !== '0');
  let h = '';
  if(fm.length) h += `<div class="card"><div class="small" style="margin-bottom:4px">Batting career</div><div class="scroll"><table>
    <tr><th>Format</th><th>M</th><th>Runs</th><th>HS</th><th>Avg</th><th>SR</th><th>100</th><th>50</th><th>6s</th></tr>
    ${fm.map(f => { const s = p.batting[f]; return `<tr><td><b>${esc(f)}</b></td><td>${esc(s.Matches)}</td><td><b>${esc(s.Runs)}</b></td><td>${esc(s.Highest)}</td><td>${esc(s.Average)}</td><td>${esc(s.SR)}</td><td>${esc(s['100s'])}</td><td>${esc(s['50s'])}</td><td>${esc(s.Sixes)}</td></tr>`; }).join('')}
  </table></div></div>`;
  if(bfm.length) h += `<div class="card"><div class="small" style="margin-bottom:4px">Bowling career</div><div class="scroll"><table>
    <tr><th>Format</th><th>M</th><th>Wkts</th><th>Avg</th><th>Econ</th><th>Best</th><th>5w</th></tr>
    ${bfm.map(f => { const s = p.bowling[f]; return `<tr><td><b>${esc(f)}</b></td><td>${esc(s.Matches)}</td><td><b>${esc(s.Wickets)}</b></td><td>${esc(s.Avg)}</td><td>${esc(s.Eco)}</td><td>${esc(s.BBI)}</td><td>${esc(s['5w'])}</td></tr>`; }).join('')}
  </table></div></div>`;
  return h;
}

function formChips(rows){
  return rows.slice(0,5).map(r => `<div class="fm"><div class="f">${esc(r.fig)}</div>
    <div class="o">v ${esc(r.opp)} · ${esc(r.format)}</div><div class="o">${esc(r.date)}</div>
    <div class="p ${r.pts>0?'pos':r.pts<0?'neg':''}">${r.pts==null?'–':(r.pts>0?'+':'')+r.pts+' pts'}</div></div>`).join('');
}

async function showPlayer(id){
  setHeader('👤 Player', true);
  document.getElementById('back').href = '#/players';
  $app.innerHTML = '<div class="empty">Loading…</div>';
  try{
    const p = await getProfile(id); stamp(); rememberPlayer(p);
    setHeader(p.name || 'Player', true);
    $app.innerHTML = `<div class="card prof">
        ${p.image ? `<img src="${esc(p.image)}" alt="" width="96" height="96">` : ''}
        <div><div class="pname">${esc(p.name)}</div>
          <div class="small">${esc(p.country)} · ${esc(p.role)}</div>
          <div class="small">${esc(p.batStyle)}${p.bowlStyle ? ' · ' + esc(p.bowlStyle) : ''}</div>
          ${p.born ? `<div class="small">Born ${esc(p.born)}${p.birthPlace ? ', ' + esc(p.birthPlace) : ''}</div>` : ''}</div>
      </div>
      ${rankChips(p.rankings || {}) ? `<div class="card"><div class="small" style="margin-bottom:6px">ICC rankings</div>${rankChips(p.rankings)}</div>` : ''}
      <div class="card"><div class="small">Last 5 batting</div><div class="form" style="margin-top:6px">${formChips(p.recentBatting) || '<span class="small">None</span>'}</div>
        ${p.recentBowling.length ? `<div class="small" style="margin-top:10px">Last 5 bowling (wkts-runs)</div><div class="form" style="margin-top:6px">${formChips(p.recentBowling)}</div>` : ''}
        <div class="small" style="margin-top:8px">pts = what that game would score in our game rules</div></div>
      ${careerTables(p)}
      <a class="btn" href="#/compare/${p.id}" style="display:block;text-align:center;text-decoration:none;margin-bottom:14px">⚖️ Compare with another player</a>`;
  }catch(e){ $app.innerHTML = `<div class="card err">Couldn't load player: ${esc(e.message)}</div>`; }
}

/* ----------------------------------------------------------------- compare */
const BAT_ROWS = [['Matches','Matches',1],['Runs','Runs',1],['Highest','Highest',1],['Average','Average',1],['SR','Strike rate',1],['100s','100s',1],['50s','50s',1],['Sixes','Sixes',1],['Ducks','Ducks',-1]];
const BOWL_ROWS = [['Wickets','Wickets',1],['Avg','Average',-1],['Eco','Economy',-1],['BBI','Best',0],['5w','5 wkt hauls',1]];

async function showCompare(a, b){
  setHeader('⚖️ Compare', false);
  const pick = (slot, id) => {
    const ids = [a, b]; ids[slot] = id;
    location.hash = '#/compare/' + ids.map(x => x || 0).join('/');
  };
  $app.innerHTML = '<div class="empty">Loading…</div>';
  let A = null, B = null;
  try{ [A, B] = await Promise.all([a ? getProfile(a) : null, b ? getProfile(b) : null]); }
  catch(e){ $app.innerHTML = `<div class="card err">${esc(e.message)}</div>`; return; }
  const slot = (P, i) => P ? `<div class="cslot"><img src="${esc(P.image)}" alt="" width="64" height="64"><b>${esc(P.name)}</b>
      <span class="small">${esc(P.country)} · ${esc(P.role)}</span><button class="btn sm ghost" data-clear="${i}">Change</button></div>`
    : `<div class="cslot empty-slot">${searchBox('c' + i, i ? 'Player 2…' : 'Player 1…')}</div>`;
  let html = `<div class="card cgrid">${slot(A,0)}${slot(B,1)}</div>`;
  if(A && B){
    const fmts = ['Test','ODI','T20','IPL'].filter(f => (A.batting[f]?.Matches|0) || (B.batting[f]?.Matches|0));
    let fmt = localGet('cmpFmt'); if(!fmts.includes(fmt)) fmt = fmts.includes('T20') ? 'T20' : fmts[0];
    html += `<div class="tabs">${fmts.map(f => `<button data-fmt="${f}" class="${f===fmt?'on':''}">${f}</button>`).join('')}</div>`;
    const num = v => parseFloat(String(v).split('/')[0]) || 0;
    const rows = (list, sa, sb) => list.map(([k, label, dir]) => {
      const va = sa?.[k] ?? '–', vb = sb?.[k] ?? '–';
      let wa = '', wb = '';
      if(dir && va !== '–' && vb !== '–' && num(va) !== num(vb)){
        const aBetter = dir > 0 ? num(va) > num(vb) : (num(va) > 0 && (num(va) < num(vb) || num(vb) === 0));
        aBetter ? wa = 'win' : wb = 'win';
      }
      return `<tr><td class="${wa}">${esc(va)}</td><th>${label}</th><td class="${wb}">${esc(vb)}</td></tr>`;
    }).join('');
    html += `<div class="card"><div class="small">Batting · ${fmt}</div><table class="cmp">${rows(BAT_ROWS, A.batting[fmt], B.batting[fmt])}</table></div>`;
    const bowls = (A.bowling[fmt]?.Wickets|0) + (B.bowling[fmt]?.Wickets|0);
    if(bowls) html += `<div class="card"><div class="small">Bowling · ${fmt}</div><table class="cmp">${rows(BOWL_ROWS, A.bowling[fmt], B.bowling[fmt])}</table></div>`;
    html += `<div class="card"><div class="small">Recent form (our game pts)</div>
      ${[A,B].map(P => `<div style="margin-top:10px"><b>${esc(P.name)}</b>
        <div class="small" style="margin-top:4px">Batting</div><div class="form">${formChips(P.recentBatting) || '<span class="small">None</span>'}</div>
        ${P.recentBowling.length ? `<div class="small" style="margin-top:4px">Bowling</div><div class="form">${formChips(P.recentBowling)}</div>` : ''}</div>`).join('')}</div>`;
  }
  $app.innerHTML = html;
  bindSearch('c0', id => pick(0, id));
  bindSearch('c1', id => pick(1, id));
  $app.querySelectorAll('[data-clear]').forEach(el => el.onclick = () => pick(+el.dataset.clear, 0));
  $app.querySelectorAll('[data-fmt]').forEach(el => el.onclick = () => { localSet('cmpFmt', el.dataset.fmt); showCompare(a, b); });
  stamp();
}
