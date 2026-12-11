'use strict';

const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = (s) =>
  String(s ?? '').replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));

let S = null;
let pickerCell = null;
let dragging = false;
let editingChar = null;
let editingTaxon = null;
let treeRows = [];
let focusIds = [];
const picked = new Set();

async function request(path, body) {
  const opts = body
    ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }
    : {};
  const res = await fetch(path, opts);
  if (!res.ok) throw new Error('HTTP ' + res.status);
  return res.json();
}

async function load() {
  S = await request('/api/state');
  render();
}

async function mutate(op, payload = {}) {
  try {
    S = await request('/api/mutate', { op, ...payload });
    render();
  } catch (err) {
    flash('操作失败：' + err.message);
  }
}

async function history(kind) {
  const res = await fetch('/api/' + kind, { method: 'POST' });
  if (!res.ok) return;
  S = await res.json();
  render();
}

function syncHistory() {
  $('#undo').disabled = !S.can_undo;
  $('#redo').disabled = !S.can_redo;
}

function flash(msg) {
  const el = $('#status');
  el.textContent = msg;
  el.className = 'status bad';
  setTimeout(render, 3000);
}

// ---------------- 渲染 ----------------
function render() {
  $('#ptitle').value = S.title || '';
  const el = $('#status');
  if (S.error) {
    el.textContent = '构建失败：' + S.error;
    el.className = 'status bad';
  } else {
    el.textContent = '已保存 ' + S.saved;
    el.className = 'status';
  }
  renderGrid();
  renderPreview();
  renderTree();
  renderIssues();
  syncHistory();
  applyFocus();
  hidePicker();
}

function renderGrid() {
  let h = '<table><thead><tr><th class="corner">分类单元 / 性状</th>';
  S.characters.forEach((c, i) => {
    const n = (S.usage || {})[c.id] || 0;
    const miss = (c.missing || []).length;
    const cls = n > 0 ? 'used' : miss ? 'partial' : 'unused';
    const tip =
      c.states.map((s) => s.code + '. ' + (s.text || '（空）')).join('\n') +
      (miss ? `\n\n还差 ${miss} 个种没填：\n` + (c.missing || []).join('、') : '');
    h += `<th class="col ${cls}" draggable="true" data-char="${c.id}" title="${esc(tip)}">
      <div class="cidx">${i + 1}</div>
      <div class="cname">${esc(c.name)}</div>
      <div class="cbadge">${n > 0 ? n + ' 处' : miss ? '缺 ' + miss + ' 种' : '未用上'}</div>
    </th>`;
  });
  h += '<th class="addcol"><button data-act="addchar" title="加性状">＋</button></th></tr></thead><tbody>';

  S.taxa.forEach((t) => {
    h += `<tr data-taxon="${t.id}"><th class="rowh" draggable="true" data-taxon="${t.id}">
      <div class="tname">${esc(t.name)}</div>
      <div class="tauth">${esc(t.author || '　')}</div></th>`;
    S.characters.forEach((c) => {
      const v = (S.matrix[t.id] || {})[c.id] || '';
      const st = (c.states.find((s) => s.code === v) || {}).text || '';
      let cls = 'empty';
      if (v === '?') cls = 'unk';
      else if (v.indexOf('/') >= 0) cls = 'poly';
      else if (v) cls = 'set';
      const hue = v ? (Math.abs([...v].reduce((a, ch) => a * 31 + ch.charCodeAt(0), 7)) % 12) * 30 : 0;
      h += `<td class="cell ${cls}" data-taxon="${t.id}" data-char="${c.id}" title="${esc(st)}"${
        v ? ` style="--h:${hue}"` : ''
      }>${esc(v || '·')}</td>`;
    });
    h += `<td class="rowend"><button data-act="deltaxon" data-id="${t.id}" title="删除该分类单元">×</button></td></tr>`;
  });
  h += '</tbody></table>';
  $('#gridwrap').innerHTML = h;
}

const ruler = document.createElement('span');
ruler.className = 'ruler';
document.body.appendChild(ruler);
function mw(text, bold, italic, size) {
  ruler.style.fontSize = size + 'px';
  ruler.style.fontWeight = bold ? '700' : '400';
  ruler.style.fontStyle = italic ? 'italic' : 'normal';
  ruler.textContent = text;
  return ruler.getBoundingClientRect().width;
}

