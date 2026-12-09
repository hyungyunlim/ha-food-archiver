// Food Archiver 냉장고 지도 카드: type: custom:food-archiver-card
// 빌드 없는 custom element 하나. 통합이 정적 경로로 내주고, extra module과 대시보드 리소스(?v=N) 두 길로 실린다.
// 데이터: websocket food_archiver/subscribe(보드가 바뀔 때마다 통째로). 동작: food_archiver.* 서비스,
// 사진: HA 로그인으로 막힌 /api/food_archiver/product_image/{product_id}(서버 토큰은 HA 안에만).
// 칸 배치는 보드 places 그대로(보관 장소마다 기둥. 패널 지도·앱과 같은 순서). 끌기: Pointer Events, 터치는 300ms 길게 눌러 시작.
// 폰에서 끌기가 불편하면 시트 [옮기기] → 칸 누르기(패널 [이동]과 같은 흐름).
// 통합 0.4부터 되는 것(그 전 통합에서는 단추가 안 보임): 날짜 고치기(edit 서비스), 장보기에 추가(add_shopping의 product_id),
// 오늘 뭐 해 먹지(보드에 얹힌 recipes).
// 보기는 지도 ↔ 목록(앱 재고 화면처럼: 찾기, 곧 끝나요·조금 남음·자리 미정으로 거르기, 정렬. 고른 보기·정렬은 그 브라우저에 기억).
// 통합 0.5부터: [보관 장소] — 형태를 골라 장소 더하기, 이름 바꾸기·지우기, 칸 더하기·이름·지우기(앱 설정 > 보관 장소와 같은 서버 길).
// 통합 0.8.1부터 화면 언어: HA 사용자 언어(hass.language)가 한국어면 한국어, 영어면 영어, 둘 다 아니면 가구 언어(보드 home.lang).
// 글자는 쓰는 곳 옆에 tr('한국어', 'English')로(패널 server/src/panel/screens.ts와 같은 방식). 장소·칸·상품 이름은 서버가 준 그대로.

// ponytail: 한 페이지의 hass는 하나라 언어도 모듈에 하나. 처음 값은 hass가 오기 전에 그리는 "불러오는 중…"과 카드 고르기 목록용.
let LANG = /^ko/.test(document.documentElement.lang || navigator.language) ? 'ko' : 'en';
const tr = (ko, en) => (LANG === 'en' ? en : ko);
const langOf = (hass, board) => {
  const l = hass?.language ?? '';
  return l.startsWith('ko') ? 'ko' : l.startsWith('en') ? 'en' : board?.home?.lang === 'ko' ? 'ko' : 'en';
};
const nItems = (n) => tr(`${n}개`, `${n} ${n === 1 ? 'item' : 'items'}`);
const WEEK_EN = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];

const URGENT_DAYS = 2; // 이 안이면 검은 칩(패널과 같음)
const BADGE_DAYS = 7; // 이 안이면 D-day 표시
const LONG_PRESS_MS = 300;
const INBOX = () => tr('자리 미정', 'Unsorted');

const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);
// "[탄소중립]유기쌀떡국떡(500g/냉동)" → "유기쌀떡국떡" (서버 shortName과 같음)
const shortName = (n) => n.replace(/\[[^\]]*\]/g, '').replace(/\([^)]*\)?/g, '').replace(/\/.*$/, '').trim() || n;
const daysLeft = (d, today) => Math.round((Date.parse(d) - Date.parse(today)) / 86400000);
const md = (d) => `${Number(d.slice(5, 7))}/${Number(d.slice(8, 10))}`;
// 보관 장소(냉장고·팬트리·김치냉장고 …). places가 없는 옛 보드면 layout을 냉장고 하나로(앱 lib/board.tsx placesOf와 같음)
const placesOf = (b) => (b.places?.length ? b.places.filter((p) => p.columns.length) : b.layout.length ? [{ id: '', name: tr('냉장고', 'Fridge'), columns: b.layout }] : []);
const zonesOf = (b) => placesOf(b).flatMap((p) => p.columns.flatMap((c) => c.zones));
const trackOf = (c) => (c.door ? 'minmax(120px, 0.6fr)' : c.kind === 'freezer' ? 'minmax(200px, 1.8fr)' : 'minmax(230px, 2.2fr)');
// 칸 이름에서 이미 보이는 말(장소 이름, 냉장·냉동)을 뗀다: "팬트리 선반 1" → "선반 1", 영어 칸은 "Fridge shelf 1" → "Shelf 1"(패널 bareEn)
const zoneLabel = (place, col, z) => {
  if (col.door && col.zones.length === 1) return '';
  const name = (z.name.startsWith(`${place.name} `) ? z.name.slice(place.name.length + 1) : z.name).replace(/^(냉장|냉동)\s*/, '').replace(/^(?:fridge|freezer)\s+/i, '');
  return name === z.name ? name : name.charAt(0).toUpperCase() + name.slice(1);
};
// 재고를 장보기에 넣을 채널: 산 채널이 가구 지역의 살 곳(보드 home.channels)이면 그것, 아니면 어디서든(앱 channelOfItem. 매장 이름으로 어림하는 것은 뺌).
// home.channels가 없는 옛 서버면 한국 목록(통합 const.KR_CHANNELS와 같음)
const KR_CHANNELS = ['coupang', 'oasis', 'hansalim', 'kurly', 'costco'];
const channelOf = (item, b) => ((b.home?.channels ?? KR_CHANNELS).includes(item.channel) ? item.channel : 'any');

function chipOf(item, today) {
  const star = item.expiry_source === 'estimated' ? '*' : '';
  const left = item.expires_at ? daysLeft(item.expires_at, today) : null;
  let badge = '';
  if (left !== null && left < 0) badge = tr('지남', 'Expired') + star;
  else if (left === 0) badge = tr('오늘', 'Today') + star;
  else if (left !== null && left <= BADGE_DAYS) badge = tr(`D-${left}`, `${left}d`) + star;
  else if (item.level === 'low') badge = tr('조금', 'Low');
  else if (item.quantity > 1) badge = String(item.quantity);
  return { label: badge ? `${shortName(item.name)} ${badge}` : shortName(item.name), urgent: left !== null && left <= URGENT_DAYS, low: item.level === 'low', left };
}
// HA는 서비스가 거절한 까닭 앞에 "Validation error: "를 붙여 준다 → 떼고 보여 준다
const errText = (err) => String(err?.message ?? err).replace(/^Validation error: /, '');
const byExpiry = (a, b) => (a.expires_at ?? '9999').localeCompare(b.expires_at ?? '9999') || a.name.localeCompare(b.name);

