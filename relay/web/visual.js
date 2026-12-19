const esc = s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const THEMES = {
  ink:{label:'曜石墨',bg:'#1E1E1C',hi:'#3D3C38'},
  amber:{label:'琥珀金',bg:'#C8711B',hi:'#E6953E'},
  moss:{label:'苔原绿',bg:'#1B5E49',hi:'#2F856A'},
  cobalt:{label:'钴石蓝',bg:'#244BC5',hi:'#4A72EC'},
  clay:{label:'赤陶红',bg:'#B84228',hi:'#DC654A'},
};
const I = {
  progress:'<path d="M11 2a8 8 0 1 1-9 9M2.5 7l1-2M6 3l2-1m-2 8 3 3 5-5"/>',
  shield:'<path d="M10 2l7 3v5c0 5-7 8-7 8s-7-3-7-8V5Z"/><path d="m7 10 2 2 4-4"/>',
  search:'<circle cx="9" cy="9" r="6"/><path d="m13.5 13.5 4 4"/>',
  person:'<circle cx="10" cy="7" r="3.1"/><path d="M3 17v-1c0-5 14-5 14 0v1"/>',
  paper:'<path d="M5 2h7l4 4v11a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V3a1 1 0 0 1 1-1Zm6 0v5h5M7 11h6M7 14h4"/>',
  chat:'<path d="M4 5.5h12a1 1 0 0 1 1 1v7a1 1 0 0 1-1 1H9l-4 3v-3H4a1 1 0 0 1-1-1v-7a1 1 0 0 1 1-1z"/>',
  follow:'<circle cx="10" cy="10" r="7"/><path d="M10 6v4l2.5 2"/>',
  ideas:'<path d="M7.5 15.5h5M8 17.5h4M10 3a5 5 0 0 0-3 9c.6.5 1 1.2 1 2h4c0-.8.4-1.5 1-2a5 5 0 0 0-3-9z"/>',
  team:'<circle cx="7" cy="7.5" r="2.5"/><circle cx="14" cy="8.5" r="2"/><path d="M2.5 16c.6-2.5 2.4-4 4.5-4s3.9 1.5 4.5 4M11.5 13.2c.7-.8 1.6-1.2 2.5-1.2 1.8 0 3.1 1.3 3.5 3.5"/>',
  memory:'<path d="M5 3.5h9a1.5 1.5 0 0 1 1.5 1.5v11.5H6.5A1.5 1.5 0 0 1 5 15z"/><path d="M5 15a1.5 1.5 0 0 1 1.5-1.5h9"/>',
  cal:'<rect x="3.5" y="4.5" width="13" height="12" rx="2"/><path d="M3.5 8.5h13M7 3v3M13 3v3"/>',
  tray:'<path d="M3.5 11.5 5.5 4.5h9l2 7v4a1 1 0 0 1-1 1h-11a1 1 0 0 1-1-1z"/><path d="M3.5 11.5h4l1 2h3l1-2h4"/>',
  menu:'<path d="M3.5 6h13M3.5 10h13M3.5 14h13"/>', close:'<path d="M5 5l10 10M15 5 5 15"/>', back:'<path d="M12 4.5 6.5 10l5.5 5.5"/>',
  at:'<circle cx="10" cy="10" r="3"/><path d="M13 10v1.2a2.3 2.3 0 0 0 4.5.3A7.5 7.5 0 1 0 14 16.5"/>', up:'<path d="M10 15.5v-11M5.5 9 10 4.5 14.5 9"/>',
  chev:'<path d="m8 5 5 5-5 5"/>', eye:'<path d="M2 10s3-5.5 8-5.5S18 10 18 10s-3 5.5-8 5.5S2 10 2 10z"/><circle cx="10" cy="10" r="2.2"/>', clock:'<circle cx="10" cy="10" r="7"/><path d="M10 6v4l2.5 2"/>',
  plus:'<path d="M10 4.5v11M4.5 10h11"/>',
};
const ico = (k, cls='i') => `<svg class="${cls}" viewBox="0 0 20 20" aria-hidden="true">${I[k]}</svg>`;
function mascot(size){
  const st = mascotState(), fx = size >= 40, th = THEMES[S.persona.theme] || THEMES.ink;
  return `<svg class="mascot m-${st}${fx?' fx':''}" width="${size}" height="${size}" viewBox="0 0 64 64" aria-hidden="true">
    <g class="beacon">
      <circle class="beacon-ring" cx="32" cy="8.5" r="3.6" fill="none" stroke-width="1.5"/>
      <circle class="beacon-dot" cx="32" cy="8.5" r="3.2"/>
    </g>
    <g class="body-grp">
      <path d="M32 14C48.5 14 54 21.5 54 36.5 54 51.5 47.5 58 32 58 16.5 58 10 51.5 10 36.5 10 21.5 15.5 14 32 14Z" fill="${th.bg}"/>
      <path d="M32 15.5C46 15.5 51.5 21.5 51.5 34.5 51.5 24 45 18.5 32 18.5 19 18.5 12.5 24 12.5 34.5 12.5 21.5 18 15.5 32 15.5Z" fill="${th.hi}" opacity=".55"/>
      <ellipse cx="22.5" cy="23.5" rx="6.5" ry="2.6" fill="#fff" opacity=".16" transform="rotate(-18 22.5 23.5)"/>
      <g class="look">
        <g class="eyes-open">
          <rect x="21.5" y="30" width="5.2" height="11.2" rx="2.6" fill="#FAF8F3"/>
          <rect x="37.3" y="30" width="5.2" height="11.2" rx="2.6" fill="#FAF8F3"/>
        </g>
        <g class="eyes-closed" stroke="#FAF8F3" stroke-width="2.6" fill="none" stroke-linecap="round">
          <path d="M20.5 36.2h7.2"/>
          <path d="M36.3 36.2h7.2"/>
        </g>
      </g>
    </g>
    ${fx ? '<text class="zz" x="49" y="18" font-size="11" font-weight="700" fill="#8A8882" font-family="ui-monospace,monospace">z</text>' : ''}
  </svg>`;
}
function layout(list){
  list.sort((a,b) => a.s-b.s || b.e-a.e);
  let cl = [], end = -1;
  const flush = () => { const lanes = []; cl.forEach(ev => { let i = lanes.findIndex(x => x <= ev.s); if(i < 0){ i = lanes.length; lanes.push(0); } lanes[i] = Math.max(ev.e, ev.s+30); ev.lane = i; }); cl.forEach(ev => ev.lanes = lanes.length); cl = []; };
  list.forEach(ev => { if(ev.s >= end){ flush(); end = -1; } cl.push(ev); end = Math.max(end, ev.e, ev.s+30); }); flush();
  return list;
}