function renderPreview() {
  const box = $('#preview');
  if (S.error) {
    box.innerHTML = `<div class="empty">${esc(S.error)}</div>`;
    return;
  }
  const raw = Math.max(320, box.clientWidth - 32);
  const size = Math.min(15, Math.max(9.5, (raw / 481.89) * 9));
  const pitch = size;
  const indent = size * 3.1;
  box.style.fontSize = size.toFixed(2) + 'px';
  const avail = raw - indent;
  const sw = mw(' ', false, false, size);
  const dw = mw('.', false, false, size);
  const ls = Math.max(0, pitch - dw);
  let h = '';

  S.couplets.forEach((c) => {
    c.leads.forEach((lead, i) => {
      const prefix = i === 0 ? c.n + '.' : '-';
      const t = lead.target;
      let label = t.label;
      let tip = '';
      if (t.kind === 'group') {
        if (t.names.length <= 2) label = t.names.join('; ');
        else {
          label = t.names.length + ' 种未分开';
          tip = t.names.join('; ');
        }
      }
      const runs =
        t.kind === 'group' && t.names.length > 2
          ? [{ t: label, i: false }]
          : t.runs && t.runs.length
          ? t.runs
          : [{ t: label, i: false }];
      const fullText = t.dist ? lead.text + ' ' + t.dist : lead.text;
      const tw = mw(fullText, false, false, size);
      const gw = runs.reduce((a, r) => a + mw(r.t, true, r.i, size), 0);
      const ww = t.kind === 'group' ? mw('⚠', false, false, size) + 8 : 0;
      const reserve = gw + ww + 2 * sw + 6;
      const mk = (len) => {
        const n = Math.max(0, Math.floor(len / pitch));
        return n >= 2
          ? `<span class="dots" style="letter-spacing:${ls.toFixed(2)}px">${'.'.repeat(n)}</span><span> </span>`
          : '<span> </span>';
      };
      const fill = avail - tw - reserve;
      const brk = fill >= 2 * pitch ? '' : '<br>';
      const dots = mk(fill >= 2 * pitch ? fill : Math.max(0, avail - reserve));
      const cls = t.kind === 'group' ? ' group' : t.kind === 'taxon' ? ' taxon' : '';
      const warn = t.kind === 'group' ? '<span class="pwarn">⚠</span>' : '';
      const inner = runs.map((r) => `<span${r.i ? ' class="ti"' : ''}>${esc(r.t)}</span>`).join('');
      h += `<div class="pline" data-n="${c.n}" data-char="${c.char}" data-ids="${t.ids.join(',')}" style="padding-left:${indent.toFixed(
        1
      )}px;text-indent:-${indent.toFixed(1)}px">
        <span class="pnum" style="width:${indent.toFixed(1)}px">${prefix}</span><span class="ptext${
        lead.text === '（待写）' ? ' todo' : ''
      }">${esc(lead.text)}</span><span class="tail">${brk}${dots}${warn}<span class="ptarget${cls}" title="${esc(
        tip
      )}">${inner}</span></span></div>`;
    });
  });
  box.innerHTML =
    h ||
    '<div class="empty">还没有分类单元。<br>点左上角「＋ 加分类单元」，再点「＋ 加性状」开始。</div>';
}

function charName(id) {
  const c = (S.characters || []).find((x) => x.id === id);
  return c ? c.name : '';
}

function buildTreeRows() {
  const byN = new Map(S.couplets.map((c) => [c.n, c]));
  const out = [];
  const seen = new Set();
  (function walk(n, depth) {
    if (seen.has(n) || depth > 80) return;
    seen.add(n);
    const c = byN.get(n);
    if (!c) return;
    c.leads.forEach((lead, i) => {
      out.push({ depth, num: i === 0 ? String(c.n) : '', couplet: c.n, char: c.char, manual: c.manual, split: c.split, lead });
      if (lead.target.kind === 'couplet') walk(lead.target.n, depth + 1);
    });
  })(1, 0);
  return out;
}