// 목록 보기: 앱 lib/stockFilter.ts와 같은 규칙에서 찾기·상태·정렬만(산 곳·분류·제조사로 거르기는 앱에)
const SOON_DAYS = 3; // 앱 홈 "곧 끝나요"와 같은 기준
const STATUS_LABEL = { soon: ['곧 끝나요', 'Expiring soon'], low: ['조금 남음', 'Running low'], inbox: ['자리 미정', 'Unsorted'] };
const SORT_LABEL = { expiry: ['유통기한순', 'Use-by date'], recent: ['최근 넣은 순', 'Recently added'], name: ['이름순', 'Name'], zone: ['칸 순', 'Shelf'] };
const KIND_LABEL = { fridge: ['냉장', 'Fridge'], freezer: ['냉동', 'Freezer'], room: ['실온', 'Pantry'] };
// status 안에서는 "또는", 찾는 말은 모두 들어 있어야. zoneOrder: 칸 id → 지도 순서(자리 미정이 맨 앞)
function listItems(items, { q, status, sort }, today, zoneOrder) {
  const words = q.trim().toLowerCase().split(/\s+/).filter(Boolean);
  const out = items.filter((i) => {
    if (status.size) {
      const soon = !!i.expires_at && daysLeft(i.expires_at, today) <= SOON_DAYS;
      if (![...status].some((st) => (st === 'soon' ? soon : st === 'low' ? i.level === 'low' : !i.zone_id))) return false;
    }
    const hay = [i.name, i.brand, i.maker, i.category, i.store].filter(Boolean).join(' ').toLowerCase();
    return words.every((w) => hay.includes(w));
  });
  const byName = (a, b) => shortName(a.name).localeCompare(shortName(b.name), LANG);
  const exp = (a, b) => (a.expires_at ?? '9999').localeCompare(b.expires_at ?? '9999') || byName(a, b);
  const zone = (i) => (i.zone_id ? (zoneOrder.get(i.zone_id) ?? 9999) : -1);
  const cmp = { expiry: exp, recent: (a, b) => (b.added_at ?? '').localeCompare(a.added_at ?? '') || byName(a, b), name: byName, zone: (a, b) => zone(a) - zone(b) || exp(a, b) };
  return out.sort(cmp[sort] ?? exp);
}
// 고른 보기·정렬은 이 브라우저에만(없거나 막혀 있어도 그냥 기본값)
const saved = (k) => {
  try {
    return localStorage.getItem(`food-archiver.${k}`);
  } catch {
    return null;
  }
};
const save = (k, v) => {
  try {
    localStorage.setItem(`food-archiver.${k}`, v);
  } catch {
    /* 저장이 막힌 브라우저 */
  }
};

// 사진: 긴 변 1024px JPEG, 1MB 안(서버 한도)
async function toJpeg(file) {
  let src;
  try {
    src = await createImageBitmap(file, { imageOrientation: 'from-image' });
  } catch {
    src = await new Promise((resolve, reject) => {
      const img = new Image();
      img.onload = () => resolve(img);
      img.onerror = () => reject(new Error(tr('사진을 열지 못했어요', "Couldn't open the photo")));
      img.src = URL.createObjectURL(file);
    });
  }
  const k = Math.min(1, 1024 / Math.max(src.width, src.height));
  const canvas = document.createElement('canvas');
  canvas.width = Math.round(src.width * k);
  canvas.height = Math.round(src.height * k);
  canvas.getContext('2d').drawImage(src, 0, 0, canvas.width, canvas.height);
  let blob;
  for (let q = 0.85; q > 0.3; q -= 0.15) {
    blob = await new Promise((r) => canvas.toBlob(r, 'image/jpeg', q));
    if (blob && blob.size <= 1000000) break;
  }
  return blob;
}

const CARD_CSS = `
:host { display: block; }
ha-card { padding: 12px 12px 8px; color: var(--primary-text-color); }
.head { display: flex; justify-content: space-between; align-items: center; gap: 8px; flex-wrap: wrap; margin: 0 4px 8px; }
.tools { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.seg { display: inline-flex; border: 1px solid var(--divider-color); border-radius: 8px; overflow: hidden; }
.seg button, .tool { font: inherit; font-size: 0.85em; padding: 5px 10px; border: none; background: none; color: var(--primary-text-color); cursor: pointer; }
.seg button.on { background: var(--primary-color); color: var(--text-primary-color, #fff); }
.tool { border: 1px solid var(--divider-color); border-radius: 8px; }
.filters { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; margin: 0 2px 8px; }
.filters input, .filters select { font: inherit; font-size: 0.9em; padding: 6px 8px; border-radius: 8px; border: 1px solid var(--divider-color);
  background: var(--card-background-color, var(--ha-card-background, #fff)); color: var(--primary-text-color); color-scheme: light dark; }
.filters input { flex: 1 1 140px; min-width: 0; }
.fchip { font: inherit; font-size: 0.85em; padding: 5px 10px; border-radius: 999px; border: 1px solid var(--divider-color); background: none; color: var(--primary-text-color); cursor: pointer; }
.fchip.on { background: var(--primary-color); color: var(--text-primary-color, #fff); border-color: var(--primary-color); }
.li { font: inherit; text-align: left; display: flex; align-items: center; gap: 10px; width: 100%; padding: 8px 4px; border: none; border-top: 1px solid var(--divider-color);
  background: none; color: var(--primary-text-color); cursor: pointer; }
.li:first-child { border-top: none; }
.li .main { flex: 1 1 auto; min-width: 0; }
.li .name, .li .sub { display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.li .sub { font-size: 0.8em; color: var(--secondary-text-color); }
.li .when { flex: none; font-size: 0.85em; padding: 2px 8px; border-radius: 6px; border: 1.5px solid transparent; }
.li .when.urgent { background: var(--primary-text-color); color: var(--card-background-color, var(--ha-card-background, #fff)); }
.li.low .when { border: 1.5px dashed var(--primary-text-color); }
.title { font-size: 1.25em; font-weight: 600; }
.date { color: var(--secondary-text-color); }
.inbox { border: 1px dashed var(--divider-color); border-radius: 10px; padding: 6px 8px; margin-bottom: 10px; }
.inbox.empty { border-style: solid; color: var(--secondary-text-color); font-size: 0.9em; }
.label { font-size: 0.8em; color: var(--secondary-text-color); margin: 0 0 4px 2px; }
.scroller { overflow-x: auto; -webkit-overflow-scrolling: touch; padding-bottom: 4px; }
.place-title { font-weight: 600; margin: 10px 4px 6px; }
.today { margin: 8px 4px 0; font-size: 0.9em; }
.today b { font-weight: 600; margin-right: 6px; }
.today span { color: var(--secondary-text-color); }
.cols { display: grid; gap: 8px; }
.col-title { font-weight: 600; font-size: 0.9em; margin: 0 0 4px 4px; white-space: nowrap; }
.box { border: 2px solid var(--primary-text-color); border-radius: 10px; display: flex; flex-direction: column; height: calc(100% - 26px); min-height: 120px; overflow: hidden; }
.zone { flex: 1 1 auto; min-height: 52px; padding: 4px 6px 6px; border-top: 1px solid var(--divider-color); }
.zone:first-child { border-top: none; }
.pick { position: sticky; top: 0; z-index: 2; display: flex; align-items: center; justify-content: space-between; gap: 8px; margin: 0 0 8px;
  padding: 8px 10px; border-radius: 10px; background: var(--primary-color); color: var(--text-primary-color, #fff); font-weight: 500; }
.pick button { font: inherit; padding: 6px 14px; border-radius: 8px; border: none; background: var(--card-background-color, #fff); color: var(--primary-text-color); cursor: pointer; }
.picking .zone { cursor: pointer; }
.picking .zone:hover, .picking .zone:active { background: rgba(var(--rgb-primary-color, 3, 169, 244), 0.18); }
.inbox.drop { background: rgba(var(--rgb-primary-color, 3, 169, 244), 0.18); border-color: var(--primary-color); border-style: solid; }
.picking-inbox { cursor: pointer; }
.zone.drop { background: rgba(var(--rgb-primary-color, 3, 169, 244), 0.18); outline: 2px solid var(--primary-color); outline-offset: -2px; }
.chips { display: flex; flex-wrap: wrap; gap: 5px; }
.chip { font: inherit; font-size: 0.85em; line-height: 1.2; display: inline-flex; align-items: center; gap: 5px; max-width: 100%;
  padding: 4px 9px; border-radius: 8px; border: 1.5px solid var(--primary-text-color); background: var(--card-background-color, var(--ha-card-background, #fff));
  color: var(--primary-text-color); cursor: grab; user-select: none; -webkit-user-select: none; -webkit-touch-callout: none; touch-action: manipulation; }
.chip span { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.chip.urgent { background: var(--primary-text-color); color: var(--card-background-color, var(--ha-card-background, #fff)); }
.chip.low { border-style: dashed; }
.chip.pending { opacity: 0.55; }
.chip.lifted { opacity: 0.3; }
.chip img { width: 26px; height: 26px; object-fit: cover; border-radius: 5px; margin: -2px 0 -2px -5px; }
.foot { display: flex; justify-content: space-between; gap: 8px; flex-wrap: wrap; color: var(--secondary-text-color); font-size: 0.8em; margin: 8px 4px 0; }
.msg { padding: 16px; color: var(--secondary-text-color); }
.toast { position: sticky; bottom: 4px; margin-top: 6px; padding: 8px 10px; border-radius: 8px; background: var(--error-color, #db4437); color: #fff; font-size: 0.85em; }
`;

