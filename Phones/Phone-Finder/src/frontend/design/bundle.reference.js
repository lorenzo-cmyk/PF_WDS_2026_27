/* @ds-bundle: {"format":4,"namespace":"PhoneFinder","components":[{"name":"Button"},{"name":"Badge"},{"name":"SearchField"},{"name":"Select"},{"name":"Chip"},{"name":"RangeSlider"},{"name":"CheckboxList"},{"name":"Switch"},{"name":"SegmentedControl"},{"name":"FilterSection"},{"name":"FilterPanel"},{"name":"ActiveFilters"},{"name":"FilterSheet"},{"name":"PhoneCard"},{"name":"PhoneTable"},{"name":"Pagination"},{"name":"EmptyState"},{"name":"Datasheet"},{"name":"SpecMeter"},{"name":"NetworkCombos"},{"name":"ChatLauncher"},{"name":"ChatPanel"},{"name":"ChatWelcome"},{"name":"ChatMessage"},{"name":"ChatQuestion"},{"name":"CompareTable"},{"name":"ChatComposer"}]} */
(function () {
  var React = window.React, h = React.createElement;
  function cx() { return Array.prototype.filter.call(arguments, Boolean).join(' '); }
  function omit(o, keys) { var r = {}; for (var k in o) if (keys.indexOf(k) < 0) r[k] = o[k]; return r; }
  function svg(paths) {
    return h('svg', { viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor', strokeWidth: 1.75, strokeLinecap: 'round', strokeLinejoin: 'round', 'aria-hidden': true },
      paths.map(function (d, i) { return typeof d === 'string' ? h('path', { key: i, d: d }) : h(d[0], Object.assign({ key: i }, d[1])); }));
  }
  var icons = {
    check: function () { return svg(['M20 6 9 17l-5-5']); },
    send: function () { return svg(['M12 19V5', 'm5 12 7-7 7 7']); },
    x: function () { return svg(['M18 6 6 18', 'm6 6 12 12']); },
    search: function () { return svg([['circle', { cx: 11, cy: 11, r: 7 }], 'm20 20-3.5-3.5']); },
    up: function () { return svg(['m18 15-6-6-6 6']); },
    sort: function () { return svg(['m7 15 5 5 5-5', 'm7 9 5-5 5 5']); },
    grid: function () { return svg([['rect', { x: 3, y: 3, width: 7, height: 7, rx: 1 }], ['rect', { x: 14, y: 3, width: 7, height: 7, rx: 1 }], ['rect', { x: 3, y: 14, width: 7, height: 7, rx: 1 }], ['rect', { x: 14, y: 14, width: 7, height: 7, rx: 1 }]]); },
    table: function () { return svg(['M3 5h18', 'M3 12h18', 'M3 19h18', 'M9 5v14']); },
    left: function () { return svg(['m15 18-6-6 6-6']); },
    right: function () { return svg(['m9 18 6-6-6-6']); },
    down: function () { return svg(['m6 9 6 6 6-6']); },
    back: function () { return svg(['m12 19-7-7 7-7', 'M19 12H5']); },
    filters: function () { return svg(['M4 6h10', 'M4 12h4', 'M12 12h8', 'M4 18h12', ['circle', { cx: 16, cy: 6, r: 2 }], ['circle', { cx: 10, cy: 12, r: 2 }], ['circle', { cx: 18, cy: 18, r: 2 }]]); },
    phone: function () { return svg([['rect', { x: 6, y: 2.5, width: 12, height: 19, rx: 2.5 }], 'M11 18.5h2']); },
    soc: function () { return svg([['rect', { x: 4, y: 4, width: 16, height: 16, rx: 2 }], ['rect', { x: 9, y: 9, width: 6, height: 6, rx: 1 }], 'M9 1v3', 'M15 1v3', 'M9 20v3', 'M15 20v3', 'M20 9h3', 'M20 14h3', 'M1 9h3', 'M1 14h3']); },
    memory: function () { return svg(['M6 19v-3', 'M10 19v-3', 'M14 19v-3', 'M18 19v-3', 'M8 11V9', 'M16 11V9', 'M12 11V9', 'M2 15h20', 'M2 7a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2v1.1a2 2 0 0 0 0 3.837V17a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2v-5.1a2 2 0 0 0 0-3.837Z']); },
    rearCamera: function () { return svg(['M14.5 4h-5L7 7H4a2 2 0 0 0-2 2v9a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2V9a2 2 0 0 0-2-2h-3l-2.5-3z', ['circle', { cx: 12, cy: 13, r: 3 }]]); },
    frontCamera: function () { return svg([['circle', { cx: 12, cy: 9, r: 3.5 }], 'M5.5 20a6.5 6.5 0 0 1 13 0', 'M3 7V5a2 2 0 0 1 2-2h2', 'M17 3h2a2 2 0 0 1 2 2v2']); },
    battery: function () { return svg(['M15 7h1a2 2 0 0 1 2 2v6a2 2 0 0 1-2 2h-2', 'M6 7H4a2 2 0 0 0-2 2v6a2 2 0 0 0 2 2h1', 'm11 7-3 5h4l-3 5', 'M22 11v2']); },
    screen: function () { return svg([['rect', { x: 5, y: 2, width: 14, height: 20, rx: 2 }], 'M12 18h.01']); }
  };
  var SPEC_ROWS = [['soc', 'Chipset'], ['memory', 'Memory'], ['rearCamera', 'Rear camera'], ['frontCamera', 'Front camera'], ['battery', 'Battery'], ['screen', 'Screen']];
  function dateLine(p) { return p.released ? 'Released ' + p.released : p.announced ? 'Announced ' + p.announced : 'Date not listed'; }
  function linkProps(p, cls, label) {
    var a = { className: cls, 'aria-label': label };
    if (p.href) a.href = p.href;
    if (p.onOpen) a.onClick = function (e) { if (e.metaKey || e.ctrlKey || e.shiftKey || e.button === 1) return; e.preventDefault(); p.onOpen(e); };
    return a;
  }
  var FOCUSABLE = 'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';
  // Overlay focus rules: on open, remember the opener and move focus inside; Esc closes;
  // when modal, Tab cycles inside; on close, focus returns to the opener.
  function useOverlay(ref, opts) {
    var onClose = React.useRef(opts.onClose); onClose.current = opts.onClose;
    React.useEffect(function () {
      if (!opts.active) return;
      var el = ref.current, opener = document.activeElement;
      if (!el) return;
      var first = el.querySelector('[data-autofocus]') || el.querySelector(FOCUSABLE);
      (first || el).focus({ preventScroll: true });
      function key(e) {
        if (e.key === 'Escape' && onClose.current) { e.stopPropagation(); onClose.current(); return; }
        if (e.key !== 'Tab' || !opts.modal) return;
        var items = Array.prototype.filter.call(el.querySelectorAll(FOCUSABLE), function (x) { return x.offsetParent !== null; });
        if (!items.length) return;
        var a = items[0], z = items[items.length - 1];
        if (e.shiftKey && document.activeElement === a) { e.preventDefault(); z.focus(); }
        else if (!e.shiftKey && document.activeElement === z) { e.preventDefault(); a.focus(); }
      }
      el.addEventListener('keydown', key);
      var prevOverflow = document.body.style.overflow;
      if (opts.modal) document.body.style.overflow = 'hidden';
      return function () {
        el.removeEventListener('keydown', key);
        if (opts.modal) document.body.style.overflow = prevOverflow;
        if (opener && opener.focus && document.contains(opener)) opener.focus({ preventScroll: true });
      };
    }, [opts.active, opts.modal]);
  }
  function useNarrow() {
    var q = typeof window !== 'undefined' && window.matchMedia ? window.matchMedia('(max-width: 959px)') : null;
    var st = React.useState(q ? q.matches : false);
    React.useEffect(function () { if (!q) return; function f() { st[1](q.matches); } q.addEventListener('change', f); return function () { q.removeEventListener('change', f); }; }, []);
    return st[0];
  }
  function specParts(v) { return v && typeof v === 'object' ? [v.value, v.detail] : [v, null]; }

  function Button(p) {
    var variant = p.variant || 'secondary';
    return h('button', Object.assign({ type: 'button' }, omit(p, ['variant', 'size', 'icon', 'className', 'children']), {
      className: cx('pf-btn', variant !== 'secondary' && 'pf-btn-' + variant, p.size === 'sm' && 'pf-btn-sm', p.className)
    }), p.icon, p.children);
  }

  function Badge(p) {
    return h('span', { className: cx('pf-badge', p.tone && p.tone !== 'neutral' && 'pf-badge-' + p.tone, p.className) }, p.children);
  }

  function SearchField(p) {
    var st = React.useState(p.defaultValue || ''), value = p.value != null ? p.value : st[0];
    function set(v) { if (p.value == null) st[1](v); if (p.onChange) p.onChange(v); }
    return h('div', { className: cx('pf-search', p.className), role: 'search' }, icons.search(),
      h('input', { type: 'search', value: value, placeholder: p.placeholder || 'Search phones', 'aria-label': p.placeholder || 'Search phones',
        onChange: function (e) { set(e.target.value); } }),
      value ? h('button', { type: 'button', className: 'pf-search-clear', 'aria-label': 'Clear search', onClick: function () { set(''); } }, icons.x()) : null);
  }

  function Select(p) {
    return h('label', { className: cx('pf-select', p.className) },
      p.label ? h('span', { className: 'pf-select-label' }, p.label) : null,
      h('span', { className: 'pf-select-box' },
        h('select', omit(p, ['label', 'options', 'className']), (p.options || []).map(function (o) {
          return h('option', { key: o.value, value: o.value }, o.label);
        })), icons.down()));
  }

  function Chip(p) {
    return h('button', Object.assign({ type: 'button' }, omit(p, ['selected', 'className', 'children']), {
      className: cx('pf-chip', p.className), 'aria-pressed': p.selected == null ? undefined : !!p.selected
    }), p.selected ? icons.check() : null, p.children);
  }

  function fmtCount(n) { return n == null ? null : h('span', { className: 'pf-count' }, n.toLocaleString('en')); }

  // Piecewise-linear scale: `stops` are values at equal distances along the track,
  // so dense parts of the catalogue get more room. Without stops the scale is linear.
  function makeScale(p) {
    var stops = p.stops || [p.min, p.max], n = stops.length - 1, per = 20, total = n * per;
    function nice(x) { var e = Math.pow(10, Math.floor(Math.log10(x))), m = x / e; return (m <= 1 ? 1 : m <= 2 ? 2 : m <= 2.5 ? 2.5 : m <= 5 ? 5 : 10) * e; }
    function snap(v, seg) { var st = Math.max(p.step || 0, nice((stops[seg + 1] - stops[seg]) / per)); return Math.round(Math.round(v / st) * st * 1e6) / 1e6; }
    function toValue(pos) {
      if (pos <= 0) return stops[0]; if (pos >= total) return stops[n];
      var seg = Math.floor(pos / per), f = (pos - seg * per) / per;
      return Math.min(stops[n], Math.max(stops[0], snap(stops[seg] + f * (stops[seg + 1] - stops[seg]), seg)));
    }
    function toPos(v) {
      if (v <= stops[0]) return 0; if (v >= stops[n]) return total;
      for (var i = 0; i < n; i++) if (v <= stops[i + 1]) return i * per + ((v - stops[i]) / (stops[i + 1] - stops[i])) * per;
      return total;
    }
    return { total: total, toValue: toValue, toPos: toPos, min: stops[0], max: stops[n] };
  }

  function RangeSlider(p) {
    var sc = makeScale(p), min = sc.min, max = sc.max, single = p.single;
    var st = React.useState(p.defaultValue || [min, max]);
    var v = p.value || st[0];
    var fmt = p.format || function (x) { return String(x); };
    function set(nv) { if (!p.value) st[1](nv); if (p.onChange) p.onChange(nv); }
    var lo = single === 'max' ? min : v[0], hi = v[1];
    var open = p.openMin !== false && p.openMax !== false;
    var loOpen = open && lo <= min, hiOpen = open && hi >= max;
    var readout = loOpen && hiOpen ? (p.anyLabel || 'Any') : loOpen ? 'Up to ' + fmt(hi) : hiOpen ? fmt(lo) + ' and up' : fmt(lo) + '–' + fmt(hi);
    var pct = function (x) { return (sc.toPos(x) / sc.total) * 100; };
    var lp = sc.toPos(lo), hp = sc.toPos(hi), hist = p.histogram;
    function text(x, end) { return open && end === 'lo' && x <= min ? (p.anyMinLabel || 'No minimum') : open && end === 'hi' && x >= max ? (p.anyMaxLabel || 'No maximum') : fmt(x); }
    return h('div', { className: cx('pf-range', p.className) },
      h('div', { className: cx('pf-range-readout', loOpen && hiOpen && 'is-any'), 'aria-hidden': true }, readout),
      hist ? h('div', { className: 'pf-hist', 'aria-hidden': true }, hist.map(function (c, i) {
        var top = Math.max.apply(null, hist), x0 = (i / hist.length) * sc.total, x1 = ((i + 1) / hist.length) * sc.total;
        return h('i', { key: i, className: x1 > lp && x0 < hp ? 'in' : '', style: { height: Math.max(2, Math.round((c / top) * 100)) + '%' } });
      })) : null,
      h('div', { className: 'pf-range-track', style: { '--lo': pct(lo) + '%', '--hi': pct(hi) + '%' } },
        single === 'max' ? null : h('input', { type: 'range', min: 0, max: sc.total, step: 1, value: Math.round(lp), 'aria-label': (p.label || '') + ' minimum', 'aria-valuetext': text(lo, 'lo'),
          onChange: function (e) { set([Math.min(sc.toValue(Number(e.target.value)), hi), hi]); } }),
        h('input', { type: 'range', min: 0, max: sc.total, step: 1, value: Math.round(hp), 'aria-label': (p.label || '') + (single === 'max' ? '' : ' maximum'), 'aria-valuetext': text(hi, 'hi'),
          onChange: function (e) { set([lo, Math.max(sc.toValue(Number(e.target.value)), lo)]); } })),
      p.ticks ? h('div', { className: 'pf-range-ticks', 'aria-hidden': true }, p.ticks.map(function (t, i) {
        var last = i === p.ticks.length - 1, first = i === 0;
        return h('span', { key: t, className: first ? 'is-first' : last ? 'is-last' : undefined, style: { left: pct(t) + '%' } }, (p.tickFormat || fmt)(t));
      })) : null);
  }

  function CheckboxList(p) {
    var opts = p.options || [];
    var sel = React.useState(p.defaultValue || []), selected = p.value || sel[0];
    var q = React.useState(''), all = React.useState(false);
    function toggle(val) { var n = selected.indexOf(val) >= 0 ? selected.filter(function (x) { return x !== val; }) : selected.concat([val]); if (!p.value) sel[1](n); if (p.onChange) p.onChange(n); }
    var shown = opts.filter(function (o) { return !q[0] || o.label.toLowerCase().indexOf(q[0].toLowerCase()) >= 0; });
    var limit = p.limit || 8, cut = !q[0] && !all[0] && shown.length > limit;
    if (cut) shown = shown.slice(0, limit);
    return h('div', { className: cx('pf-checks', p.className) },
      p.searchable ? h('div', { className: 'pf-checks-search' }, icons.search(), h('input', { type: 'search', placeholder: p.searchPlaceholder || 'Find', 'aria-label': p.searchPlaceholder || 'Find', value: q[0], onChange: function (e) { q[1](e.target.value); } })) : null,
      h('ul', { role: 'list' }, shown.map(function (o) {
        var on = selected.indexOf(o.value) >= 0, disabled = o.count === 0 && !on;
        return h('li', { key: o.value }, h('label', { className: cx('pf-check', disabled && 'is-disabled') },
          h('input', { type: 'checkbox', checked: on, disabled: disabled, onChange: function () { toggle(o.value); } }),
          h('span', { className: 'pf-check-label' }, o.label), fmtCount(o.count)));
      })),
      cut ? h(Button, { variant: 'ghost', size: 'sm', onClick: function () { all[1](true); } }, 'Show all ' + opts.length) : null,
      q[0] && !shown.length ? h('p', { className: 'pf-checks-none' }, 'No match') : null);
  }

  function Switch(p) {
    var st = React.useState(!!p.defaultChecked), on = p.checked != null ? p.checked : st[0];
    function flip() { if (p.disabled) return; if (p.checked == null) st[1](!on); if (p.onChange) p.onChange(!on); }
    return h('label', { className: cx('pf-switch-row', p.disabled && 'is-disabled', p.className) },
      h('span', { className: 'pf-switch-label' }, p.label, p.hint ? h('span', { className: 'pf-switch-hint' }, p.hint) : null),
      fmtCount(p.count),
      h('button', { type: 'button', role: 'switch', 'aria-checked': on, disabled: p.disabled, className: 'pf-switch', onClick: flip, 'aria-label': p.label }, h('i')));
  }

  function SegmentedControl(p) {
    var st = React.useState(p.defaultValue != null ? p.defaultValue : (p.options[0] || {}).value), val = p.value != null ? p.value : st[0];
    return h('div', { className: cx('pf-seg', p.className), role: 'radiogroup', 'aria-label': p.label }, p.options.map(function (o) {
      var on = o.value === val;
      return h('button', { key: o.value, type: 'button', role: 'radio', 'aria-checked': on, className: 'pf-seg-opt', title: o.count != null ? o.count.toLocaleString('en') + ' phones' : undefined,
        onClick: function () { if (p.value == null) st[1](o.value); if (p.onChange) p.onChange(o.value); } }, o.label);
    }));
  }

  function FilterSection(p) {
    var st = React.useState(p.defaultOpen !== false), open = st[0];
    return h('section', { className: cx('pf-fsec', open && 'is-open', p.className) },
      h('h3', { className: 'pf-fsec-h' }, h('button', { type: 'button', 'aria-expanded': open, onClick: function () { st[1](!open); } },
        h('span', { className: 'pf-fsec-title' }, p.title),
        p.summary ? h('span', { className: 'pf-fsec-sum' }, p.summary) : null,
        icons.down())),
      open ? h('div', { className: 'pf-fsec-body' }, p.children,
        p.summary && p.onReset ? h('div', null, h(Button, { variant: 'ghost', size: 'sm', onClick: p.onReset }, 'Reset ' + p.title.toLowerCase())) : null) : null);
  }

  function FilterField(p) {
    return h('div', { className: 'pf-ffield' }, p.label ? h('div', { className: 'pf-ffield-label' }, p.label) : null, p.children, p.note ? h('p', { className: 'pf-ffield-note' }, p.note) : null);
  }

  function FilterPanel(p) {
    return h('div', { className: cx('pf-fpanel', p.className) },
      p.onReset || p.title !== false ? h('div', { className: 'pf-fpanel-head' }, h('span', { className: 'pf-fpanel-title' }, p.title || 'Filters'), p.onReset ? h(Button, { variant: 'ghost', size: 'sm', onClick: p.onReset }, 'Reset all') : null) : null,
      p.children);
  }

  function Plate(p) {
    return h('div', { className: cx('pf-plate', p.className) },
      p.image ? h('img', { src: p.image, alt: p.alt || '', loading: 'lazy' }) : h('span', { className: 'pf-plate-empty' }, p.brand));
  }

  function PhoneCard(p) {
    var specs = p.specs || {};
    var label = p.brand + ' ' + p.name;
    var price = p.price ? h('span', { className: 'pf-card-price' }, p.price) : h('span', { className: 'pf-card-missing' }, 'Price not listed');
    if (p.loading) {
      return h('div', { className: cx('pf-card', 'pf-card-loading', p.className), 'aria-busy': true, 'aria-label': 'Loading phone' },
        h('div', { className: 'pf-plate pf-skel' }),
        h('div', { className: 'pf-card-main' }, [40, 70, 55, 90, 80, 60, 85, 75, 65, 30].map(function (w, i) { return h('span', { key: i, className: 'pf-skel pf-skel-line', style: { width: w + '%' } }); })));
    }
    if (p.compact) {
      return h('a', linkProps(p, cx('pf-card', 'pf-card-compact', p.className), label),
        h(Plate, { image: p.image, brand: p.brand }),
        h('div', { className: 'pf-card-main' },
          h('div', null, h('div', { className: 'pf-card-brand' }, p.brand), h('h3', { className: 'pf-card-name' }, p.name)),
          p.note ? h('p', { className: 'pf-card-note' }, p.note) : null,
          h('div', { className: 'pf-card-foot' }, price)));
    }
    return h('a', linkProps(p, cx('pf-card', 'pf-card-full', p.className), label),
      h('div', { className: 'pf-card-top' },
        h(Plate, { image: p.image, brand: p.brand }),
        h('div', { className: 'pf-card-id' },
          h('div', { className: 'pf-card-brand' }, p.brand),
          h('h3', { className: 'pf-card-name' }, p.name),
          h('div', { className: 'pf-card-meta' }, h('span', null, dateLine(p)), p.new ? h(Badge, { tone: 'new' }, 'New') : null, p.status ? h(Badge, { tone: 'warn' }, p.status) : null),
          h('div', { className: 'pf-card-pricebox' }, price))),
      h('dl', { className: 'pf-card-specs' }, SPEC_ROWS.map(function (r) {
        var v = specParts(specs[r[0]]);
        return h('div', { key: r[0], className: 'pf-card-row' }, h('dt', null, r[1]),
          h('dd', null, v[0] ? h(React.Fragment, null, h('span', { className: 'pf-card-val' }, v[0]), v[1] ? h('span', { className: 'pf-card-detail' }, v[1]) : null)
                           : h('span', { className: 'pf-card-missing' }, 'Not listed')));
      })));
  }

  function PhoneTable(p) {
    var cols = p.columns || [], rows = p.rows || [];
    var st = React.useState(p.defaultSort || null), sort = p.sort !== undefined ? p.sort : st[0];
    function setSort(key) { var dir = sort && sort.key === key && sort.dir === 'desc' ? 'asc' : 'desc'; var ns = { key: key, dir: dir }; if (p.sort === undefined) st[1](ns); if (p.onSort) p.onSort(ns); }
    var sorted = rows.slice();
    if (sort && !p.onSort) {
      sorted.sort(function (a, b) {
        var x = a.num && a.num[sort.key], y = b.num && b.num[sort.key];
        if (x == null && y == null) return 0; if (x == null) return 1; if (y == null) return -1;
        return sort.dir === 'asc' ? x - y : y - x;
      });
    }
    return h('div', { className: cx('pf-table-wrap', p.className), role: 'region', 'aria-label': 'Phones as a table', tabIndex: 0 },
      h('table', { className: 'pf-table' },
        h('thead', null, h('tr', null,
          h('th', { scope: 'col', className: 'pf-table-phone' }, 'Phone'),
          cols.map(function (c) {
            var on = sort && sort.key === c.key;
            return h('th', { key: c.key, scope: 'col', className: c.numeric ? 'is-num' : undefined, 'aria-sort': on ? (sort.dir === 'asc' ? 'ascending' : 'descending') : undefined },
              c.sortable ? h('button', { type: 'button', onClick: function () { setSort(c.key); } }, c.label, h('span', { className: cx('pf-sort', on && 'is-on', on && sort.dir === 'asc' && 'is-asc') }, on ? icons.down() : icons.sort())) : c.label);
          }))),
        h('tbody', null, sorted.map(function (r) {
          return h('tr', { key: r.href || r.name },
            h('th', { scope: 'row', className: 'pf-table-phone' },
              h('a', linkProps({ href: r.href, onOpen: p.onOpen && function (e) { p.onOpen(r, e); } }, 'pf-table-link', r.brand + ' ' + r.name),
                h(Plate, { image: r.image, brand: r.brand, className: 'pf-plate-xs' }),
                h('span', null, h('span', { className: 'pf-card-brand' }, r.brand), h('span', { className: 'pf-table-name' }, r.name)))),
            cols.map(function (c) {
              var v = r.cells && r.cells[c.key];
              return h('td', { key: c.key, className: c.numeric ? 'is-num' : undefined }, v == null || v === '' ? h('span', { className: 'pf-card-missing' }, 'Not listed') : v);
            }));
        }))));
  }

  function SpecMeter(p) {
    var bins = p.bins || [], top = Math.max.apply(null, bins.concat([1])), n = bins.length;
    var at = Math.min(Math.max(p.at, p.min), p.max), idx = Math.min(n - 1, Math.floor(((at - p.min) / (p.max - p.min)) * n));
    return h('div', { className: cx('pf-meter', p.className) },
      h('div', { className: 'pf-meter-head' }, h('span', { className: 'pf-meter-label' }, p.label), h('span', { className: 'pf-meter-value' }, p.value)),
      h('div', { className: 'pf-meter-hist', 'aria-hidden': true }, bins.map(function (c, i) {
        return h('i', { key: i, className: i === idx ? 'at' : '', style: { height: Math.max(2, Math.round((c / top) * 100)) + '%' } });
      }), h('b', { style: { left: ((at - p.min) / (p.max - p.min)) * 100 + '%' } })),
      h('p', { className: 'pf-meter-text' }, p.sentence));
  }

  function ActiveFilters(p) {
    var items = p.items || [];
    if (!items.length) return null;
    return h('div', { className: cx('pf-active', p.className), role: 'group', 'aria-label': 'Active filters' },
      items.map(function (it) {
        return h('button', { key: it.key || it.label, type: 'button', className: 'pf-chip pf-chip-remove', 'aria-pressed': true, 'aria-label': 'Remove filter ' + it.label, onClick: function () { if (p.onRemove) p.onRemove(it); } }, it.label, icons.x());
      }),
      h(Button, { variant: 'ghost', size: 'sm', onClick: p.onClear }, 'Clear all'));
  }

  function FilterSheet(p) {
    var ref = React.useRef(null), floating = p.floating !== false;
    useOverlay(ref, { active: floating, modal: true, onClose: p.onClose });
    var sheet = h('section', { ref: ref, className: cx('pf-fsheet', floating && 'pf-fsheet-floating', p.className), role: 'dialog', 'aria-modal': floating ? true : undefined, 'aria-labelledby': 'pf-fsheet-title', tabIndex: -1 },
      h('header', { className: 'pf-fsheet-head' },
        h('h2', { className: 'pf-fsheet-title', id: 'pf-fsheet-title' }, 'Filters'),
        p.onClose ? h('button', { type: 'button', className: 'pf-chat-close', 'aria-label': 'Close filters', onClick: p.onClose }, icons.x()) : null),
      h('div', { className: 'pf-fsheet-body' }, p.children),
      h('footer', { className: 'pf-fsheet-foot' },
        h(Button, { onClick: p.onClear }, 'Clear all'),
        h(Button, { variant: 'primary', onClick: p.onApply, disabled: p.count === 0 }, 'Show ' + (p.count != null ? p.count.toLocaleString('en') + ' ' : '') + (p.count === 1 ? 'phone' : 'phones'))));
    return floating ? h(React.Fragment, null, h('div', { className: 'pf-scrim', onClick: p.onClose, 'aria-hidden': true }), sheet) : sheet;
  }

  function EmptyState(p) {
    return h('div', { className: cx('pf-empty', p.className), role: 'status' },
      h('h2', { className: 'pf-empty-title' }, p.title),
      p.children ? h('p', { className: 'pf-empty-body' }, p.children) : null,
      p.action ? h('div', { className: 'pf-empty-action' }, p.action) : null);
  }

  function pages(cur, n) {
    var keep = {}, out = [];
    [1, cur - 1, cur, cur + 1, n].forEach(function (x) { if (x >= 1 && x <= n) keep[x] = true; });
    Object.keys(keep).map(Number).sort(function (a, b) { return a - b; }).forEach(function (x, i, a) { if (i && x - a[i - 1] > 1) out.push('gap' + x); out.push(x); });
    return out;
  }
  function Pagination(p) {
    var cur = p.page || 1, n = p.pageCount || 1, per = p.perPage || 24, total = p.total;
    function go(x) { if (x >= 1 && x <= n && x !== cur && p.onChange) p.onChange(x); }
    var from = (cur - 1) * per + 1, to = total != null ? Math.min(cur * per, total) : cur * per;
    return h('nav', { className: cx('pf-pages', p.className), 'aria-label': 'Pages' },
      total != null ? h('p', { className: 'pf-pages-count' }, from.toLocaleString('en') + '–' + to.toLocaleString('en') + ' of ' + total.toLocaleString('en') + ' phones') : null,
      h('div', { className: 'pf-pages-row' },
        h('button', { type: 'button', className: 'pf-page pf-page-step', disabled: cur <= 1, onClick: function () { go(cur - 1); }, 'aria-label': 'Previous page' }, icons.left()),
        h('span', { className: 'pf-pages-short' }, 'Page ' + cur + ' of ' + n),
        h('span', { className: 'pf-pages-list' }, pages(cur, n).map(function (x) {
          return typeof x === 'string' ? h('span', { key: x, className: 'pf-page-gap' }, '…')
            : h('button', { key: x, type: 'button', className: 'pf-page', 'aria-current': x === cur ? 'page' : undefined, onClick: function () { go(x); } }, x);
        })),
        h('button', { type: 'button', className: 'pf-page pf-page-step', disabled: cur >= n, onClick: function () { go(cur + 1); }, 'aria-label': 'Next page' }, icons.right())));
  }

  var STATE = { yes: 'Yes', no: 'No', partial: 'Partly', to_check: 'To be checked' };
  function stateText(v) {
    if (v == null) return h('span', { className: 'pf-card-missing' }, 'Not listed');
    return h('span', { className: 'pf-combo-state is-' + v }, v === 'yes' ? icons.check() : v === 'no' ? icons.x() : null, STATE[v] || v);
  }
  function bandList(nr) { return nr.map(function (b) { return 'n' + b; }).join(' + ') + (nr.length > 1 && nr.every(function (b) { return b === nr[0]; }) ? ' (same band)' : ''); }
  // The datasheet's "Network combos" group. Reads only the generic `capabilities` block of the
  // combos list: only supported features are listed there and its numbers are lower bounds,
  // so absence reads "Not listed", never "No".
  function NetworkCombos(p) {
    var c = p.capabilities || {}, combos = (c.endc_combos || []).slice();
    combos.sort(function (a, b) { return a.nr.length - b.nr.length || a.nr[0] - b.nr[0] || (a.nr[1] || 0) - (b.nr[1] || 0); });
    var nrCa = c.nr_ca_intra && c.nr_ca_inter ? 'In one band and across bands' : c.nr_ca_intra ? 'In one band' : c.nr_ca_inter ? 'Across bands' : null;
    var rows = [
      ['LTE carrier aggregation', c.lte_ca_max ? h('span', null, h('b', null, c.lte_ca_max), ' carriers') : null],
      ['5G with LTE (EN-DC)', c.nr_nsa ? stateText(c.nr_nsa) : null],
      ['5G bands with LTE', c.nr_bands && c.nr_bands.length ? c.nr_bands.map(function (b) { return 'n' + b; }).join(', ') : null],
      ['5G carrier aggregation', nrCa]
    ];
    return h('div', { className: cx('pf-combos', p.className) },
      h('dl', { className: 'pf-combo-dl' }, rows.map(function (r) {
        return h('div', { key: r[0], className: 'pf-spec-row' }, h('dt', null, r[0]), h('dd', { className: r[1] == null ? 'pf-spec-missing' : undefined }, r[1] == null ? 'Not listed' : r[1]));
      })),
      combos.length ? h('div', { className: 'pf-combo-wrap', role: 'region', 'aria-label': '5G and LTE combinations', tabIndex: 0 },
        h('table', { className: 'pf-combo' },
          h('thead', null, h('tr', null, h('th', { scope: 'col' }, '5G bands'), h('th', { scope: 'col', className: 'is-num' }, 'LTE carriers alongside'))),
          h('tbody', null, combos.map(function (x) {
            return h('tr', { key: x.nr.join('+') }, h('th', { scope: 'row', className: 'pf-combo-bands' }, bandList(x.nr)),
              h('td', { className: 'is-num' }, x.lte_cc ? x.lte_cc : h('span', { className: 'pf-card-missing' }, 'Not given')));
          })))) : null,
      h('p', { className: 'pf-combo-note' }, 'Figures are minimums: the phone may support more.'));
  }

  // How many versions show before "N more".
  var VERSIONS_SHOWN = 4;

  // One configuration's products: each one's lowest price and offers, linked to its page on idealo.it.
  function Listings(p) {
    return h('ul', { className: 'pf-listing-list' }, p.items.map(function (l, i) {
      var body = [h('span', { key: 'n', className: 'pf-listing-name' }, l.name), h('span', { key: 'p', className: 'pf-listing-price' }, l.price), h('span', { key: 'o', className: 'pf-listing-offers' }, l.offers)];
      return h('li', { key: i }, l.href ? h('a', { className: 'pf-listing', href: l.href, target: '_blank', rel: 'noopener noreferrer' }, body) : h('div', { className: 'pf-listing' }, body));
    }));
  }
  // A configuration: its lowest price; tapped, its products open below it.
  function VersionRow(p) {
    var v = p.v;
    var body = [h('span', { key: 'l', className: 'pf-version-label' }, v.label), v.price ? h('span', { key: 'p', className: 'pf-version-price' }, v.price) : null, h('span', { key: 'd', className: 'pf-version-detail' }, v.detail)];
    if (!v.listings || !v.listings.length) return h('li', null, h('div', { className: cx('pf-version', !v.price && 'pf-version-none') }, body));
    return h('li', null, h('details', { className: 'pf-version-item' },
      h('summary', { className: 'pf-version' }, body, h('span', { className: 'pf-version-chevron' }, icons.down())),
      h(Listings, { items: v.listings })));
  }
  function PriceVersions(p) {
    var versions = p.versions;
    if (!versions || !versions.length) return null;
    var head = versions.slice(0, VERSIONS_SHOWN), rest = versions.slice(VERSIONS_SHOWN);
    // The line the price above comes from stays in sight, even when it is a late one ("Other listings").
    var source = rest.filter(function (v) { return v.source; })[0];
    if (source) { head = head.concat([source]); rest = rest.filter(function (v) { return v !== source; }); }
    // Never "1 more": a single hidden line is shown instead, all of them in their order.
    if (rest.length === 1) { head = versions; rest = []; }
    var list = function (items) { return h('ul', { className: 'pf-version-list' }, items.map(function (v, i) { return h(VersionRow, { key: i, v: v }); })); };
    return h('section', { className: cx('pf-versions', p.className), 'aria-label': 'Versions on idealo.it' },
      h('div', { className: 'pf-label' }, 'Versions on idealo.it'),
      list(head),
      rest.length ? h('details', { className: 'pf-versions-more' }, h('summary', null, rest.length + ' more'), list(rest)) : null);
  }
  // The same list in the chat, on a card of its own; the phone's name opens its datasheet.
  function VersionsCard(p) {
    var name = p.brand + ' ' + p.name;
    return h('div', { className: cx('pf-versions-card', p.className) },
      h('p', { className: 'pf-versions-card-name' }, p.href ? h('a', { href: p.href, onClick: p.onOpen }, name) : name),
      h(PriceVersions, { versions: p.versions }));
  }

  function anchor(s) { return 'pf-g-' + String(s).toLowerCase().replace(/[^a-z0-9]+/g, '-'); }
  function Datasheet(p) {
    var groups = p.groups || [];
    if (p.loading) {
      var line = function (w, k) { return h('span', { key: k, className: 'pf-skel pf-skel-line', style: { width: w } }); };
      return h('article', { className: cx('pf-sheet', p.className), 'aria-busy': true, 'aria-label': 'Loading datasheet' },
        p.onBack ? h('div', { className: 'pf-sheet-back' }, h(Button, { variant: 'ghost', icon: icons.back(), onClick: p.onBack }, 'Catalogue')) : null,
        h('div', { className: 'pf-sheet-layout' },
          h('header', { className: 'pf-sheet-head' }, h('div', { className: 'pf-plate pf-plate-lg pf-skel' }), h('div', { className: 'pf-sheet-id' }, line('30%', 1), h('span', { className: 'pf-skel', style: { display: 'block', height: 32, width: '80%', margin: '6px 0' } }), line('50%', 2))),
          h('div', { className: 'pf-sheet-body' }, h('div', { className: 'pf-glance' }, line('35%', 3), h('div', { className: 'pf-skel', style: { height: 96, marginTop: 12 } })),
            h('div', { className: 'pf-spec' }, [1, 2, 3, 4, 5, 6, 7, 8].map(function (i) { return h('div', { key: i, className: 'pf-spec-row' }, line('60%', 'a'), line((40 + (i * 7) % 50) + '%', 'b')); })))));
    }
    return h('article', { className: cx('pf-sheet', p.className) },
      p.onBack ? h('div', { className: 'pf-sheet-back' }, h(Button, { variant: 'ghost', icon: icons.back(), onClick: p.onBack }, 'Catalogue')) : null,
      h('div', { className: 'pf-sheet-layout' },
        h('header', { className: 'pf-sheet-head' },
          h(Plate, { image: p.image, brand: p.brand, alt: p.brand + ' ' + p.name, className: 'pf-plate-lg' }),
          h('div', { className: 'pf-sheet-id' },
            h('div', { className: 'pf-card-brand' }, p.brand),
            h('h1', { className: 'pf-sheet-name' }, p.name),
            h('div', { className: 'pf-card-meta' }, h('span', null, dateLine(p)), p.new ? h(Badge, { tone: 'new' }, 'New') : null, p.status ? h(Badge, { tone: 'warn' }, p.status) : null),
            h('div', { className: 'pf-sheet-price' }, h('div', { className: 'pf-label' }, 'Price'), h('div', { className: 'pf-sheet-amount' }, p.price || 'Not listed'), p.priceNote ? h('div', { className: 'pf-sheet-pnote' }, p.priceHref ? h('a', { href: p.priceHref, target: '_blank', rel: 'noopener noreferrer', title: 'Opens idealo.it in a new tab' }, p.priceNote) : p.priceNote) : null,
              h(PriceVersions, { versions: p.versions })))),
        h('div', { className: 'pf-sheet-body' },
          p.glance && p.glance.length ? h('section', { className: 'pf-glance', 'aria-label': 'At a glance' }, h('h2', { className: 'pf-glance-title' }, 'At a glance', h('span', null, 'against all ' + (p.catalogueSize || '') + ' phones in the catalogue')),
            h('div', { className: 'pf-glance-grid' }, p.glance.map(function (m) { return h(SpecMeter, Object.assign({ key: m.label }, m)); }))) : null,
          h('nav', { className: 'pf-sheet-nav', 'aria-label': 'Datasheet sections' }, groups.map(function (g) {
            return h('a', { key: g.title, href: '#' + anchor(g.title), className: 'pf-chip' }, g.title);
          })),
          h('div', { className: 'pf-spec' }, groups.map(function (g) {
            return h('section', { key: g.title, id: anchor(g.title), className: 'pf-spec-group' }, h('h2', null, g.title),
              g.content ? h('div', { className: 'pf-spec-content' }, g.content) : h('dl', null, g.rows.map(function (r, i) {
                var missing = r.value == null || r.value === '';
                return h('div', { key: i, className: 'pf-spec-row' }, h('dt', null, r.label),
                  h('dd', { className: missing ? 'pf-spec-missing' : undefined }, missing ? 'Not listed' : r.value));
              })));
          })))));
  }

  function ChatLauncher(p) {
    return h('button', Object.assign({ type: 'button' }, omit(p, ['floating', 'className', 'children']), {
      className: cx('pf-launcher', p.floating !== false && 'pf-launcher-floating', p.className), 'aria-label': 'Open the phone assistant'
    }), icons.phone(), h('span', null, p.children || 'Ask'));
  }

  function ChatPanel(p) {
    var ref = React.useRef(null), floating = p.floating !== false, narrow = useNarrow();
    useOverlay(ref, { active: floating, modal: floating && narrow, onClose: p.onClose });
    return h('section', { ref: ref, className: cx('pf-chat', floating && 'pf-chat-floating', p.className), role: floating && narrow ? 'dialog' : 'complementary', 'aria-modal': floating && narrow ? true : undefined, 'aria-label': 'Phone assistant', tabIndex: -1 },
      h('header', { className: 'pf-chat-head' },
        h('span', { className: 'pf-avatar' }, icons.phone()),
        h('div', { className: 'pf-chat-title' }, h('div', null, p.title || 'Phone assistant'), p.subtitle ? h('div', { className: 'pf-chat-sub' }, p.subtitle) : null),
        p.onClose ? h('button', { type: 'button', className: 'pf-chat-close', 'aria-label': 'Close the assistant', onClick: p.onClose }, icons.x()) : null),
      h('div', { className: 'pf-chat-thread', role: 'log', 'aria-live': 'polite', 'aria-relevant': 'additions' }, p.children),
      p.composer ? h('div', { className: 'pf-chat-foot' }, p.composer) : null);
  }

  function ChatWelcome(p) {
    return h('div', { className: cx('pf-welcome', p.className) },
      h('span', { className: 'pf-avatar pf-avatar-lg' }, icons.phone()),
      h('h2', { className: 'pf-welcome-title' }, p.title || 'What matters most in your next phone?'),
      p.children ? h('p', { className: 'pf-welcome-body' }, p.children) : null,
      p.starters && p.starters.length ? h('div', { className: 'pf-welcome-starters' }, p.starters.map(function (s, i) {
        return h('button', { key: i, type: 'button', className: 'pf-starter', onClick: function () { if (p.onStart) p.onStart(s); } }, h('span', { className: 'pf-starter-label' }, s.label || s), s.hint ? h('span', { className: 'pf-starter-hint' }, s.hint) : null);
      })) : null);
  }

  function ChatMessage(p) {
    var user = p.role === 'user';
    return h('div', { className: cx('pf-msg', user ? 'pf-msg-user' : 'pf-msg-assistant', p.error && 'pf-msg-error', p.className) },
      h('div', { className: 'pf-msg-body' },
        h('div', { className: 'pf-bubble' }, p.typing ? h('span', { className: 'pf-typing', 'aria-label': 'Assistant is typing' }, h('i'), h('i'), h('i')) : p.children),
        p.picks ? h('div', { className: 'pf-msg-picks' }, p.picks) : null));
  }

  function ChatQuestion(p) {
    var st = React.useState(p.kind === 'range' ? (p.range.defaultValue || [p.range.min, p.range.max]) : (p.multiple ? [] : null)), v = st[0];
    var done = React.useState(false);
    function answer() {
      var text = p.kind === 'range' ? (p.range.answer ? p.range.answer(v) : v.join('–')) : p.multiple ? v.join(', ') : (p.options.filter(function (o) { return o.value === v; })[0] || {}).label;
      done[1](true); if (p.onAnswer) p.onAnswer(v, text);
    }
    var ready = p.kind === 'range' ? true : p.multiple ? v.length > 0 : v != null;
    return h('div', { className: cx('pf-ask', done[0] && 'is-done', p.className) },
      h('p', { className: 'pf-ask-q' }, p.question),
      p.kind === 'range' ? h(RangeSlider, Object.assign({}, p.range, { value: v, onChange: st[1] }))
        : h('div', { className: 'pf-ask-opts', role: p.multiple ? 'group' : 'radiogroup', 'aria-label': p.question }, p.options.map(function (o) {
            var on = p.multiple ? v.indexOf(o.value) >= 0 : v === o.value;
            return h('label', { key: o.value, className: cx('pf-ask-opt', on && 'is-on') },
              h('input', { type: p.multiple ? 'checkbox' : 'radio', name: p.name || 'q', checked: on, disabled: done[0],
                onChange: function () { st[1](p.multiple ? (on ? v.filter(function (x) { return x !== o.value; }) : v.concat([o.value])) : o.value); } }),
              h('span', null, h('span', { className: 'pf-ask-label' }, o.label), o.hint ? h('span', { className: 'pf-ask-hint' }, o.hint) : null));
          })),
      h('div', { className: 'pf-ask-foot' },
        p.onSkip ? h(Button, { variant: 'ghost', size: 'sm', onClick: p.onSkip, disabled: done[0] }, 'Skip') : null,
        h(Button, { variant: 'primary', size: 'sm', onClick: answer, disabled: !ready || done[0] }, done[0] ? 'Sent' : 'Send')));
  }

  function CompareTable(p) {
    var phones = p.phones || [], rows = p.rows || [];
    function best(r) {
      if (!r.better || !r.raw) return -1;
      var vals = r.raw.filter(function (x) { return x != null; });
      if (vals.length < 2) return -1;
      var target = r.better === 'low' ? Math.min.apply(null, vals) : Math.max.apply(null, vals);
      var hits = r.raw.filter(function (x) { return x === target; }).length;
      return hits === 1 ? r.raw.indexOf(target) : -1;
    }
    return h('div', { className: cx('pf-compare', p.className), role: 'region', 'aria-label': 'Comparison', tabIndex: 0 },
      h('table', null,
        h('thead', null, h('tr', null, h('td'), phones.map(function (ph, i) {
          return h('th', { key: i, scope: 'col' }, h('a', linkProps(ph, 'pf-compare-phone', ph.brand + ' ' + ph.name), h(Plate, { image: ph.image, brand: ph.brand, className: 'pf-plate-xs' }), h('span', null, h('span', { className: 'pf-card-brand' }, ph.brand), h('span', { className: 'pf-table-name' }, ph.name))));
        }))),
        h('tbody', null, rows.map(function (r) {
          var b = best(r);
          return h('tr', { key: r.label }, h('th', { scope: 'row' }, r.label), r.values.map(function (v, i) {
            return h('td', { key: i, className: i === b ? 'is-best' : undefined },
              v == null || v === '' ? h('span', { className: 'pf-card-missing' }, 'Not listed') : v,
              i === b ? h('span', { className: 'pf-best' }, r.better === 'low' ? 'lower' : 'higher') : null);
          }));
        }))),
      p.note ? h('p', { className: 'pf-compare-note' }, p.note) : null);
  }

  function BarChart(p) {
    var bars = p.bars || [], top = Math.max.apply(null, bars.map(function (b) { return b.value; }).concat([0]));
    return h('figure', { className: cx('pf-bars', p.className) },
      h('figcaption', { className: 'pf-bars-title' }, p.title),
      h('ol', { className: 'pf-bars-list' }, bars.map(function (b, i) {
        var w = top > 0 && b.value > 0 ? Math.max(1, (b.value / top) * 100) : 0;
        return h('li', { key: i, className: 'pf-bars-row' },
          h('span', { className: 'pf-bars-label', title: b.label }, b.label),
          h('span', { className: 'pf-bars-track', 'aria-hidden': true }, h('i', { style: { width: w + '%' } })),
          h('span', { className: 'pf-bars-value' }, b.display));
      })),
      p.note ? h('p', { className: 'pf-bars-note' }, p.note) : null);
  }

  function ChatComposer(p) {
    var st = React.useState(p.defaultValue || ''), value = p.value != null ? p.value : st[0];
    function set(v) { if (p.value == null) st[1](v); if (p.onChange) p.onChange(v); }
    function send() { var v = value.trim(); if (!v || p.disabled) return; if (p.onSend) p.onSend(v); set(''); }
    return h('div', { className: cx('pf-composer', p.className) },
      p.suggestions && p.suggestions.length ? h('div', { className: 'pf-suggest' }, p.suggestions.map(function (s, i) {
        return h(Chip, { key: i, onClick: function () { if (p.onSend) p.onSend(s); } }, s);
      })) : null,
      h('div', { className: 'pf-composer-box' },
        h('textarea', {
          rows: 1, value: value, placeholder: p.placeholder || 'What do you need in a phone?', 'aria-label': 'Message the assistant',
          onChange: function (e) { set(e.target.value); },
          onKeyDown: function (e) { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send(); } }
        }),
        h('button', { type: 'button', className: 'pf-icon-btn', 'aria-label': 'Send', disabled: p.disabled || !value.trim(), onClick: send }, icons.send())));
  }

  window.PhoneFinder = Object.assign(window.PhoneFinder || {}, {
    Button: Button, Badge: Badge, SearchField: SearchField, Select: Select, Chip: Chip, RangeSlider: RangeSlider, CheckboxList: CheckboxList, Switch: Switch, SegmentedControl: SegmentedControl, FilterSection: FilterSection, FilterField: FilterField, FilterPanel: FilterPanel, ActiveFilters: ActiveFilters, FilterSheet: FilterSheet, PhoneCard: PhoneCard, Pagination: Pagination, EmptyState: EmptyState,
    Datasheet: Datasheet, PriceVersions: PriceVersions, VersionsCard: VersionsCard, NetworkCombos: NetworkCombos, ChatWelcome: ChatWelcome, ChatLauncher: ChatLauncher, ChatPanel: ChatPanel, ChatMessage: ChatMessage, ChatQuestion: ChatQuestion, CompareTable: CompareTable, BarChart: BarChart, ChatComposer: ChatComposer, PhoneTable: PhoneTable, SpecMeter: SpecMeter
  });
})();