function renderTree() {
  const box = $('#tree');
  const live = new Set(S.taxa.map((t) => t.id));
  [...picked].forEach((id) => { if (!live.has(id)) picked.delete(id); });
  if (S.error) {
    box.innerHTML = '<div class="empty">—</div>';
    return;
  }
  treeRows = buildTreeRows();
  if (!treeRows.length) {
    box.innerHTML = '<div class="empty">暂无分支</div>';
    return;
  }
  box.innerHTML = treeRows
    .map((r, idx) => {
      const t = r.lead.target;
      let goto = '';
      let sub = '';
      const box =
        t.kind === 'taxon' || t.kind === 'group'
          ? `<input type="checkbox" class="picksel" data-ids="${t.ids.join(',')}" ${t.ids.every((i) => picked.has(i)) ? 'checked' : ''}>`
          : '<span class="pickgap"></span>';
      if (t.kind === 'taxon')
        goto = `<span class="tgoto taxon">${(t.runs || [])
          .map((r) => `<span${r.i ? ' class="ti"' : ''}>${esc(r.t)}</span>`)
          .join('')}</span>`;
      else if (t.kind === 'group') {
        goto = `<span class="tgoto group">⚠ ${t.names.length} 种未分开</span>
                <button class="tsplit" data-split-group="${t.ids.join(',')}" title="把这几种单独分出来">✂ 分组</button>`;
        sub = t.names
          .map(
            (n, k) =>
              `<div class="tline sub" data-id="${t.ids[k]}" style="padding-left:${8 + (r.depth + 1) * 15}px">
                 <span class="tnum">·</span><span class="ttext sub">${esc(n)}</span></div>`
          )
          .join('');
      }
      const pencil = r.manual
        ? `<span class="tpencil" data-split-lead="${r.split}" data-lead-tag="${r.lead.tag || ''}" title="改这一条的文字">✎</span>`
        : '';
      const scissor = r.manual
        ? `<span class="tsplit-mark" data-split-edit="${r.split}" title="编辑这条手工分组">✂</span>`
        : '';
      const tip = r.manual ? '手工分叉' : r.char ? '性状：' + charName(r.char) : '';
      return `<div class="tline${r.manual ? ' manual' : ''}" data-i="${idx}" data-couplet="${r.couplet}" title="${esc(tip)}" style="padding-left:${4 + r.depth * 15}px">
        ${box}${scissor}<span class="tnum">${r.num}</span>
        <span class="ttext${r.lead.text === '（待写）' ? ' todo' : ''}">${esc(r.lead.text)}</span>${pencil}${goto}
      </div>${sub}`;
    })
    .join('');
  applyFocus();
  syncPickBar();
}

function renderIssues() {
  const lv = { 错误: 'error', 警告: 'warn', 提示: 'info' };
  const list = (S.issues || []).slice(0, 40);
  if (!list.length) {
    $('#issues').innerHTML = '<div class="issue"><b>检查通过</b> 没有发现问题</div>';
    return;
  }
  $('#issues').innerHTML = list
    .map(
      (it) =>
        `<div class="issue ${lv[it.level] || 'info'}"><b>${esc(it.level)}</b> ${esc(it.where)}：${esc(it.message)}</div>`
    )
    .join('');
}

// ---------------- 悬停联动 ----------------
let hoverN = null;
function setHover(n) {
  if (hoverN === n) return;
  hoverN = n;
  $$('.hline').forEach((el) => el.classList.remove('hline'));
  if (n == null) return;
  $$(`.pline[data-n="${n}"]`).forEach((el) => el.classList.add('hline'));
  const rows = $$(`.tline[data-couplet="${n}"]`);
  rows.forEach((el) => el.classList.add('hline'));
  const first = rows[0];
  const box = $('#tree');
  if (first && box) {
    const r = first.getBoundingClientRect();
    const b = box.getBoundingClientRect();
    if (r.top < b.top || r.bottom > b.bottom) first.scrollIntoView({ block: 'nearest' });
  }
}

$('#preview').addEventListener('mouseover', (e) => {
  const line = e.target.closest('.pline');
  setHover(line ? Number(line.dataset.n) : null);
});
$('#preview').addEventListener('mouseleave', () => setHover(null));

$('#tree').addEventListener('mouseover', (e) => {
  const line = e.target.closest('.tline');
  setHover(line && line.dataset.couplet ? Number(line.dataset.couplet) : null);
});
$('#tree').addEventListener('mouseleave', () => setHover(null));

// ---------------- 联动高亮 ----------------
function applyFocus() {
  if (!focusIds.length) return;
  focusIds.forEach((id) => {
    $$(`tr[data-taxon="${id}"]`).forEach((el) => el.classList.add('hl'));
  });
}