// 끄는 칩과 품목 시트는 body 아래 따로 둔다(섹션 보기의 container-type 안에서는 position: fixed가 화면 기준이 아님).
const LAYER_CSS = `
.ghost { position: fixed; left: 0; top: 0; z-index: 10000; pointer-events: none; padding: 4px 9px; border-radius: 8px; font-size: 14px;
  border: 1.5px solid var(--primary-text-color); background: var(--card-background-color, #fff); color: var(--primary-text-color);
  box-shadow: 0 6px 18px rgba(0,0,0,0.3); white-space: nowrap; font-family: var(--ha-font-family-body, Roboto, sans-serif); }
.ghost.urgent { background: var(--primary-text-color); color: var(--card-background-color, #fff); }
.backdrop { position: fixed; inset: 0; z-index: 9999; background: rgba(0,0,0,0.45); display: flex; align-items: flex-end; justify-content: center; }
.sheet { width: min(480px, 100%); max-height: 90vh; overflow-y: auto; box-sizing: border-box; padding: 18px 18px calc(18px + env(safe-area-inset-bottom));
  border-radius: 16px 16px 0 0; background: var(--card-background-color, #fff); color: var(--primary-text-color);
  font-family: var(--ha-font-family-body, Roboto, sans-serif); }
@media (min-width: 600px) { .backdrop { align-items: center; } .sheet { border-radius: 16px; } }
.sheet h2 { font-size: 1.15em; margin: 0 0 10px; line-height: 1.35; }
.sheet img { width: 100%; max-height: 240px; object-fit: contain; border-radius: 10px; margin-bottom: 10px; background: var(--secondary-background-color); }
.row { display: flex; gap: 8px; margin: 4px 0; font-size: 0.95em; }
.row b { flex: 0 0 72px; color: var(--secondary-text-color); font-weight: 500; }
.acts { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; margin-top: 14px; }
.acts button { font: inherit; padding: 11px 8px; border-radius: 10px; border: 1px solid var(--divider-color); background: var(--secondary-background-color, #f5f5f5);
  color: var(--primary-text-color); cursor: pointer; }
.acts button.primary { background: var(--primary-color); color: var(--text-primary-color, #fff); border-color: var(--primary-color); }
.acts button:disabled { opacity: 0.5; }
.acts .wide { grid-column: 1 / -1; }
.err { color: var(--error-color, #db4437); margin-top: 10px; font-size: 0.9em; }
.edit { margin-top: 14px; }
.edit label { display: block; font-size: 0.9em; color: var(--secondary-text-color); margin-bottom: 6px; }
.pl { border-top: 1px solid var(--divider-color); padding: 10px 0; }
.pl-head, .pl-zone { display: flex; justify-content: space-between; align-items: center; gap: 8px; }
.pl-head b { font-size: 1.05em; }
.pl-col { margin: 10px 0 2px; font-size: 0.85em; font-weight: 600; }
.pl-col span, .pl-zone i { color: var(--secondary-text-color); font-weight: 400; font-style: normal; }
.pl-zone { padding: 3px 0 3px 10px; font-size: 0.95em; }
.pl-acts { display: flex; gap: 6px; flex: none; }
.pl button, .pform button { font: inherit; font-size: 0.85em; padding: 5px 10px; border-radius: 8px; border: 1px solid var(--divider-color);
  background: var(--secondary-background-color, #f5f5f5); color: var(--primary-text-color); cursor: pointer; }
.pl button:disabled, .pform button:disabled { opacity: 0.45; cursor: default; }
.pform button.primary { background: var(--primary-color); color: var(--text-primary-color, #fff); border-color: var(--primary-color); }
.pform button.danger { background: var(--error-color, #db4437); color: #fff; border-color: var(--error-color, #db4437); }
.pl-add { margin: 4px 0 0 10px; }
.pl-tpl { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 8px; }
.pform { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; margin: 6px 0 6px 10px; }
.pform span { flex: 1 1 100%; font-size: 0.9em; }
.pform input { flex: 1 1 140px; min-width: 0; font: inherit; padding: 7px 9px; border-radius: 8px; border: 1px solid var(--divider-color);
  background: var(--secondary-background-color, #f5f5f5); color: var(--primary-text-color); color-scheme: light dark; }
.sheet .msg { padding: 16px 0; color: var(--secondary-text-color); }
.edit input { font: inherit; width: 100%; box-sizing: border-box; padding: 10px; border-radius: 10px; border: 1px solid var(--divider-color);
  background: var(--secondary-background-color, #f5f5f5); color: var(--primary-text-color); color-scheme: light dark; }
`;

class FoodArchiverCard extends HTMLElement {
  static getStubConfig() {
    return {};
  }

  constructor() {
    super();
    this.attachShadow({ mode: 'open' });
    this._board = null;
    this._error = null;
    this._override = new Map(); // 품목 id → 서비스 응답 전에 먼저 옮겨 둔 칸
    this._thumbs = new Map(); // 상품 id → { v: 보드의 image_v, url: object URL(없으면 null) }
    this._press = null;
    this._view = saved('view') === 'list' ? 'list' : 'map';
    this._list = { q: '', status: new Set(), sort: saved('sort') in SORT_LABEL ? saved('sort') : 'expiry' }; // 찾기·거르기는 화면을 다시 열면 풀린다
    this.shadowRoot.addEventListener('pointerdown', (e) => this._onDown(e));
    this.shadowRoot.addEventListener('click', (e) => this._onClick(e));
    // 찾는 말을 칠 때는 목록만 다시 그린다(입력 칸을 다시 그리면 한글 조합이 끊김)
    this.shadowRoot.addEventListener('input', (e) => {
      if (e.target.id !== 'fa-q') return;
      this._list.q = e.target.value;
      const list = this.shadowRoot.querySelector('.list');
      if (list && this._board) list.innerHTML = this._listHtml(this._board, this._items());
    });
    this.shadowRoot.addEventListener('change', (e) => {
      if (e.target.id !== 'fa-sort') return;
      this._list.sort = e.target.value;
      save('sort', e.target.value);
      this._render();
    });
    this.shadowRoot.addEventListener('contextmenu', (e) => e.target.closest?.('.chip') && e.preventDefault());
    // 길게 눌러 끌기 시작한 뒤에는 화면이 스크롤되지 않게. 카드가 아니라 window에, 터치가 시작되기 전부터 붙여 둔다
    // (iOS WebKit은 그래야 passive: false touchmove의 preventDefault를 받아 줌. dnd-kit TouchSensor와 같은 우회).
    this._blockScroll = (e) => this._press?.dragging && e.cancelable && e.preventDefault();
    this._move = (e) => this._onMove(e);
    this._up = (e) => this._onUp(e);
    this._cancel = () => this._endPress(false);
  }

