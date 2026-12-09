// Proposed sidebar: grouped by task, most-used first. data-on on <body> picks the active item.
(function () {
  const on = document.body.dataset.on;
  const groups = [
    ['WORK', [['inbox', '⬇', 'Inbox', '12'], ['batches', '▤', 'Batches']]],
    ['LEDGER', [['receipts', '₹', 'Receipts'], ['vendors', '☺', 'Vendors']]],
    ['INSIGHT', [['dashboard', '▦', 'Dashboard'], ['budgets', '◔', 'Budgets'], ['reports', '▥', 'Reports']]],
    ['OUTPUT', [['exports', '⇩', 'Exports & Templates']]],
  ];
  let html = `<div class="brand"><div class="logo">AA</div><div><b>AuditArk</b><small>FINANCIAL LEDGER</small></div></div>
    <div class="search">🔍&nbsp; Search receipts, items, GSTIN…</div><div class="nav">`;
  for (const [g, items] of groups) {
    html += `<div class="grp">${g}</div>`;
    for (const [k, ic, label, badge] of items) {
      html += `<a class="${k === on ? 'on' : ''}"><span class="ic">${ic}</span>${label}${badge ? `<span class="badge">${badge}</span>` : ''}</a>`;
    }
  }
  html += `</div><div class="foot"><div class="nav" style="margin:0 -12px 8px"><a class="${on === 'settings' ? 'on' : ''}"><span class="ic">⚙</span>Settings</a></div>
    <div class="user"><div class="av">AD</div><div style="flex:1"><b>admin</b><div style="opacity:.6;font-size:10.5px">Admin</div></div>⎋</div></div>`;
  document.querySelector('.side').innerHTML = html;
})();