function clearFocus() {
  focusIds = [];
  $$('.hl').forEach((el) => el.classList.remove('hl'));
}

function focusTarget(target, coupletNo) {
  clearFocus();
  focusIds = target.ids || [];
  applyFocus();
  focusIds.forEach((id) => {
    const row = document.querySelector(`tr[data-taxon="${id}"]`);
    if (row) row.scrollIntoView({ block: 'nearest' });
  });
  if (target.char) {
    const th = document.querySelector(`th.col[data-char="${target.char}"]`);
    if (th) th.classList.add('hl');
  }
  $$(`.pline[data-n="${coupletNo}"]`).forEach((el) => el.classList.add('hl'));
}

// ---------------- 单元格选择器 ----------------
function showPicker(td) {
  const char = S.characters.find((c) => c.id === td.dataset.char);
  if (!char) return;
  pickerCell = { taxon: td.dataset.taxon, char: td.dataset.char };
  const cur = (S.matrix[pickerCell.taxon] || {})[pickerCell.char] || '';
  let h = char.states
    .map(
      (s) =>
        `<div class="opt${s.code === cur ? ' cur' : ''}" data-v="${esc(s.code)}"><span class="code">${esc(
          s.code
        )}</span><span class="txt">${esc(s.text || '（无描述）')}</span></div>`
    )
    .join('');
  h += '<hr><div class="opt" data-v="?"><span class="code">?</span><span class="txt">未知（本层跳过该性状）</span></div>';
  h += '<div class="opt" data-v=""><span class="code">·</span><span class="txt">清空</span></div>';

  const p = $('#picker');
  p.innerHTML = h;
  p.classList.remove('hidden');

  const r = td.getBoundingClientRect();
  const pr = p.getBoundingClientRect();
  const left = Math.min(r.left, window.innerWidth - pr.width - 12);
  let top = r.bottom + 4;
  if (top + pr.height > window.innerHeight - 12) top = Math.max(12, r.top - pr.height - 4);
  p.style.left = left + 'px';
  p.style.top = top + 'px';
}

function hidePicker() {
  const p = $('#picker');
  p.classList.add('hidden');
  p.innerHTML = '';
  pickerCell = null;
}

// ---------------- 弹窗 ----------------
function closeModal() {
  const m = $('#modal');
  m.classList.add('hidden');
  m.innerHTML = '';
}

function stateRow(s) {
  return `<div class="staterow">
    <input class="code" type="text" value="${esc(s.code)}" spellcheck="false">
    <input class="text" type="text" value="${esc(s.text || '')}" placeholder="条目文字">
    <button data-delstate="1" title="删除该状态">×</button>
  </div>`;
}

function openCharModal(id) {
  const c = S.characters.find((k) => k.id === id);
  if (!c) return;
  editingChar = id;
  const m = $('#modal');
  m.innerHTML = `<div class="box">
    <h3>性状设置</h3>
    <label>性状名称</label>
    <input type="text" id="m-name" value="${esc(c.name)}" spellcheck="false">
    <p class="tip">已填 ${c.filled} / ${S.taxa.length} 个分类单元。填得越少，它越是只针对那几个种——
    检索表会先在本组里问"适用范围最窄"的性状，所以你只填了 6 个种、却想让它在大群里先分群，是做不到的。</p>
    <label>状态 — 这里的文字就是检索表里的条目文字</label>
    <div id="m-states">${c.states.map(stateRow).join('')}</div>
    <div><button id="m-addstate" class="ghost">＋ 加一个状态</button></div>
    <div class="foot">
      <button class="danger" id="m-del">删除此性状</button>
      <button id="m-left" title="前移一位（提高优先级）">←</button>
      <button id="m-right" title="后移一位">→</button>
      <span class="spacer"></span>
      <button id="m-cancel">取消</button>
      <button class="primary" id="m-ok">保存</button>
    </div>
  </div>`;
  m.classList.remove('hidden');
  $('#m-name').focus();
}

function collectStates() {
  return [...document.querySelectorAll('#m-states .staterow')]
    .map((row) => ({
      code: row.querySelector('.code').value.trim(),
      text: row.querySelector('.text').value.trim(),
    }))
    .filter((s) => s.code !== '');
}