  setConfig(config) {
    this._config = config || {};
  }

  getCardSize() {
    return 10;
  }

  getGridOptions() {
    return { columns: 'full', min_columns: 6 };
  }

  set hass(hass) {
    this._hass = hass;
    if (this._setLang() && this.isConnected) this._render();
    if (!this._sub && this.isConnected) this._subscribe();
  }

  // 사용자가 HA 언어를 바꾸면 hass가 새로 와서 다시 그린다
  _setLang() {
    const lang = langOf(this._hass, this._board);
    if (lang === this._lang) return false;
    this._lang = LANG = lang;
    return true;
  }

  connectedCallback() {
    if (this._hass && !this._sub) this._subscribe();
    window.addEventListener('touchmove', this._blockScroll, { passive: false });
    if (!this._layer) {
      this._layer = document.createElement('div');
      this._layer.attachShadow({ mode: 'open' }).innerHTML = `<style>${LAYER_CSS}</style>`;
      document.body.appendChild(this._layer);
    }
    this._render();
  }

  disconnectedCallback() {
    this._endPress(false);
    window.removeEventListener('touchmove', this._blockScroll);
    this._sub?.then((unsub) => unsub()).catch(() => {});
    this._sub = null;
    this._layer?.remove();
    this._layer = null;
  }

  _subscribe() {
    this._sub = this._hass.connection.subscribeMessage((board) => this._onBoard(board), { type: 'food_archiver/subscribe' });
    this._sub.catch((err) => {
      this._error =
        err?.code === 'not_loaded' || err?.code === 'unknown_command'
          ? tr('Food Archiver 통합이 아직 준비되지 않았어요.', "The Food Archiver integration isn't ready yet.")
          : tr(`보드를 받지 못했어요: ${err?.message ?? err}`, `Couldn't load your fridge: ${err?.message ?? err}`);
      this._sub = null;
      this._render();
    });
  }

  _onBoard(board) {
    this._board = board;
    this._error = null;
    this._setLang(); // HA 언어가 한국어도 영어도 아니면 가구 언어
    if (this._picking && !board.items.some((i) => i.id === this._picking)) this._endPick();
    if (this._press) this._dirty = true; // 끄는 중에는 다시 그리지 않음(놓은 뒤에)
    else this._render();
    if (this._sheetItem) this._renderSheet();
  }

  // 서비스 응답 전 먼저 옮긴 것까지 반영한 품목
  _items() {
    return (this._board?.items ?? []).map((i) => (this._override.has(i.id) ? { ...i, zone_id: this._override.get(i.id) } : i));
  }

  // 다른 기기에서 같은 상품 사진을 바꾸면 보드의 image_v가 달라진다 → 다시 받고, 받는 동안은 전 사진
  _thumb(item) {
    const id = item.product_id;
    const v = item.image_v ?? '';
    const cur = this._thumbs.get(id);
    if (cur?.v === v) return cur.url;
    this._thumbs.set(id, { v, url: cur?.url ?? null });
    this._hass
      .fetchWithAuth(`/api/food_archiver/product_image/${id}`)
      .then((r) => (r.ok ? r.blob() : null))
      .then((blob) => {
        const now = this._thumbs.get(id);
        if (!blob || now?.v !== v) return;
        if (now.url) URL.revokeObjectURL(now.url);
        this._thumbs.set(id, { v, url: URL.createObjectURL(blob) });
        this._render();
        if (this._sheetItem) this._renderSheet();
      })
      .catch(() => {});
    return cur?.url ?? null;
  }

  _chip(item, today, withThumb) {
    const c = chipOf(item, today);
    const img = withThumb && item.has_image ? this._thumb(item) : null;
    const cls = ['chip', c.urgent && 'urgent', c.low && 'low', this._override.has(item.id) && 'pending'].filter(Boolean).join(' ');
    return `<button class="${cls}" data-item="${esc(item.id)}" title="${esc(item.name)}">${img ? `<img src="${img}" alt="">` : ''}<span>${esc(c.label)}</span></button>`;
  }

  // 목록 한 줄: 이름, 칸·산 곳·수량, 오른쪽에 유통기한(지도 칩과 같은 표시: 급하면 검은 바탕, 조금 남음은 점선, *는 추정)
  _listHtml(b, items) {
    const zones = zonesOf(b);
    const zoneName = new Map(zones.map((z) => [z.id, z.name]));
    const rows = listItems(items, this._list, b.today, new Map(zones.map((z, i) => [z.id, i])));
    if (!rows.length) return `<div class="msg">${items.length ? tr('맞는 재고가 없어요.', 'No matching items.') : tr('재고가 비어 있어요.', 'Your inventory is empty.')}</div>`;
    return rows
      .map((i) => {
        const left = i.expires_at ? daysLeft(i.expires_at, b.today) : null;
        const star = i.expiry_source === 'estimated' ? '*' : '';
        const when = left === null ? '' : `${left < 0 ? tr('지남', 'Expired') : left === 0 ? tr('오늘', 'Today') : left <= BADGE_DAYS ? tr(`D-${left}`, `${left}d`) : md(i.expires_at)}${star}`;
        const qty = i.quantity > 1 ? tr(`${i.quantity}${i.unit ?? '개'}`, i.unit ? `${i.quantity} ${i.unit}` : `×${i.quantity}`) : '';
        const sub = [i.zone_id ? (zoneName.get(i.zone_id) ?? tr('다른 곳', 'Elsewhere')) : INBOX(), i.store, qty, i.level === 'low' ? tr('조금 남음', 'Running low') : ''].filter(Boolean).join(' · ');
        return `<button class="li${i.level === 'low' ? ' low' : ''}" data-item="${esc(i.id)}" title="${esc(i.name)}"><span class="main"><span class="name">${esc(shortName(i.name))}</span><span class="sub">${esc(sub)}</span></span>${
          when || i.level === 'low' ? `<span class="when${left !== null && left <= URGENT_DAYS ? ' urgent' : ''}">${esc(when || tr('조금', 'Low'))}</span>` : ''
        }</button>`;
      })
      .join('');
  }

