/* 今日插件前端：九个板块各自加载、各自失败、各自重试。
   不引入框架，也不做全局状态——每块只认自己那份数据。 */
(() => {
  'use strict';

  // ════════════════════════════════════════════
  // 一、主题与小工具
  // ════════════════════════════════════════════
  const theme = window.__PLUGIN_THEME__ || {};
  const prefersDark = window.matchMedia('(prefers-color-scheme: dark)').matches;
  if (theme.theme === 'dark' || (theme.theme === 'system' && prefersDark) || (!theme.theme && prefersDark)) {
    document.documentElement.dataset.theme = 'dark';
  }
  const ACCENTS = {
    blue: '#2f6fed', teal: '#1f9d8f', purple: '#7a5af8',
    coral: '#e4685a', pink: '#d6568c', green: '#3f9b52', amber: '#c98a19',
  };
  const accent = ACCENTS[theme.accent || 'blue'];
  if (accent) {
    document.documentElement.style.setProperty('--accent', accent);
    const n = parseInt(accent.slice(1), 16);
    document.documentElement.style.setProperty(
      '--accent-soft',
      `rgba(${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255}, 0.12)`
    );
  }

  const $ = sel => document.querySelector(sel);
  const cardOf = name => document.querySelector(`[data-card="${name}"]`);
  const bodyOf = name => cardOf(name).querySelector('[data-body]');
  const metaOf = name => cardOf(name).querySelector('[data-meta]');

  const esc = text => String(text == null ? '' : text).replace(/[&<>"']/g,
    c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

  const fmt = (value, digits = 2) => Number(value).toLocaleString('zh-CN', {
    minimumFractionDigits: digits, maximumFractionDigits: digits,
  });

  const heatText = value => {
    const n = Number(value) || 0;
    if (n >= 100000000) return (n / 1e8).toFixed(1) + '亿';
    if (n >= 10000) return (n / 1e4).toFixed(1) + '万';
    return String(n);
  };

  const trim = (text, len) => (String(text).length > len ? String(text).slice(0, len) + '…' : String(text));

  let toastTimer = 0;
  function toast(text) {
    const node = $('#toast');
    node.textContent = text;
    node.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { node.hidden = true; }, 1800);
  }

  async function copyLink(link) {
    if (!link) return;
    try {
      await navigator.clipboard.writeText(link);
      toast('链接已复制');
    } catch (err) {
      toast('复制失败：' + err.message);
    }
  }

  // 交给插件进程用 ShellExecute 打开系统默认浏览器；打不开才退回复制
  async function openLink(link) {
    if (!link) return;
    try {
      await invoke('today.open', { url: link });
    } catch (err) {
      console.warn('[today] 打开链接失败，改为复制', err);
      await copyLink(link);
    }
  }

  // ════════════════════════════════════════════
  // 二、与插件后端通信
  // ════════════════════════════════════════════
  let seq = 0;
  async function invoke(method, params) {
    const res = await fetch('http://127.0.0.1:' + window.__PLUGIN_PORT__ + '/invoke', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-Plugin-Token': window.__PLUGIN_TOKEN__ },
      body: JSON.stringify({ id: ++seq, method, params: params || {} }),
    });
    const payload = await res.json();
    if (!payload.ok) throw new Error(payload.error || '调用失败');
    return payload.data;
  }

  // ════════════════════════════════════════════
  // 三、卡片状态
  // ════════════════════════════════════════════
  const SKELETON_LINES = { weather: 3, almanac: 4, metals: 5, oil: 3, history: 5 };
  const DEFAULT_LINES = 7;

  function showSkeleton(name) {
    const lines = SKELETON_LINES[name] || DEFAULT_LINES;
    bodyOf(name).innerHTML = '<div class="skeleton">' +
      Array.from({ length: lines }, () => '<i></i>').join('') + '</div>';
    metaOf(name).textContent = '';
  }

  function showError(name, err) {
    const message = trim(String(err && err.message ? err.message : err), 70);
    bodyOf(name).innerHTML =
      '<div class="card-error"><p>' + esc(message) + '</p>' +
      '<button type="button" data-retry="' + name + '">重试</button></div>';
    metaOf(name).textContent = '加载失败';
  }

  function setMeta(name, text) {
    metaOf(name).textContent = text || '';
  }

  // ════════════════════════════════════════════
  // 四、各板块渲染
  // ════════════════════════════════════════════
  function renderWeather(data) {
    const hours = (data.hours || []).map(h => `
      <div class="wx-hour" title="${esc(h.text)}${h.precip ? ' · 降水 ' + h.precip + '%' : ''}">
        <span class="t">${esc(h.time)}</span>
        <span class="ico">${lucideIcon(h.icon || 'Cloud', 16)}</span>
        <span class="deg">${h.temp}°</span>
        <span class="rain">${h.precip ? h.precip + '%' : ''}</span>
      </div>`).join('');

    const note = data.note ? ' · ' + esc(data.note) : '';
    const every = data.granularity === 'hour' ? '逐小时' : '每 3 小时';

    bodyOf('weather').innerHTML = `
      <div class="wx-top">
        <div class="wx-temp">${data.now.temp}<span>°</span></div>
        <div class="wx-now">
          <div class="wx-desc">${esc(data.now.text)}
            <span class="wx-range">${data.low}° / ${data.high}°</span>
          </div>
          <div class="wx-meta">湿度 ${data.now.humidity}% · ${esc(data.now.wind)} · ${data.now.pressure} hPa</div>
          <div class="wx-place">${lucideIcon('MapPin', 11)}
            ${esc(data.city)}${data.region ? ' · ' + esc(data.region) : ''} · ${esc(data.source)}${note}
          </div>
        </div>
      </div>
      <div class="wx-hours">${hours}</div>
      <div class="card-foot"><span>${every}</span><span>${esc(data.provider)}</span>
        ${data.warning ? '<span>' + esc(trim(data.warning, 40)) + '</span>' : ''}</div>`;

    setMeta('weather', data.city);
    $('#date-main').textContent = dateTitle();
    if (!state.lunarReady) {
      $('#date-sub').textContent = data.city + ' · ' + data.source;
    }
  }

  function renderAlmanac(data) {
    const chips = list => (list || []).length
      ? list.map(w => '<span class="chip">' + esc(w) + '</span>').join('')
      : '<span class="al-empty">暂无</span>';

    const term = data.next_term
      ? `<div class="al-term">下个节气 <em>${esc(data.next_term.name)}</em> · ${esc(data.next_term.date.slice(5).replace('-', '月'))}日 · ${data.next_term.days} 天后</div>`
      : '';
    const festival = data.festival ? `<div class="al-term">今日 <em>${esc(data.festival)}</em></div>` : '';

    bodyOf('almanac').innerHTML = `
      <div class="al-date"><b>${esc(data.lunar_text)}</b><span>${esc(data.year_gz)}年 · ${esc(data.zodiac)}年</span></div>
      <div class="al-gz">${esc(data.year_gz)}年 ${esc(data.month_gz)}月 ${esc(data.day_gz)}日</div>
      ${festival}${term}
      <div class="al-sec yi"><span class="k">宜</span><div class="al-chips">${chips(data.yi)}</div></div>
      <div class="al-sec ji"><span class="k">忌</span><div class="al-chips">${chips(data.ji)}</div></div>
      <div class="card-foot"><span>${esc(data.weekday)}</span>${data.source ? '<span>' + esc(data.source) + '</span>' : ''}</div>`;

    setMeta('almanac', data.term || '');
    $('#date-sub').textContent = `${data.lunar_text} · ${data.year_gz}年 · ${data.weekday}` +
      (data.next_term ? ` · 距${data.next_term.name} ${data.next_term.days} 天` : '');
    state.lunarReady = true;
  }

  function renderMetals(data) {
    const rows = (data.items || []).map(item => {
      const cls = item.pct > 0 ? 'up' : item.pct < 0 ? 'down' : 'flat';
      const sign = item.pct > 0 ? '+' : '';
      return `<li class="row">
        <span class="name">${esc(item.label)}<span class="unit">${esc(item.unit)}</span></span>
        <span class="val">${fmt(item.price)}</span>
        <span class="pct ${cls}">${sign}${fmt(item.pct)}%</span>
      </li>`;
    }).join('');
    bodyOf('metals').innerHTML = `<ul class="rows">${rows}</ul>
      <div class="card-foot"><span>${esc(data.source)}</span><span>${esc((data.items[0] || {}).time || '')}</span></div>`;
    setMeta('metals', '');
  }

  function renderOil(data) {
    const items = (data.items || []).map(item => `
      <div class="oil-item"><div class="k">${esc(item.label)}</div>
        <div class="v">${fmt(item.price)}<span class="unit" style="font-size:10.5px"> 元/升</span></div></div>`).join('');
    bodyOf('oil').innerHTML = `<div class="oil-grid">${items}</div>
      ${data.note ? '<p class="oil-note">' + esc(data.note) + '</p>' : ''}
      <div class="card-foot"><span>${esc(data.source)}</span></div>`;
    setMeta('oil', data.province);
  }

  function renderNews(name, data) {
    const rows = (data.items || []).map((item, idx) => {
      const sub = [item.time, item.tag].filter(Boolean).join(' · ');
      return `<li class="${idx < 3 ? 'hot3' : ''}" data-link="${esc(item.link || '')}" title="点击用默认浏览器打开 · 右键复制链接">
        <span class="no">${item.rank || idx + 1}</span>
        <span class="txt"><p class="ttl">${esc(item.title)}</p>${sub ? '<p class="sub">' + esc(sub) + '</p>' : ''}</span>
        ${item.heat ? '<span class="heat">' + heatText(item.heat) + '</span>' : ''}
      </li>`;
    }).join('');
    bodyOf(name).innerHTML = `<ul class="news">${rows}</ul>
      <div class="card-foot"><span>${esc(data.source)}</span><span>点击打开 · 右键复制链接</span></div>`;
    setMeta(name, (data.items || []).length + ' 条');
  }

  function renderHistory(data) {
    const rows = (data.items || []).map(item => `
      <li><span class="year">${esc(item.year)}</span>
        <p>${esc(item.title)}${item.kind && item.kind !== '事件' ? '<span class="kind">' + esc(item.kind) + '</span>' : ''}</p></li>`).join('');
    bodyOf('history').innerHTML = `<ul class="hist">${rows}</ul>
      <div class="card-foot"><span>${esc(data.source)}</span><span>${esc(data.date)}</span></div>`;
    setMeta('history', '');
  }

  // ════════════════════════════════════════════
  // 五、加载调度
  // ════════════════════════════════════════════
  const state = { city: '', province: '', lunarReady: false, loading: false };

  function dateTitle() {
    const now = new Date();
    const week = ['星期日', '星期一', '星期二', '星期三', '星期四', '星期五', '星期六'][now.getDay()];
    return `${now.getMonth() + 1}月${now.getDate()}日 · ${week}`;
  }

  const SECTIONS = {
    weather: () => invoke('today.weather', { city: state.city }),
    almanac: () => invoke('today.almanac'),
    metals: () => invoke('today.markets'),
    oil: () => invoke('today.oil', { province: state.province }),
    domestic: () => invoke('today.news', { kind: 'domestic' }),
    world: () => invoke('today.news', { kind: 'world' }),
    weibo: () => invoke('today.news', { kind: 'weibo' }),
    douyin: () => invoke('today.news', { kind: 'douyin' }),
    history: () => invoke('today.history'),
  };

  const RENDERERS = {
    weather: renderWeather, almanac: renderAlmanac, metals: renderMetals,
    oil: renderOil, history: renderHistory,
  };

  async function loadOne(name) {
    showSkeleton(name);
    try {
      const data = await SECTIONS[name]();
      const render = RENDERERS[name];
      if (render) render(data);
      else renderNews(name, data);
    } catch (err) {
      console.error('[today]', name, err);
      showError(name, err);
    }
  }

  async function refreshAll() {
    if (state.loading) return;
    state.loading = true;
    $('#refresh').classList.add('spin');
    const weatherTask = loadOne('weather');
    await Promise.allSettled([weatherTask, ...Object.keys(SECTIONS).filter(k => k !== 'weather').map(loadOne)]);
    const now = new Date();
    $('#updated').textContent = '更新于 ' + String(now.getHours()).padStart(2, '0') + ':' +
      String(now.getMinutes()).padStart(2, '0');
    $('#refresh').classList.remove('spin');
    state.loading = false;
  }

  // ════════════════════════════════════════════
  // 六、事件绑定
  // ════════════════════════════════════════════
  function paintStaticIcons() {
    document.querySelectorAll('[data-icon]').forEach(node => {
      node.innerHTML = lucideIcon(node.dataset.icon, node.closest('.btn') ? 13 : 15);
    });
  }

  document.addEventListener('click', event => {
    const retry = event.target.closest('[data-retry]');
    if (retry) { loadOne(retry.dataset.retry); return; }
    const item = event.target.closest('.news li[data-link]');
    if (item) openLink(item.dataset.link);
  });

  document.addEventListener('contextmenu', event => {
    const item = event.target.closest('.news li[data-link]');
    if (!item) return;
    event.preventDefault();
    copyLink(item.dataset.link);
  });

  $('#refresh').addEventListener('click', refreshAll);
  window.addEventListener('keydown', event => {
    const mod = event.ctrlKey || event.metaKey;
    if (event.key === 'F5' || (mod && event.key.toLowerCase() === 'r')) {
      event.preventDefault();
      refreshAll();
    }
  });

  // ════════════════════════════════════════════
  // 七、启动
  // ════════════════════════════════════════════
  async function bootstrap() {
    paintStaticIcons();
    $('#date-main').textContent = dateTitle();
    $('#date-sub').textContent = '正在读取今天…';
    try {
      const config = await invoke('today.config');
      state.city = (config.city || '').trim();
      state.province = (config.province || '').trim();
    } catch (err) {
      console.warn('[today] 读取插件设置失败', err);
    }
    refreshAll();
  }

  bootstrap();
})();