function openTaxonModal(id) {
  const t = S.taxa.find((k) => k.id === id);
  if (!t) return;
  editingTaxon = id;
  const m = $('#modal');
  m.innerHTML = `<div class="box">
    <h3>分类单元</h3>
    <label>学名（属名首字母大写；种级用双名）</label>
    <input type="text" id="t-name" value="${esc(t.name)}" spellcheck="false">
    <label>命名人与年份</label>
    <input type="text" id="t-author" value="${esc(t.author || '')}" spellcheck="false">
    <label>分布（如 India / China (Guangdong)，可留空）</label>
    <input type="text" id="t-dist" value="${esc(t.distribution || '')}" spellcheck="false">
    <label class="checkline"><input type="checkbox" id="t-showdist" ${
      t.show_dist ? 'checked' : ''
    }> 把分布排进检索表（写在条目文字末尾，括号内）</label>
    <div class="foot">
      <button class="danger" id="t-del">删除此分类单元</button>
      <button id="t-up" title="上移">↑</button>
      <button id="t-down" title="下移">↓</button>
      <span class="spacer"></span>
      <button id="t-cancel">取消</button>
      <button class="primary" id="t-ok">保存</button>
    </div>
  </div>`;
  m.classList.remove('hidden');
  $('#t-name').focus();
}

// ---------------- 手工分组 ----------------
let splitEditId = null;
let splitContext = [];

function openSplitModal(contextIds, splitId) {
  const m = $('#modal');
  const sp = splitId ? (S.splits || []).find((x) => x.id === splitId) : null;
  const host = splitId ? (S.couplets || []).find((c) => c.split === splitId) : null;
  splitEditId = splitId;
  // 编辑时以这一支"现在"的组成为准：已经分出去的种不该再出现在清单里
  splitContext = host ? host.taxa.slice() : sp ? sp.context.slice() : (contextIds || []).slice();
  const subset = sp ? new Set(sp.subset) : new Set();
  const taxa = S.taxa.filter((t) => splitContext.includes(t.id));

  const rows = taxa
    .map(
      (t) => `<label class="splitrow">
        <input type="checkbox" value="${t.id}" ${subset.has(t.id) ? 'checked' : ''}>
        <span class="sname">${esc(t.name)}</span>
        <span class="sauth">${esc(t.author || '')}</span>
      </label>`
    )
    .join('');

  m.innerHTML = `<div class="box">
    <h3>手工分组</h3>
    <p class="tip">这一支现在是 <b>${taxa.length}</b> 个种。勾出要先分出去的种，保存即可——<b>文字可以先不写</b>，会占位成「（待写）」，之后在分支树里点 ✎ 补。</p>
    <div id="s-list" class="splitlist">${rows}</div>
    <label>勾选的这几种 —— 一条的条目文字（可留空）</label>
    <input type="text" id="s-lead-sub" value="${esc(sp ? sp.lead_subset : '')}" placeholder="（待写）">
    <label>其余的种 —— 另一条的条目文字（可留空）</label>
    <input type="text" id="s-lead-rest" value="${esc(sp ? sp.lead_rest : '')}" placeholder="（待写）">
    ${sp ? '' : `<div id="s-pair" class="pairbox hidden">
      <div class="tip">只勾了两个种？顺便把这两个种之间也分出条目（可选，留空就只做上面的分组）。</div>
      <label id="s-pair-a-label">第一个种</label>
      <input type="text" id="s-lead-a" placeholder="（待写）">
      <label id="s-pair-b-label">第二个种</label>
      <input type="text" id="s-lead-b" placeholder="（待写）">
    </div>`}
    <div class="foot">
      ${sp ? '<button class="danger" id="s-del">删除这条规则</button>' : ''}
      ${sp ? '<button id="s-promote" title="把这一支提到本组的第一问，其余各支顺次后移">提到本组最前</button>' : ''}
      <span class="spacer"></span>
      <button id="s-cancel">取消</button>
      <button class="primary" id="s-ok">保存</button>
    </div>
  </div>`;
  m.classList.remove('hidden');
  if (!sp) {
    const sync = () => {
      const checked = $$('#s-list input:checked').map((i) => i.value);
      const box = $('#s-pair');
      if (!box) return;
      box.classList.toggle('hidden', checked.length !== 2);
      if (checked.length === 2) {
        const names = checked.map((id) => (S.taxa.find((t) => t.id === id) || {}).name || id);
        $('#s-pair-a-label').textContent = names[0] + ' —— 这一条的条目文字';
        $('#s-pair-b-label').textContent = names[1] + ' —— 另一条的条目文字';
      }
    };
    $('#s-list').addEventListener('change', sync);
  }
}