  _render() {
    if (!this.shadowRoot) return;
    const lefts = [...this.shadowRoot.querySelectorAll('.scroller')].map((el) => el.scrollLeft);
    const q = this.shadowRoot.getElementById('fa-q'); // 찾는 중에 보드가 바뀌어 다시 그려도 커서가 그대로
    const caret = q && this.shadowRoot.activeElement === q ? [q.selectionStart, q.selectionEnd] : null;
    let body;
    if (this._error) body = `<div class="msg">${esc(this._error)}</div>`;
    else if (!this._board) body = `<div class="msg">${tr('불러오는 중…', 'Loading…')}</div>`;
    else {
      const b = this._board;
      const items = this._items();
      const inbox = items.filter((i) => !i.zone_id).sort(byExpiry);
      const wd = new Date(`${b.today}T00:00:00Z`).getUTCDay();
      const weekday = tr('일월화수목금토'[wd], WEEK_EN[wd]);
      const places = placesOf(b);
      const sections = places
        .map((place) => {
          const cols = place.columns
            .map(
              (col) => `<div class="col"><div class="col-title">${esc(col.title)}</div><div class="box">${col.zones
                .map((z) => {
                  const zi = items.filter((i) => i.zone_id === z.id).sort(byExpiry);
                  const label = zoneLabel(place, col, z);
                  return `<div class="zone" data-zone="${esc(z.id)}">${label || zi.length ? `<div class="label">${esc(label)}${zi.length ? `${label ? ' · ' : ''}${nItems(zi.length)}` : ''}</div>` : ''}<div class="chips">${zi
                    .map((i) => this._chip(i, b.today, false))
                    .join('')}</div></div>`;
                })
                .join('')}</div></div>`,
            )
            .join('');
          // 장소가 하나뿐이면 이름 줄을 빼 전과 같은 모양
          return `${places.length > 1 ? `<div class="place-title">${esc(place.name)}</div>` : ''}<div class="scroller"><div class="cols" style="grid-template-columns: ${place.columns
            .map(trackOf)
            .join(' ')}">${cols}</div></div>`;
        })
        .join('');
      const toBuy = b.shopping.filter((s) => s.status === 'planned' || s.status === 'in_cart').length;
      const lowCount = items.filter((i) => i.level === 'low').length;
      // 오늘 뭐 해 먹지(앱 홈과 같은 고르기): 통합 0.4가 보드에 얹은 레시피 요약
      const picks = (b.recipes?.picks ?? []).map(
        (r) =>
          `${esc(r.title ?? tr('이름 없는 레시피', 'Untitled recipe'))} <span>${
            r.missing.length ? esc(tr(`${r.missing.join('·')} 없음`, `missing ${r.missing.join(', ')}`)) : tr('바로 가능', 'ready to cook')
          }</span>`,
      );
      const list = this._view === 'list';
      const canPlaces = 'add_place' in (this._hass?.services?.food_archiver ?? {}); // 통합 0.5부터
      const canEdit = !!this._hass?.services?.food_archiver?.edit;
      const view = (v, label) => `<button data-view="${v}"${this._view === v ? ' class="on" aria-pressed="true"' : ' aria-pressed="false"'}>${label}</button>`;
      const pickName = esc(shortName(items.find((i) => i.id === this._picking)?.name ?? ''));
      const main = list
        ? `<div class="filters"><input id="fa-q" type="search" placeholder="${tr('이름·브랜드·산 곳 찾기', 'Search name, brand, store')}" aria-label="${tr('재고 찾기', 'Search items')}" value="${esc(this._list.q)}">${Object.entries(STATUS_LABEL)
            .map(([k, label]) => `<button class="fchip${this._list.status.has(k) ? ' on' : ''}" data-status="${k}" aria-pressed="${this._list.status.has(k)}">${tr(...label)}</button>`)
            .join('')}<select id="fa-sort" aria-label="${tr('정렬', 'Sort')}">${Object.entries(SORT_LABEL)
            .map(([k, label]) => `<option value="${k}"${this._list.sort === k ? ' selected' : ''}>${tr(...label)}</option>`)
            .join('')}</select></div><div class="list">${this._listHtml(b, items)}</div>`
        : `${
            inbox.length
              ? `<div class="inbox${this._picking ? ' picking-inbox' : ''}" data-zone=""><div class="label">${INBOX()} · ${nItems(inbox.length)} — ${tr('칸으로 끌어 옮기세요', 'drag them onto a shelf')}</div><div class="chips">${inbox.map((i) => this._chip(i, b.today, true)).join('')}</div></div>`
              : `<div class="inbox empty${this._picking ? ' picking-inbox' : ''}" data-zone="">${tr(`${INBOX()} 없음 — 잘못 놓은 것은 여기로 끌면 돌아와요`, 'Nothing unsorted — drag an item here to take it off its shelf')}</div>`
          }
        <div class="places${this._picking ? ' picking' : ''}">${sections}</div>`;
      body = `
        <div class="head"><span class="title">${tr('우리집 냉장고', 'Our fridge')}</span><span class="tools"><span class="seg" role="group" aria-label="${tr('보기', 'View')}">${view('map', tr('지도', 'Map'))}${view('list', tr('목록', 'List'))}</span>${
          canPlaces ? `<button class="tool" data-open="places">${tr('보관 장소', 'Storage')}</button>` : ''
        }<span class="date">${md(b.today)} (${weekday})</span></span></div>
        ${
          this._picking
            ? `<div class="pick"><span>${tr(`옮길 칸을 누르세요 · ${pickName}`, `Tap the shelf to move ${pickName} to`)}</span><button class="pick-cancel">${tr('취소', 'Cancel')}</button></div>`
            : ''
        }
        ${main}
        ${picks.length ? `<div class="today"><b>${tr('오늘 뭐 해 먹지', 'What to cook today')}</b>${picks.join(' · ')}</div>` : ''}
        <div class="foot"><span>${tr('장보기', 'Shopping list')} ${toBuy}${lowCount ? ` · ${tr('조금 남음', 'Running low')} ${lowCount}` : ''}${b.waiting_count ? ` · ${tr('확인 대기 영수증', 'Receipts to review')} ${b.waiting_count}` : ''}</span><span>${tr(
          `* 유통기한 추정 · 누르면 다 씀${canEdit ? '·날짜' : ''}·사진`,
          `* Estimated use-by date · Tap for used up${canEdit ? ', date' : ''}, photo`,
        )}</span></div>`;
    }
    this.shadowRoot.innerHTML = `<style>${CARD_CSS}</style><ha-card>${body}${this._toast ? `<div class="toast">${esc(this._toast)}</div>` : ''}</ha-card>`;
    this.shadowRoot.querySelectorAll('.scroller').forEach((el, i) => (el.scrollLeft = lefts[i] ?? 0));
    if (caret) {
      const again = this.shadowRoot.getElementById('fa-q');
      again?.focus({ preventScroll: true });
      again?.setSelectionRange(...caret);
    }
  }

  _showToast(text) {
    this._toast = text;
    this._render();
    clearTimeout(this._toastTimer);
    this._toastTimer = setTimeout(() => {
      this._toast = null;
      this._render();
    }, 5000);
  }

  // ---- 끌기: 마우스는 조금 움직이면 바로, 터치·펜은 300ms 길게 눌러야(스크롤과 안 겹치게) ----
  _onDown(e) {
    const chip = e.target.closest('.chip');
    if (!chip || this._picking || (e.pointerType === 'mouse' && e.button !== 0) || this._press) return;
    this._press = { id: chip.dataset.item, chip, x: e.clientX, y: e.clientY, type: e.pointerType, dragging: false, moved: false };
    if (e.pointerType !== 'mouse') this._press.timer = setTimeout(() => this._startDrag(), LONG_PRESS_MS);
    window.addEventListener('pointermove', this._move);
    window.addEventListener('pointerup', this._up);
    window.addEventListener('pointercancel', this._cancel);
  }

  _onMove(e) {
    const p = this._press;
    if (!p) return;
    const dist = Math.hypot(e.clientX - p.x, e.clientY - p.y);
    if (!p.dragging) {
      if (dist > (p.type === 'mouse' ? 5 : 8)) {
        p.moved = true;
        if (p.type === 'mouse') this._startDrag();
        else return this._endPress(false); // 길게 누르기 전에 움직이면 스크롤
      } else return;
    }
    p.lastX = e.clientX;
    p.lastY = e.clientY;
    p.ghost.style.transform = `translate(${e.clientX + 12}px, ${e.clientY - 18}px)`;
    const zone = this.shadowRoot.elementFromPoint(e.clientX, e.clientY)?.closest('[data-zone]');
    if (zone !== p.over) {
      p.over?.classList.remove('drop');
      zone?.classList.add('drop');
      p.over = zone;
    }
    // 좁은 화면: 기둥 줄 가장자리로 끌면 옆으로 넘김
    p.sc = [...this.shadowRoot.querySelectorAll('.scroller')].find((el) => {
      const r = el.getBoundingClientRect();
      return e.clientY > r.top && e.clientY < r.bottom;
    });
    const r = p.sc?.getBoundingClientRect();
    p.edge = r ? (e.clientX < r.left + 36 ? -1 : e.clientX > r.right - 36 ? 1 : 0) : 0;
    if (p.edge && !p.raf) p.raf = requestAnimationFrame(() => this._autoScroll());
  }