function editLead(splitId, tag) {
  const sp = (S.splits || []).find((x) => x.id === splitId);
  if (!sp) return;
  const cur = tag === 'rest' ? sp.lead_rest : sp.lead_subset;
  const next = prompt('这一条的条目文字（留空 = 待写）', cur || '');
  if (next === null) return;
  const payload = {
    context: sp.context,
    subset: sp.subset,
    lead_subset: tag === 'rest' ? sp.lead_subset : next.trim(),
    lead_rest: tag === 'rest' ? next.trim() : sp.lead_rest,
  };
  mutate('update_split', { id: splitId, ...payload });
}

async function saveSplit() {
  const subset = $$('#s-list input:checked').map((i) => i.value);
  if (!subset.length) return alert('至少勾一个种');
  if (subset.length === splitContext.length) return alert('不能把整组都勾上，至少留一个种在另一条');
  const payload = {
    context: splitContext,
    subset,
    lead_subset: $('#s-lead-sub').value.trim(),
    lead_rest: $('#s-lead-rest').value.trim(),
  };
  if (splitEditId) {
    mutate('update_split', { id: splitEditId, ...payload }).then(closeModal);
    return;
  }
  const a = ($('#s-lead-a') || {}).value || '';
  const b = ($('#s-lead-b') || {}).value || '';
  const innerSubset = subset.length === 2 && (a.trim() || b.trim()) ? [subset[0]] : null;
  await mutate('add_split', payload);
  if (innerSubset) {
    await mutate('add_split', {
      context: subset,
      subset: innerSubset,
      lead_subset: a.trim(),
      lead_rest: b.trim(),
    });
  }
  closeModal();
}

// ---------------- 事件 ----------------
document.addEventListener('click', (e) => {
  const p = $('#picker');
  if (!p.classList.contains('hidden') && !p.contains(e.target) && !e.target.closest('td.cell')) hidePicker();
});

document.addEventListener('keydown', (e) => {
  if (e.key === 'Escape') {
    hidePicker();
    closeModal();
  }
});

document.addEventListener('click', (e) => {
  const act = e.target.closest('[data-act]');
  if (!act) return;
  if (act.dataset.act === 'addchar') {
    mutate('add_char', { name: '新性状' }).then(() => {
      const last = S.characters[S.characters.length - 1];
      if (last) openCharModal(last.id);
    });
  } else if (act.dataset.act === 'addtaxon') {
    mutate('add_taxon', { name: 'New genus' }).then(() => {
      const last = S.taxa[S.taxa.length - 1];
      if (last) openTaxonModal(last.id);
    });
  } else if (act.dataset.act === 'deltaxon') {
    if (confirm('删除该分类单元？')) mutate('del_taxon', { id: act.dataset.id });
  }
});

document.addEventListener('click', (e) => {
  const id = e.target.id;
  if (id === 'm-ok') {
    const states = collectStates();
    if (!states.length) return;
    mutate('save_char', { id: editingChar, name: $('#m-name').value.trim() || '未命名性状', states }).then(closeModal);
  } else if (id === 'm-del') {
    if (confirm('删除该性状？矩阵中该列一起删除。')) mutate('del_char', { id: editingChar }).then(closeModal);
  } else if (id === 't-ok') {
    mutate('save_taxon', {
      id: editingTaxon,
      name: $('#t-name').value.trim() || '未命名',
      author: $('#t-author').value.trim(),
      distribution: ($('#t-dist') || {}).value || '',
      show_dist: !!($('#t-showdist') || {}).checked,
    }).then(closeModal);
  } else if (id === 't-del') {
    if (confirm('删除该分类单元？')) mutate('del_taxon', { id: editingTaxon }).then(closeModal);
  } else if (id === 'm-left' || id === 'm-right') {
    const i = S.characters.findIndex((c) => c.id === editingChar);
    const to = id === 'm-left' ? i - 1 : i + 1;
    if (to >= 0 && to < S.characters.length)
      mutate('move_char', { id: editingChar, to }).then(() => openCharModal(editingChar));
  } else if (id === 't-up' || id === 't-down') {
    const i = S.taxa.findIndex((t) => t.id === editingTaxon);
    const to = id === 't-up' ? i - 1 : i + 1;
    if (to >= 0 && to < S.taxa.length)
      mutate('move_taxon', { id: editingTaxon, to }).then(() => openTaxonModal(editingTaxon));
  }
});

$('#gridwrap').addEventListener('click', (e) => {
  if (dragging) {
    dragging = false;
    return;
  }
  const td = e.target.closest('td.cell');
  if (td) return showPicker(td);
  const th = e.target.closest('th.col');
  if (th) return openCharModal(th.dataset.char);
  const rh = e.target.closest('th.rowh');
  if (rh) openTaxonModal(rh.dataset.taxon);
});

$('#tree').addEventListener('click', (e) => {
  const add = e.target.closest('[data-split-group]');
  if (add) {
    e.stopPropagation();
    openSplitModal(add.dataset.splitGroup.split(','), null);
    return;
  }
  const pen = e.target.closest('[data-split-lead]');
  if (pen) {
    e.stopPropagation();
    editLead(pen.dataset.splitLead, pen.dataset.leadTag);
    return;
  }
  const edit = e.target.closest('[data-split-edit]');
  if (edit) {
    e.stopPropagation();
    openSplitModal(null, edit.dataset.splitEdit);
    return;
  }
  const line = e.target.closest('.tline');
  if (!line) return;
  if (line.dataset.id) {
    focusTarget({ ids: [line.dataset.id] }, null);
    $$('.tline.active').forEach((el) => el.classList.remove('active'));
    line.classList.add('active');
    return;
  }
  const row = treeRows[Number(line.dataset.i)];
  if (!row) return;
  const active = line.classList.contains('active');
  $$('.tline.active').forEach((el) => el.classList.remove('active'));
  if (active) {
    clearFocus();
    return;
  }
  line.classList.add('active');
  focusTarget(row.lead.target, row.couplet);
});

$('#preview').addEventListener('click', (e) => {
  const line = e.target.closest('.pline');
  if (!line) return;
  const ids = (line.dataset.ids || '').split(',').filter(Boolean);
  if (ids.length) focusTarget({ ids, char: line.dataset.char }, Number(line.dataset.n));
});

$('#gridwrap').addEventListener('dragstart', (e) => {
  const th = e.target.closest('th.col');
  if (th) {
    dragging = true;
    e.dataTransfer.setData('text/plain', 'char:' + th.dataset.char);
    e.dataTransfer.effectAllowed = 'move';
    return;
  }
  const rh = e.target.closest('th.rowh');
  if (rh) {
    dragging = true;
    e.dataTransfer.setData('text/plain', 'taxon:' + rh.dataset.taxon);
    e.dataTransfer.effectAllowed = 'move';
  }
});

$('#gridwrap').addEventListener('dragover', (e) => {
  if (e.target.closest('th.col') || e.target.closest('th.rowh')) e.preventDefault();
});

$('#gridwrap').addEventListener('drop', (e) => {
  const data = e.dataTransfer.getData('text/plain') || '';
  const [kind, id] = data.split(':');
  if (!id) return;
  e.preventDefault();
  if (kind === 'char') {
    const th = e.target.closest('th.col');
    if (!th) return;
    mutate('move_char', { id, to: S.characters.findIndex((c) => c.id === th.dataset.char) });
  } else {
    const rh = e.target.closest('th.rowh');
    if (!rh) return;
    mutate('move_taxon', { id, to: S.taxa.findIndex((t) => t.id === rh.dataset.taxon) });
  }
});

$('#picker').addEventListener('click', (e) => {
  const opt = e.target.closest('.opt');
  if (!opt || !pickerCell) return;
  const cell = pickerCell;
  hidePicker();
  mutate('set_cell', { taxon: cell.taxon, char: cell.char, value: opt.dataset.v });
});