  _autoScroll() {
    const p = this._press;
    if (!p?.dragging || !p.edge || !p.sc) {
      if (p) p.raf = null;
      return;
    }
    p.sc.scrollLeft += p.edge * 10;
    p.raf = requestAnimationFrame(() => this._autoScroll());
  }

  _startDrag() {
    const p = this._press;
    if (!p || p.dragging) return;
    p.dragging = true;
    navigator.vibrate?.(15);
    p.chip.classList.add('lifted');
    p.ghost = document.createElement('div');
    p.ghost.className = `ghost${p.chip.classList.contains('urgent') ? ' urgent' : ''}`;
    p.ghost.textContent = p.chip.textContent;
    p.ghost.style.transform = `translate(${p.x + 12}px, ${p.y - 18}px)`;
    this._layer.shadowRoot.appendChild(p.ghost);
  }

  _onUp(e) {
    const p = this._press;
    if (!p) return;
    if (p.dragging) {
      const zone = this.shadowRoot.elementFromPoint(e.clientX, e.clientY)?.closest('[data-zone]');
      this._endPress(false);
      if (zone) this._drop(p.id, zone.dataset.zone);
    } else {
      this._endPress(false);
      if (!p.moved) this._openSheet(p.id);
    }
  }

  _endPress() {
    const p = this._press;
    if (!p) return;
    clearTimeout(p.timer);
    if (p.raf) cancelAnimationFrame(p.raf);
    p.ghost?.remove();
    p.over?.classList.remove('drop');
    p.chip.classList.remove('lifted');
    this._press = null;
    window.removeEventListener('pointermove', this._move);
    window.removeEventListener('pointerup', this._up);
    window.removeEventListener('pointercancel', this._cancel);
    if (this._dirty) {
      this._dirty = false;
      this._render();
    }
  }

  // 키보드(Enter·Space)로 누른 칩도 시트를 연다. 포인터로 누른 것은 pointerup에서 처리.
  _onClick(e) {
    if (this._picking) {
      // 옮길 칸 고르는 중: 칸(그 안의 칩 포함)을 누르면 그 칸으로, [취소]면 그만
      const zone = e.target.closest('[data-zone]');
      const id = this._picking;
      if (zone || e.target.closest('.pick-cancel')) {
        this._endPick();
        this._render();
        if (zone) this._drop(id, zone.dataset.zone);
      }
      return;
    }
    const chip = e.target.closest('.chip');
    if (chip && e.detail === 0) return this._openSheet(chip.dataset.item);
    const row = e.target.closest('.li');
    if (row) return this._openSheet(row.dataset.item);
    const el = e.target.closest('[data-view], [data-status], [data-open]');
    if (!el) return;
    if (el.dataset.open) return this._openPlaces();
    if (el.dataset.view) {
      this._view = el.dataset.view;
      save('view', this._view);
    } else {
      const st = this._list.status;
      if (!st.delete(el.dataset.status)) st.add(el.dataset.status);
    }
    this._render();
  }

  // 옮길 칸 고르기가 끝남: 목록에서 시작했으면 목록으로 돌아간다
  _endPick() {
    this._picking = null;
    if (this._pickFrom) this._view = this._pickFrom;
    this._pickFrom = null;
  }

  async _drop(itemId, zoneId) {
    const item = this._items().find((i) => i.id === itemId);
    const to = zoneId || null; // '' = 자리 미정
    if (!item || item.zone_id === to) return;
    this._override.set(itemId, to); // 먼저 옮겨 보여 주고 실패하면 되돌림
    this._render();
    try {
      await this._hass.callService('food_archiver', 'move', { item_id: itemId, zone_id: to ?? '' });
    } catch (err) {
      this._showToast(`${tr('옮기지 못했어요', "Couldn't move it")}: ${errText(err)}`);
    } finally {
      this._override.delete(itemId);
      this._render();
    }
  }

  // ---- 품목 시트 ----
  _openSheet(itemId) {
    this._sheetItem = itemId;
    this._sheetError = null;
    this._sheetMode = 'main'; // 'date' = 유통기한 고치기
    this._renderSheet();
  }

  _closeSheet() {
    this._sheetItem = null;
    this._pl = null;
    this._layer?.shadowRoot.querySelector('.backdrop')?.remove();
  }

  _renderSheet() {
    const root = this._layer?.shadowRoot;
    if (!root || !this._board) return;
    const item = this._items().find((i) => i.id === this._sheetItem);
    root.querySelector('.backdrop')?.remove();
    if (!item) return void (this._sheetItem = null); // 다 씀 등으로 보드에서 빠짐
    const b = this._board;
    const zone = zonesOf(b).find((z) => z.id === item.zone_id);
    const left = item.expires_at ? daysLeft(item.expires_at, b.today) : null;
    const img = item.has_image ? this._thumb(item) : null;
    const days = (n) => `${n} ${n === 1 ? 'day' : 'days'}`;
    const when =
      left === null ? '' : left < 0 ? tr(` · ${-left}일 지남`, ` · expired ${days(-left)} ago`) : left === 0 ? tr(' · 오늘까지', ' · use today') : tr(` · ${left}일 남음`, ` · ${days(left)} left`);
    const busy = this._busy ? ' disabled' : '';
    const off = (cond) => (this._busy || cond ? ' disabled' : '');
    // 통합 0.4부터 있는 서비스·필드. 그 전 통합이면 단추를 보이지 않는다.
    const services = this._hass?.services?.food_archiver ?? {};
    const canEdit = 'edit' in services;
    const canShop = !!services.add_shopping?.fields?.product_id;
    const listed = b.shopping.some((s) => s.product_id === item.product_id && s.status !== 'bought');
    const acts =
      this._sheetMode === 'date'
        ? `<div class="edit"><label for="fa-date">${tr('유통기한 고치기 (직접 넣은 날짜로 저장)', 'Edit use-by date (saved as entered)')}</label>
        <input id="fa-date" type="date" value="${esc(this._dateDraft ?? item.expires_at ?? b.today)}"${busy}>
        <div class="acts">
          <button data-act="date_save" class="primary"${busy}>${tr('저장', 'Save')}</button>
          <button data-act="date_clear"${busy}>${tr('모름', 'Unknown')}</button>
          <button data-act="date_cancel" class="wide"${busy}>${tr('취소', 'Cancel')}</button>
        </div></div>`
        : `<div class="acts">
        <button data-act="used_up"${busy}>${tr('다 씀', 'Used up')}</button>
        <button data-act="used_up_shop" class="primary"${busy}>${tr('다 씀하고 장보기', 'Used up, add to shopping list')}</button>
        <button data-act="low"${off(item.level === 'low')}>${tr('조금 남음', 'Running low')}</button>
        <button data-act="discard"${busy}>${tr('버림', 'Throw out')}</button>
        <button data-act="move"${busy}>${tr('옮기기', 'Move')}</button>
        ${canEdit ? `<button data-act="date"${busy}>${tr('날짜', 'Date')}</button>` : ''}
        ${canShop ? `<button data-act="shop"${off(listed)}>${listed ? tr('장보기에 있음', 'On shopping list') : tr('장보기에 추가', 'Add to shopping list')}</button>` : ''}
        <button data-act="photo"${busy}>${item.has_image ? tr('사진 바꾸기', 'Change photo') : tr('사진 넣기', 'Add photo')}</button>
        <button data-act="close" class="wide">${tr('닫기', 'Close')}</button>
      </div>`;
    const qty = tr(`${item.quantity}${item.unit ?? ''}`, item.unit ? `${item.quantity} ${item.unit}` : String(item.quantity));
    const el = document.createElement('div');
    el.className = 'backdrop';
    el.innerHTML = `<div class="sheet" role="dialog" aria-label="${esc(item.name)}">
      ${img ? `<img src="${img}" alt="">` : ''}
      <h2>${esc(item.name)}</h2>
      <div class="row"><b>${tr('칸', 'Shelf')}</b><span>${esc(zone?.name ?? INBOX())}</span></div>
      ${item.purchased_at ? `<div class="row"><b>${tr('산 날', 'Bought')}</b><span>${md(item.purchased_at)}${item.store ? ` · ${esc(item.store)}` : ''}</span></div>` : ''}
      <div class="row"><b>${tr('유통기한', 'Use by')}</b><span>${item.expires_at ? `${md(item.expires_at)}${item.expiry_source === 'estimated' ? tr(' (추정)', ' (estimated)') : ''}${when}` : tr('모름', 'Unknown')}</span></div>
      ${item.quantity ? `<div class="row"><b>${tr('수량', 'Quantity')}</b><span>${esc(qty)}${item.level === 'low' ? tr(' · 조금 남음', ' · running low') : ''}</span></div>` : ''}
      ${acts}
      ${this._sheetError ? `<div class="err">${esc(this._sheetError)}</div>` : ''}
      <input type="file" accept="image/*" capture="environment" hidden>
    </div>`;
    el.addEventListener('click', (e) => {
      if (e.target === el) return this._closeSheet();
      const act = e.target.closest('button')?.dataset.act;
      if (act) this._act(act, item);
    });
    el.addEventListener('keydown', (e) => e.key === 'Escape' && this._closeSheet());
    el.querySelector('input[type=file]').addEventListener('change', (e) => e.target.files[0] && this._upload(item, e.target.files[0]));
    // 고르던 날짜는 보드가 바뀌어 시트를 다시 그려도 남게
    el.querySelector('input[type=date]')?.addEventListener('input', (e) => (this._dateDraft = e.target.value));
    root.appendChild(el);
    el.querySelector(this._sheetMode === 'date' ? 'input[type=date]' : '[data-act=close]').focus({ preventScroll: true });
  }