$('#modal').addEventListener('click', (e) => {
  if (e.target.id === 'modal') return closeModal();
  const id = e.target.id;
  if (id === 'm-addstate') {
    const rows = $$('#m-states .staterow');
    const last = rows.length ? rows[rows.length - 1].querySelector('.code').value.trim() : '-1';
    const next = /^\d+$/.test(last) ? String(Number(last) + 1) : '2';
    const div = document.createElement('div');
    div.innerHTML = stateRow({ code: next, text: '' });
    $('#m-states').appendChild(div.firstElementChild);
    return;
  }
  if (id === 's-ok') return saveSplit();
  if (id === 's-cancel') return closeModal();
  if (id === 's-promote') {
    mutate('promote_split', { id: splitEditId }).then(closeModal);
    return;
  }
  if (id === 's-del') {
    if (confirm('删除这条手工分组？')) mutate('del_split', { id: splitEditId }).then(closeModal);
    return;
  }
  if (e.target.dataset.delstate) return e.target.closest('.staterow').remove();
  if (id === 'm-cancel' || id === 't-cancel') return closeModal();
});

function syncPickBar() {
  const bar = $('#pickbar');
  $('#pickcount').textContent = picked.size;
  bar.classList.toggle('hidden', picked.size === 0);
}

$('#tree').addEventListener('change', (e) => {
  const cb = e.target.closest('.picksel');
  if (!cb) return;
  const ids = cb.dataset.ids.split(',').filter(Boolean);
  ids.forEach((id) => (cb.checked ? picked.add(id) : picked.delete(id)));
  syncPickBar();
  renderTree();
});

$('#clearpick').addEventListener('click', () => {
  picked.clear();
  syncPickBar();
  renderTree();
});

// 每个对偶下面都有哪些种
function subtreeSets() {
  const byN = new Map(S.couplets.map((c) => [c.n, c]));
  const memo = new Map();
  const walk = (n) => {
    if (memo.has(n)) return memo.get(n);
    const c = byN.get(n);
    const set = new Set();
    if (c) {
      c.leads.forEach((l) => {
        if (l.target.kind === 'couplet') walk(l.target.n).forEach((x) => set.add(x));
        else l.target.ids.forEach((x) => set.add(x));
      });
    }
    memo.set(n, set);
    return set;
  };
  if (byN.has(1)) walk(1);
  return memo;
}

$('#dosplit').addEventListener('click', async () => {
  const sets = subtreeSets();
  const chosen = [...picked];
  let host = null;
  for (const [n, set] of sets) {
    if (chosen.every((id) => set.has(id))) {
      if (!host || set.size < host.set.size) host = { n, set };
    }
  }
  if (!host) return alert('这些种不在同一个分支里，先分开处理');
  if (host.set.size === chosen.length) return alert('这一支里全是选中的种，没有"其余"可以对照');
  await mutate('add_split', {
    context: [...host.set],
    subset: chosen,
    lead_subset: '',
    lead_rest: '',
  });
  picked.clear();
  syncPickBar();
});

$('#tree-toggle').addEventListener('click', () => {
  const pane = $('#pane-tree');
  pane.classList.toggle('collapsed');
  $('#tree-toggle').textContent = pane.classList.contains('collapsed') ? '展开' : '收起';
});

$('#splitter').addEventListener('mousedown', (e) => {
  const pane = $('#pane-tree');
  const startY = e.clientY;
  const startH = pane.getBoundingClientRect().height;
  const total = document.querySelector('.right').getBoundingClientRect().height;
  const move = (ev) => {
    const h = Math.min(total * 0.8, Math.max(90, startH - (ev.clientY - startY)));
    pane.style.flex = `0 0 ${h}px`;
  };
  const up = () => {
    document.removeEventListener('mousemove', move);
    document.removeEventListener('mouseup', up);
  };
  document.addEventListener('mousemove', move);
  document.addEventListener('mouseup', up);
  e.preventDefault();
});

$('#undo').addEventListener('click', () => history('undo'));
$('#redo').addEventListener('click', () => history('redo'));

document.addEventListener('keydown', (e) => {
  if (!(e.metaKey || e.ctrlKey) || e.key.toLowerCase() !== 'z') return;
  if (document.activeElement && /INPUT|TEXTAREA/.test(document.activeElement.tagName)) return;
  e.preventDefault();
  history(e.shiftKey ? 'redo' : 'undo');
});

$('#ptitle').addEventListener('change', (e) => mutate('set_title', { title: e.target.value }));

$('#export').addEventListener('click', async () => {
  try {
    const r = await request('/api/export', {});
    flash('已导出：' + (r.path || r.error || '完成'));
  } catch (err) {
    flash('导出失败：' + err.message);
  }
});

window.addEventListener('resize', () => {
  if (S) renderPreview();
});

load();