  async _act(act, item) {
    if (act === 'close') return this._closeSheet();
    if (act === 'photo') return this._layer.shadowRoot.querySelector('.backdrop input[type=file]').click();
    if (act === 'date' || act === 'date_cancel') {
      this._sheetMode = act === 'date' ? 'date' : 'main';
      this._dateDraft = null;
      this._sheetError = null;
      return this._renderSheet();
    }
    if (act === 'move') {
      this._closeSheet();
      if (this._view === 'list') [this._pickFrom, this._view] = ['list', 'map']; // 칸은 지도에서 고른다
      this._picking = item.id;
      this._render();
      return this.shadowRoot.querySelector('.pick')?.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
    }
    const day = act === 'date_save' ? this._layer.shadowRoot.querySelector('input[type=date]').value : null;
    if (act === 'date_save' && !day) {
      this._sheetError = tr('날짜를 골라 주세요. 모르면 [모름].', "Pick a date, or [Unknown] if you don't know it.");
      return this._renderSheet();
    }
    const calls = {
      used_up: ['used_up', { item_id: item.id, shop: false }],
      used_up_shop: ['used_up', { item_id: item.id, shop: true }],
      shop: ['add_shopping', { product_id: item.product_id, channel: channelOf(item, this._board) }],
      date_save: ['edit', { item_id: item.id, expires_at: day }],
      date_clear: ['edit', { item_id: item.id, expires_at: null }],
    };
    const [service, data] = calls[act] ?? [act, { item_id: item.id }];
    const stay = act === 'shop' || act.startsWith('date_'); // 품목이 그대로 남는 동작은 시트를 닫지 않고 바뀐 것을 보여 준다
    this._busy = true;
    this._sheetError = null;
    this._renderSheet();
    try {
      await this._hass.callService('food_archiver', service, data);
      if (stay) this._sheetMode = 'main';
      else this._closeSheet();
    } catch (err) {
      this._sheetError = `${tr('안 됐어요', "That didn't work")}: ${errText(err)}`;
    } finally {
      this._busy = false;
      if (this._sheetItem) this._renderSheet();
    }
  }

  // ---- 보관 장소(통합 0.5부터) ----
  // form: 누른 자리 바로 아래에 나오는 한 줄(이름 넣기, 또는 지우기 확인). key = 그 자리.
  async _openPlaces() {
    this._closeSheet();
    this._pl = { data: null, error: null, form: null, busy: false };
    this._renderPlaces();
    await this._loadPlaces();
  }

  async _loadPlaces() {
    const pl = this._pl;
    try {
      pl.data = await this._hass.callWS({ type: 'food_archiver/places' });
    } catch (err) {
      pl.error = `${tr('보관 장소를 읽지 못했어요', "Couldn't load storage places")}: ${err?.message ?? err}`;
    }
    if (this._pl === pl) this._renderPlaces();
  }

  _renderPlaces() {
    const root = this._layer?.shadowRoot;
    const pl = this._pl;
    if (!root || !pl) return;
    root.querySelector('.backdrop')?.remove();
    const dis = pl.busy ? ' disabled' : '';
    const btn = (act, label, attrs = '', off = false) => `<button data-pact="${act}" ${attrs}${pl.busy || off ? ' disabled' : ''}>${label}</button>`;
    const formRow = (key) => {
      const f = pl.form;
      if (f?.key !== key) return '';
      return f.confirm
        ? `<div class="pform"><span>${esc(f.label)}</span><button data-pact="submit" class="danger"${dis}>${tr('지우기', 'Delete')}</button><button data-pact="cancel"${dis}>${tr('취소', 'Cancel')}</button></div>`
        : `<div class="pform"><input type="text" maxlength="30" value="${esc(f.value)}" placeholder="${esc(f.label)}" aria-label="${esc(f.label)}"${dis}><button data-pact="submit" class="primary"${dis}>${esc(f.submit)}</button><button data-pact="cancel"${dis}>${tr('취소', 'Cancel')}</button></div>`;
    };
    const rename = tr('이름', 'Rename');
    const remove = tr('지우기', 'Delete');
    const places = (pl.data?.places ?? [])
      .map((p, pi) => {
        const id = `data-id="${esc(p.id)}"`;
        // 첫 장소는 패널이 그리므로 지우지 않는다(서버도 막음). id가 없는 옛 배치는 칸만 고친다.
        const acts = p.id ? `<span class="pl-acts">${btn('rename_place', rename, id)}${pi > 0 ? btn('remove_place', remove, id) : ''}</span>` : '';
        const cols = p.columns
          .map(
            (col) => `<div class="pl-col">${esc(col.title)} <span>${KIND_LABEL[col.kind] ? tr(...KIND_LABEL[col.kind]) : ''}</span></div>${col.zones
              .map(
                (z) => `<div class="pl-zone"><span>${esc(z.name)}${z.count ? ` <i>${nItems(z.count)}</i>` : ''}</span><span class="pl-acts">${btn('rename_zone', rename, `data-id="${esc(z.id)}"`)}${btn(
                  'remove_zone',
                  remove,
                  `data-id="${esc(z.id)}"${z.count ? ` title="${tr('재고가 있으면 지울 수 없어요', "Shelves with items can't be deleted")}"` : ''}`,
                  z.count > 0,
                )}</span></div>${formRow(`zone:${z.id}`)}`,
              )
              .join('')}${p.id ? `${btn('add_zone', tr(`+ ${esc(col.title)}에 칸 더하기`, `+ Add a shelf to ${esc(col.title)}`), `class="pl-add" ${id} data-col="${esc(col.title)}"`)}${formRow(`col:${p.id}:${col.title}`)}` : ''}`,
          )
          .join('');
        return `<div class="pl"><div class="pl-head"><b>${esc(p.name)}</b>${acts}</div>${formRow(`place:${p.id}`)}${cols}</div>`;
      })
      .join('');
    const adder = pl.data
      ? `<div class="pl"><div class="pl-head"><b>${tr('보관 장소 더하기', 'Add storage place')}</b></div><div class="pl-tpl">${pl.data.templates.map((t) => btn('add_place', esc(t.label), `data-id="${esc(t.key)}"`)).join('')}</div>${formRow('new')}</div>`
      : '';
    const title = tr('보관 장소', 'Storage places');
    const el = document.createElement('div');
    el.className = 'backdrop';
    el.innerHTML = `<div class="sheet" role="dialog" aria-label="${title}">
      <h2>${title}</h2>
      ${pl.data ? places + adder : pl.error ? '' : `<div class="msg">${tr('불러오는 중…', 'Loading…')}</div>`}
      ${pl.error ? `<div class="err">${esc(pl.error)}</div>` : ''}
      <div class="acts"><button data-pact="close" class="wide">${tr('닫기', 'Close')}</button></div>
    </div>`;
    el.addEventListener('click', (e) => {
      if (e.target === el) return this._closeSheet();
      const b = e.target.closest('button[data-pact]');
      if (b) this._placeAct(b.dataset.pact, b.dataset.id, b.dataset.col);
    });
    el.addEventListener('input', (e) => pl.form && (pl.form.value = e.target.value));
    el.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' && e.target.matches('.pform input') && !e.isComposing) this._placeAct('submit');
      if (e.key === 'Escape') pl.form ? this._placeAct('cancel') : this._closeSheet();
    });
    root.appendChild(el);
    el.querySelector('.pform input, .pform [data-pact=cancel], [data-pact=close]').focus({ preventScroll: true }); // 지우기 확인은 [취소]에 초점
    el.querySelector('.pform')?.scrollIntoView({ block: 'nearest' });
  }

  async _placeAct(act, id, col) {
    const pl = this._pl;
    if (!pl || pl.busy) return;
    if (act === 'close') return this._closeSheet();
    const place = pl.data?.places.find((p) => p.id === id);
    const zone = pl.data?.places.flatMap((p) => p.columns.flatMap((c) => c.zones)).find((z) => z.id === id);
    const name = { field: 'name' };
    const placeName = tr('장소 이름', 'Place name');
    const [add, change] = [tr('더하기', 'Add'), tr('바꾸기', 'Rename')];
    const forms = {
      add_place: () => ({ key: 'new', ...name, service: 'add_place', data: { template: id }, value: pl.data.templates.find((t) => t.key === id)?.name ?? '', label: placeName, submit: add }),
      rename_place: () => ({ key: `place:${id}`, ...name, service: 'rename_place', data: { place_id: id }, value: place?.name ?? '', label: placeName, submit: change }),
      remove_place: () => ({
        key: `place:${id}`,
        confirm: true,
        service: 'remove_place',
        data: { place_id: id },
        label: tr(`"${place?.name}" 장소를 지울까요? 칸이 모두 비어 있어야 지워져요.`, `Delete "${place?.name}"? All its shelves must be empty.`),
      }),
      add_zone: () => ({ key: `col:${id}:${col}`, ...name, service: 'add_zone', data: { place_id: id, column: col }, value: '', label: tr('칸 이름 (다른 칸과 달라야 해요)', 'Shelf name (must differ from other shelves)'), submit: add }),
      rename_zone: () => ({ key: `zone:${id}`, ...name, service: 'rename_zone', data: { zone_id: id }, value: zone?.name ?? '', label: tr('칸 이름', 'Shelf name'), submit: change }),
      remove_zone: () => ({ key: `zone:${id}`, confirm: true, service: 'remove_zone', data: { zone_id: id }, label: tr(`"${zone?.name}" 칸을 지울까요?`, `Delete the shelf "${zone?.name}"?`) }),
    };
    pl.error = null;
    if (forms[act]) pl.form = forms[act]();
    else if (act === 'cancel') pl.form = null;
    else if (act === 'submit' && pl.form) {
      const f = pl.form;
      const data = f.confirm ? f.data : { ...f.data, [f.field]: f.value.trim() };
      if (!f.confirm && !data[f.field]) pl.error = tr('이름을 넣어 주세요.', 'Enter a name.');
      else {
        pl.busy = true;
        this._renderPlaces();
        try {
          await this._hass.callService('food_archiver', f.service, data);
          pl.form = null;
          await this._loadPlaces(); // 지도는 보드 구독으로 따라 바뀐다
        } catch (err) {
          pl.error = `${tr('안 됐어요', "That didn't work")}: ${errText(err)}`;
        }
        pl.busy = false;
      }
    }
    if (this._pl === pl) this._renderPlaces();
  }

  async _upload(item, file) {
    this._busy = true;
    this._sheetError = null;
    this._renderSheet();
    try {
      const blob = await toJpeg(file);
      const r = await this._hass.fetchWithAuth(`/api/food_archiver/product_image/${item.product_id}`, {
        method: 'POST',
        headers: { 'Content-Type': 'image/jpeg' },
        body: blob,
      });
      if (!r.ok) throw new Error((await r.json().catch(() => null))?.message ?? `HTTP ${r.status}`);
      const old = this._thumbs.get(item.product_id)?.url;
      if (old) URL.revokeObjectURL(old);
      this._thumbs.set(item.product_id, { v: item.image_v ?? '', url: URL.createObjectURL(blob) }); // 올린 사진을 바로 보여 줌
    } catch (err) {
      this._sheetError = `${tr('사진을 올리지 못했어요', "Couldn't upload the photo")}: ${err?.message ?? err}`;
    } finally {
      this._busy = false;
      this._render();
      if (this._sheetItem) this._renderSheet();
    }
  }
}

// HA 프런트엔드는 뜨면서 window.customElements를 scoped registry polyfill 것으로 바꾼다. 통합이 이 파일을 extra module로 실으면
// 그보다 먼저 돌아서, 여기서 바로 정의하면 바뀐 레지스트리에는 없는 이름이 돼 대시보드가 "Configuration error"를 낸다.
// → home-assistant가 정의된 뒤(레지스트리가 자리 잡은 뒤)에 정의한다. 대시보드 리소스로 실으면 이미 정의돼 있어 바로 된다.
customElements.whenDefined('home-assistant').then(() => {
  if (customElements.get('food-archiver-card')) return;
  customElements.define('food-archiver-card', FoodArchiverCard);
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: 'food-archiver-card',
    name: tr('Food Archiver 냉장고 지도', 'Food Archiver fridge map'),
    description: tr(
      '보관 장소마다 칸과 품목(지도·목록). 끌어 옮기고, 누르면 다 씀·조금 남음·버림·날짜·장보기·사진. 보관 장소 더하기·고치기.',
      'Each storage place with its shelves and items (map or list). Drag to move; tap for used up, running low, throw out, date, shopping list and photo. Add and edit storage places.',
    ),
  });
});
