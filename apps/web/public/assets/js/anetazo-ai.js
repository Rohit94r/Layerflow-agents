/* Anetazo AI page behaviour.
   1. Hero headline stream  2. Agent workshop demo  3. Runtime replay
   4. Agent catalog search and filters  5. Blog search  6. Shelves, off-screen pausing, scroll progress
   Parts 2 to 5 come from the earlier Anetazo AI page and drive the same markup hooks (ids and classes).
   The booking dialog lives in anetazo-booking.js (shared with the home page).
   Everything is progressive: without this file the page shows its static content. */

/* Hero: the headline streams in word by word, the way an agent writes. */
(function () {
  if (!window.matchMedia || window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
  var h = document.querySelector('[data-stream]');
  if (!h) return;
  var words = h.textContent.trim().split(/\s+/);
  h.setAttribute('aria-label', h.textContent.trim());
  h.textContent = '';
  words.forEach(function (w, i) {
    if (i) h.appendChild(document.createTextNode(' '));
    var t = document.createElement('span');
    t.className = 'tok';
    t.setAttribute('aria-hidden', 'true');
    t.style.setProperty('--i', i);
    t.textContent = w;
    h.appendChild(t);
  });
  var caret = document.createElement('span');
  caret.className = 'tok-caret';
  caret.setAttribute('aria-hidden', 'true');
  caret.style.setProperty('--i', words.length);
  h.appendChild(caret);
  h.setAttribute('data-streaming', '');
})();

/* Agent workshop — scripted, game-style demo. Every visual is a pure function of a virtual
   clock `t`, so pause / offscreen / scenario jumps never desync the scene. */
(function () {
  var root = document.getElementById('ws');
  if (!root) return;
  function byId(id) { return document.getElementById(id); }
  function clamp01(x) { return x < 0 ? 0 : x > 1 ? 1 : x; }
  function outBack(x) { var c = 1.70158; x -= 1; return 1 + (c + 1) * x * x * x + c * x * x; }
  function outCubic(x) { return 1 - Math.pow(1 - x, 3); }
  function inOut(x) { return x < .5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2; }

  // Station base points in SVG space: left, back, right, front.
  var ST = [{ x: 88, y: 160 }, { x: 170, y: 121 }, { x: 252, y: 160 }, { x: 170, y: 199 }];
  var PLATE = { x: 170, y: 10 };
  var FLY = 560, EXIT = 450;

  var SCENARIOS = [
    { agent: 'Invoice & Ops Reconciler', id: 'AGT-004', dept: 'Finance & Procurement',
      prompt: 'Match vendor invoices to POs and sync approved ones to Tally',
      steps: [
        { ic: 'description', v: 'Extract', x: 'Read vendor invoices', o: '+14 PDFs', ms: 1200 },
        { ic: 'fact_check', v: 'Verify', x: 'Match to open POs', o: '13 of 14', ms: 1400 },
        { ic: 'flag', v: 'Flag', x: 'Price mismatch on 1', o: '1 held', ms: 1000 },
        { ic: 'sync', v: 'Sync', x: 'Post entries to Tally', o: '+13 posted', ms: 1200 }
      ],
      result: '13 invoices reconciled, 1 held', meta: '1 sent for approval',
      route: /invoice|vendor|purchase|\bpos?\b|tally|\berp\b|\bsap\b|financ|account|reconcil|payable|procure|payroll|expense|\bops\b|operation/gi },
    { agent: 'Geo-SEO Strategist', id: 'AGT-019', dept: 'Organic Growth',
      prompt: 'Create landing pages for our top 5 cities',
      steps: [
        { ic: 'travel_explore', v: 'Research', x: 'Local search demand', o: '+312 terms', ms: 1300 },
        { ic: 'hub', v: 'Cluster', x: 'Group by buyer intent', o: '18 groups', ms: 1100 },
        { ic: 'edit_note', v: 'Draft', x: 'City landing pages', o: '+5 pages', ms: 1400 },
        { ic: 'publish', v: 'Publish', x: 'Send to CMS for review', o: 'queued', ms: 1000 }
      ],
      result: '5 city pages drafted for review', meta: '18 keyword clusters',
      route: /\bseo\b|market|content|landing|blog|campaign|keyword|cit(y|ies)|local|traffic|brand|social|\bads?\b/gi },
    { agent: 'Inbound Lead Qualifier', id: 'AGT-036', dept: 'Revenue & SDR',
      prompt: 'Reply to new WhatsApp leads and book qualified demos',
      steps: [
        { ic: 'chat', v: 'Trigger', x: 'New WhatsApp enquiry', o: '+1 lead', ms: 1000 },
        { ic: 'person_search', v: 'Enrich', x: 'HubSpot + GSTIN check', o: 'verified', ms: 1300 },
        { ic: 'speed', v: 'Score', x: 'Fit against your ICP', o: '86/100', ms: 1100 },
        { ic: 'event_available', v: 'Book', x: 'Demo slot + CRM log', o: 'Thu 11:30', ms: 1200 }
      ],
      result: 'Demo booked for Thu 11:30', meta: 'lead synced to HubSpot',
      route: /lead|sales|whatsapp|demo|\bcrm\b|hubspot|salesforce|prospect|enquir|inquir|follow.?up|deal|pipeline/gi },
    { agent: 'SLA & Ticket Triage', id: 'AGT-015', dept: 'IT & Client Support',
      prompt: 'Resolve tier-1 tickets from our SOPs and flag SLA risks',
      steps: [
        { ic: 'inbox', v: 'Intake', x: 'Slack + email tickets', o: '+32 new', ms: 1000 },
        { ic: 'category', v: 'Classify', x: 'Match to your SOPs', o: '27 tier-1', ms: 1200 },
        { ic: 'task_alt', v: 'Resolve', x: 'Reply and close', o: '+27 closed', ms: 1400 },
        { ic: 'priority_high', v: 'Escalate', x: 'SLA breach risk', o: '5 on-call', ms: 1000 }
      ],
      result: '27 tickets closed, 5 escalated', meta: 'all within SLA',
      route: /ticket|support|\bsla\b|help.?desk|customer service|escalat|complain|\bit\b|incident/gi }
  ];

  var el = {
    prompt: byId('ws-prompt-text'), status: byId('ws-status'), timer: byId('ws-timer'), toggle: byId('ws-toggle'),
    announce: byId('ws-announce'), plate: byId('ws-plate'), plateName: byId('ws-plate-name'), plateId: byId('ws-plate-id'),
    activity: byId('ws-activity'), wait: byId('ws-await'), packet: byId('ws-packet'),
    agent: byId('ws-agent'), agentName: byId('ws-agent-name'), agentDept: byId('ws-agent-dept'), agentId: byId('ws-agent-id'),
    result: byId('ws-result'), resTitle: byId('ws-result-title'), resMeta: byId('ws-result-meta')
  };
  var pills = root.querySelectorAll('.ws-scn'), rows = root.querySelectorAll('.ws-step');
  var st = [], bots = [], signs = [], toasts = [], segs = [];
  for (var n = 0; n < 4; n++) {
    var g = byId('ws-st-' + n), b = byId('ws-bot-' + n), sg = byId('ws-sign-' + n);
    st.push({ g: g, rise: g.querySelector('.ws-st-rise') });
    bots.push({ g: b, drop: b.querySelector('.ws-bot-drop'), shadow: b.querySelector('.ws-bot-shadow') });
    signs.push({ el: sg, ico: sg.querySelector('.ws-sign-ico'), verb: sg.querySelector('.ws-sign-verb'), bar: sg.querySelector('.ws-sign-bar i') });
    toasts.push(byId('ws-toast-' + n));
    if (n < 3) segs.push(byId('ws-seg-' + n));
  }

  // Write-through cache: touch the DOM only when a value actually changes.
  function attr(e, name, v) { if (e['_a' + name] !== v) { e['_a' + name] = v; e.setAttribute(name, v); } }
  function css(e, prop, v) { if (e['_s' + prop] !== v) { e['_s' + prop] = v; e.style[prop] = v; } }
  function text(e, v) { if (e.textContent !== v) e.textContent = v; }
  function state(e, s) {
    if (e._st === s) return;
    if (e._st) e.classList.remove('is-' + e._st);
    e.classList.add('is-' + s);
    e._st = s;
  }

  var reduced = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  var tl = null, t = 0, playing = !reduced, inView = true, raf = 0, last = 0, filled = false;

  // Timeline (ms): type request → deploy agents → [packet hop → work] × 4 → deliver → hold.
  function build(i, custom) {
    var s = SCENARIOS[i], txt = custom || s.prompt, base = custom ? 18 : 24, at = 0, typed = [];
    for (var c = 0; c < txt.length; c++) {
      at += base + ((c * 7) % 5) * 5 + (txt.charAt(c) === ' ' ? base * 0.8 : 0);
      typed.push(at);
    }
    var tAgent = at + 350, x = tAgent + 1000, fly = [], plan = [];
    s.steps.forEach(function (step) {
      fly.push({ start: x, end: x + FLY }); x += FLY;
      plan.push({ start: x, end: x + step.ms }); x += step.ms;
    });
    fly.push({ start: x, end: x + FLY });
    var tResult = x + FLY + 120;
    return { i: i, s: s, text: txt, typed: typed, tType: at, tAgent: tAgent, fly: fly, plan: plan,
             tResult: tResult, total: tResult + (custom ? 7000 : 4200) };
  }

  function load(i, custom) {
    tl = build(i, custom);
    filled = false;
    root.classList.remove('is-complete');
    pills.forEach(function (p, k) {
      p.setAttribute('aria-pressed', k === i ? 'true' : 'false');
      p.firstElementChild.style.transform = 'scaleX(0)';
    });
  }

  // Scenario text goes in while everything is still hidden, so swaps never flash.
  function fill() {
    var s = tl.s;
    el.plateName.textContent = el.agentName.textContent = s.agent;
    el.plateId.textContent = el.agentId.textContent = s.id;
    el.agentDept.textContent = s.dept;
    el.resTitle.textContent = s.result;
    el.resMeta.textContent = 'Done in ' + ((tl.tResult - tl.tAgent) / 1000).toFixed(1) + 's · ' + s.meta;
    s.steps.forEach(function (step, k) {
      signs[k].ico.textContent = step.ic;
      signs[k].verb.textContent = step.v;
      toasts[k].textContent = step.o;
      var c = rows[k].children;
      c[1].textContent = step.v; c[2].textContent = step.x; c[3].textContent = step.o;
    });
    filled = true;
  }

  function fmt(ms) {
    var s = ms / 1000, m = Math.floor(s / 60);
    return (m < 10 ? '0' : '') + m + ':' + ((s % 60) < 10 ? '0' : '') + (s % 60).toFixed(1);
  }

  function render() {
    var s = tl.s, k;

    var c = 0;
    while (c < tl.typed.length && tl.typed[c] <= t) c++;
    text(el.prompt, tl.text.slice(0, c));
    root.classList.toggle('is-typing', t < tl.tType + 400);

    var e = clamp01((t - (tl.total - EXIT)) / EXIT), keep = 1 - e * e * e;   // end-of-loop fade
    var matched = t >= tl.tAgent;
    if (matched && !filled) fill();

    var pIn = matched ? outBack(clamp01((t - tl.tAgent) / 380)) : 0;
    css(el.plate, 'transform', 'translateY(' + ((pIn - 1) * 140).toFixed(1) + '%)');
    css(el.plate, 'opacity', pIn > 0 ? keep.toFixed(3) : '0');
    css(el.wait, 'opacity', (1 - clamp01((t - tl.tAgent + 250) / 250)).toFixed(3));
    el.agent.classList.toggle('is-on', matched);

    var done = 0;
    for (k = 0; k < 4; k++) {
      var w = tl.plan[k];
      var sState = t < w.start ? 'idle' : t < w.end ? 'run' : 'done';
      if (sState === 'done') done++;

      var r = outBack(clamp01((t - tl.tAgent - 120 - k * 90) / 450)) * keep;
      attr(st[k].rise, 'transform', 'scale(1 ' + r.toFixed(3) + ')');
      attr(st[k].g, 'opacity', r > 0.001 ? '1' : '0');
      state(st[k].g, sState);

      var d = clamp01((t - tl.tAgent - 300 - k * 90) / 480);
      attr(bots[k].drop, 'transform', 'translate(0 ' + (-46 * (1 - outBack(d))).toFixed(2) + ')');
      attr(bots[k].g, 'opacity', (d > 0 ? Math.min(1, d * 4) * keep : 0).toFixed(3));
      attr(bots[k].shadow, 'rx', (8 * (0.35 + 0.65 * outCubic(d))).toFixed(2));
      state(bots[k].g, sState);

      css(signs[k].el, 'transform', 'translate(-50%,-50%) scale(' + Math.max(0, Math.min(r, 1.08)).toFixed(3) + ')');
      css(signs[k].el, 'opacity', r > 0.02 ? '1' : '0');
      state(signs[k].el, sState);
      css(signs[k].bar, 'width', sState === 'run' ? ((t - w.start) / (w.end - w.start) * 100).toFixed(1) + '%' : '0%');

      var p = (t - w.end) / 1200;
      if (p >= 0 && p <= 1) {
        css(toasts[k], 'opacity', (p < .15 ? p / .15 : 1 - (p - .15) / .85).toFixed(3));
        css(toasts[k], 'transform', 'translate(-50%, calc(-50% - ' + (20 + 28 * outCubic(p)).toFixed(1) + 'px))');
      } else css(toasts[k], 'opacity', '0');

      rows[k].classList.toggle('is-on', t >= tl.tAgent + 200 + k * 60);
      state(rows[k], sState);
    }

    for (k = 0; k < 3; k++) segs[k].classList.toggle('is-lit', t >= tl.fly[k + 1].end && keep > 0.5);

    var pos = null;
    for (k = 0; k < tl.fly.length; k++) {
      var f = tl.fly[k];
      if (t >= f.start && t < f.end) {
        var q = inOut((t - f.start) / FLY);
        var a = k === 0 ? PLATE : { x: ST[k - 1].x, y: ST[k - 1].y - 42 };
        var z = k === 4 ? PLATE : { x: ST[k].x, y: ST[k].y - 42 };
        pos = { x: a.x + (z.x - a.x) * q, y: a.y + (z.y - a.y) * q - 30 * Math.sin(Math.PI * q), rot: (q - .5) * 24 };
        break;
      }
    }
    if (pos) {
      attr(el.packet, 'transform', 'translate(' + pos.x.toFixed(1) + ' ' + pos.y.toFixed(1) + ') rotate(' + pos.rot.toFixed(1) + ')');
      attr(el.packet, 'opacity', '1');
    } else attr(el.packet, 'opacity', '0');

    var complete = t >= tl.tResult;
    root.classList.toggle('is-complete', complete);
    el.result.classList.toggle('is-on', complete);

    var cur = s.steps[Math.min(done, 3)];
    text(el.activity, !matched ? '' : complete ? s.result : t < tl.plan[0].start ? 'Deploying 4 agents…'
      : done === 4 ? 'Delivering result…' : cur.v + ' · ' + cur.x);
    text(el.status, (t < tl.tType ? 'reading request' : !matched ? 'matching agents'
      : t < tl.plan[0].start ? 'deploying' : done < 4 ? 'step ' + (done + 1) + ' of 4'
      : !complete ? 'delivering' : 'complete'));
    text(el.timer, fmt(Math.max(0, Math.min(t, tl.tResult) - tl.tAgent)));
    pills[tl.i].firstElementChild.style.transform = 'scaleX(' + Math.min(1, t / tl.total) + ')';
  }

  function active() { return playing && inView && !document.hidden; }

  function frame(ts) {
    raf = 0;
    if (!active()) return;
    t += last ? Math.min(ts - last, 100) : 16;
    last = ts;
    if (t >= tl.total) { load((tl.i + 1) % SCENARIOS.length); t = 0; }
    render();
    raf = requestAnimationFrame(frame);
  }

  function kick() {
    if (active() && !raf) { last = 0; raf = requestAnimationFrame(frame); }
  }

  function syncToggle() {
    root.classList.toggle('is-paused', !playing);
    el.toggle.setAttribute('aria-label', playing ? 'Pause demo' : 'Play demo');
    el.toggle.firstElementChild.textContent = playing ? 'pause' : 'play_arrow';
  }

  // Start scenario i. Reduced motion jumps straight to the finished run.
  function start(i, custom) {
    load(i, custom);
    t = reduced ? tl.tResult : 0;
    playing = !reduced;
    syncToggle();
    render();
    kick();
  }

  el.toggle.addEventListener('click', function () {
    playing = !playing;
    if (playing && reduced && t >= tl.tResult) t = 0; // reduced motion: Play replays the run
    syncToggle();
    kick();
  });

  pills.forEach(function (btn) {
    btn.addEventListener('click', function () { start(parseInt(btn.getAttribute('data-ws-scn'), 10)); });
  });

  // Hovering a station or a log row highlights its partner.
  function hover(k, on) {
    st[k].g.classList.toggle('is-hover', on);
    signs[k].el.classList.toggle('is-hover', on);
    rows[k].classList.toggle('is-hover', on);
  }
  [].forEach.call(rows, function (row, k) {
    [row, signs[k].el].forEach(function (target) {
      target.addEventListener('mouseenter', function () { hover(k, true); });
      target.addEventListener('mouseleave', function () { hover(k, false); });
    });
  });

  // Finder, "Try" chips and catalog cards → run the best-matching agent team.
  var form = byId('ws-finder'), input = byId('ws-prompt');
  function route(q) {
    var best = 0, bestScore = 0;
    SCENARIOS.forEach(function (s, k) {
      var score = (q.match(s.route) || []).length;
      if (score > bestScore) { best = k; bestScore = score; }
    });
    return best;
  }
  function reveal() { root.scrollIntoView({ block: 'nearest', behavior: reduced ? 'auto' : 'smooth' }); }
  function runFromFinder() {
    var q = (input.value || '').trim().replace(/\s+/g, ' ');
    if (!q) { input.focus(); return; }
    if (q.length > 110) q = q.slice(0, 108) + '…';
    var i = route(q);
    start(i, q);
    el.announce.textContent = 'Matched ' + SCENARIOS[i].agent + '. Result: ' + SCENARIOS[i].result + '.';
    reveal();
  }
  form.addEventListener('submit', function (e) { e.preventDefault(); runFromFinder(); });
  document.querySelectorAll('.ws-try').forEach(function (chip) {
    chip.addEventListener('click', function () { input.value = chip.getAttribute('data-q'); runFromFinder(); });
  });
  document.querySelectorAll('[data-run]').forEach(function (btn) {
    btn.addEventListener('click', function () { start(parseInt(btn.getAttribute('data-run'), 10)); reveal(); });
  });

  // Only spend frames while the demo is on screen and the tab is visible.
  if ('IntersectionObserver' in window) {
    new IntersectionObserver(function (entries) { inView = entries[0].isIntersecting; kick(); }, { threshold: 0.15 }).observe(root);
  }
  document.addEventListener('visibilitychange', kick);

  start(0);
})();

/* Live runtime trace: one scripted agent run on a loop. Like the hero, every visual is a pure
   function of a virtual clock `t`, so pausing or scrolling away never desyncs it. */
(function () {
  var root = document.getElementById('rt');
  if (!root) return;
  function byId(id) { return document.getElementById(id); }
  function clamp01(x) { return x < 0 ? 0 : x > 1 ? 1 : x; }
  function outBack(x) { var c = 1.70158; x -= 1; return 1 + (c + 1) * x * x * x + c * x * x; }
  function outCubic(x) { return 1 - Math.pow(1 - x, 3); }
  function inOut(x) { return x < .5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2; }

  // Timeline (ms). Reply time on the stat card = T_REPLY - T_MSG, so the numbers always agree.
  var T_TYPING = 300, T_MSG = 1500, T_COMPOSE = 7150, T_DROP = 1900, MOVE = 450, T_REPLY = 7800, T_STATS = 8100, TOTAL = 12500, EXIT = 450;
  var STEPS = [
    { start: 2400, ms: 1100, log: '→ intent: demo · lang: en' },
    { start: 3950, ms: 1700, log: '→ contact + GSTIN verified' },
    { start: 6100, ms: 1400, log: '→ Thu 11:30 · CRM logged' }
  ];
  var STATS = [
    { el: byId('rt-s0'), to: (T_REPLY - T_MSG) / 1000, dp: 1 },
    { el: byId('rt-s1'), to: 0, dp: 0 },
    { el: byId('rt-s2'), to: 86, dp: 0 }
  ];
  var botMid = 23;   // px from the robot SVG's top edge to its body centre (measured: desktop draws it larger)

  var elToggle = byId('rt-toggle'), elTimer = byId('rt-timer'), elTyping = byId('rt-typing'), elMsg = byId('rt-msg');
  var elReply = byId('rt-reply'), elCompose = byId('rt-typing-out'), elBot = byId('rt-bot'), elDrop = byId('rt-bot-drop'), elBotG = byId('rt-bot-g');
  var elShadow = byId('rt-bot-shadow'), elRail = root.querySelector('.rt-rail'), elFill = byId('rt-rail-fill');
  var steps = [].map.call(root.querySelectorAll('.rt-step'), function (li) {
    return { li: li, log: li.querySelector('.rt-log-t'), logBox: li.querySelector('.rt-log'), bar: li.querySelector('.rt-bar i') };
  });
  var reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  var t = 0, playing = true, inView = true, raf = 0, last = 0, mid = [0, 0, 0];

  // Write-through caches: only touch the DOM when a value actually changes.
  var cache = new Map();
  function put(el, key, val, fn) {
    var m = cache.get(el); if (!m) cache.set(el, m = {});
    if (m[key] !== val) { m[key] = val; fn(); }
  }
  function css(el, prop, val) { put(el, prop, val, function () { el.style[prop] = val; }); }
  function attr(el, name, val) { put(el, '@' + name, val, function () { el.setAttribute(name, val); }); }
  function text(el, val) { put(el, '#', val, function () { el.textContent = val; }); }
  function cls(el, name, on) { put(el, '.' + name, on, function () { el.classList.toggle(name, on); }); }
  function state(el, s) { cls(el, 'is-run', s === 'run'); cls(el, 'is-done', s === 'done'); }

  // Card centres move when fonts load or the width changes, so measure rather than hard-code.
  function measure() {
    botMid = elBot.getBoundingClientRect().height * 19 / 35;
    steps.forEach(function (s, k) { mid[k] = s.li.offsetTop + s.li.offsetHeight / 2; });
    elRail.style.top = mid[0] + 'px';
    elRail.style.height = (mid[2] - mid[0]) + 'px';
    render();
  }

  function botY() {
    for (var k = 0; k < STEPS.length; k++) {
      var end = STEPS[k].start + STEPS[k].ms;
      if (t < end) return mid[k];
      if (k < STEPS.length - 1 && t < end + MOVE) return mid[k] + (mid[k + 1] - mid[k]) * inOut((t - end) / MOVE);
    }
    return mid[STEPS.length - 1];
  }

  function fmt(ms) { return '00:' + (ms < 10000 ? '0' : '') + (ms / 1000).toFixed(1); }

  // Bubble pop: scale up from its tail corner with a little overshoot.
  function pop(el, t0, keep) {
    var q = clamp01((t - t0) / 320);
    css(el, 'opacity', (clamp01((t - t0) / 140) * keep).toFixed(3));
    css(el, 'transform', q >= 1 ? 'none' : 'translateY(' + ((1 - q) * 8).toFixed(1) + 'px) scale(' + (.9 + .1 * outBack(q)).toFixed(3) + ')');
  }

  function render() {
    var e = clamp01((t - (TOTAL - EXIT)) / EXIT), keep = 1 - e * e * e;   // end-of-loop fade

    // 1. The enquiry: typing dots, then the message
    var ty = t < T_TYPING ? 0 : t < T_MSG ? clamp01((t - T_TYPING) / 160) : 1 - clamp01((t - T_MSG) / 120);
    css(elTyping, 'opacity', ty.toFixed(3));
    css(elTyping, 'transform', 'scale(' + (.85 + .15 * outBack(clamp01((t - T_TYPING) / 260))).toFixed(3) + ')');
    pop(elMsg, T_MSG, keep);

    // 2. The robot drops onto the rail, then rides it from step to step
    var d = clamp01((t - T_DROP) / 450), y = botY();
    css(elBot, 'opacity', (Math.min(1, d * 4) * keep).toFixed(3));
    css(elBot, 'transform', 'translateY(' + (y - botMid).toFixed(1) + 'px)');
    attr(elDrop, 'transform', 'translate(0 ' + (-34 * (1 - outBack(d))).toFixed(2) + ')');
    attr(elShadow, 'rx', (8 * (.35 + .65 * outCubic(d))).toFixed(2));
    var span = mid[2] - mid[0];
    css(elFill, 'transform', 'scaleY(' + (d > 0 && span > 0 ? (y - mid[0]) / span : 0).toFixed(3) + ')');
    css(elFill, 'opacity', keep.toFixed(3));

    var running = -1, done = 0;
    steps.forEach(function (s, k) {
      var w = STEPS[k], end = w.start + w.ms;
      var st = t < w.start ? 'idle' : t < end ? 'run' : 'done';
      if (st === 'run') running = k;
      if (st === 'done') done++;
      state(s.li, st);
      cls(s.li, 'is-typing', st === 'run');
      // Log line types out over the first 60% of the step
      var n = st === 'idle' ? 0 : Math.round(w.log.length * clamp01((t - w.start - 120) / (w.ms * .6)));
      text(s.log, w.log.slice(0, n));
      css(s.logBox, 'opacity', keep.toFixed(3));
      css(s.bar, 'width', st === 'run' ? ((t - w.start) / w.ms * 100).toFixed(1) + '%' : '0%');
    });
    // Working at the desk while a step runs, a happy hop after each one lands, sleepy before the first
    state(elBotG, running >= 0 ? 'run' : done > 0 ? 'done' : 'idle');

    // 3. The agent types, the reply goes out, then the run's numbers count up
    var co = t < T_COMPOSE ? 0 : t < T_REPLY ? clamp01((t - T_COMPOSE) / 160) : 1 - clamp01((t - T_REPLY) / 120);
    css(elCompose, 'opacity', co.toFixed(3));
    css(elCompose, 'transform', 'scale(' + (.85 + .15 * outBack(clamp01((t - T_COMPOSE) / 260))).toFixed(3) + ')');
    pop(elReply, T_REPLY, keep);
    STATS.forEach(function (s, k) {
      var p = clamp01((t - T_STATS - k * 120) / 700);
      text(s.el, (s.to * outCubic(p)).toFixed(s.dp));
      css(s.el, 'opacity', (.35 + .65 * Math.min(1, p * 3) * keep).toFixed(3));
      css(s.el, 'transform', p > 0 && p < 1 ? 'scale(' + (1 + .12 * Math.sin(Math.PI * p)).toFixed(3) + ')' : 'none');
    });

    text(elTimer, fmt(Math.max(0, Math.min(t, T_REPLY) - T_MSG)));
  }

  function active() { return playing && inView && !document.hidden; }

  function frame(ts) {
    raf = 0;
    if (!active()) return;
    t += last ? Math.min(ts - last, 100) : 16;
    last = ts;
    if (t >= TOTAL) t = 0;
    render();
    raf = requestAnimationFrame(frame);
  }

  function kick() {
    if (active() && !raf) { last = 0; raf = requestAnimationFrame(frame); }
  }

  function syncToggle() {
    root.classList.toggle('is-paused', !playing);
    elToggle.setAttribute('aria-label', playing ? 'Pause demo' : 'Play demo');
    elToggle.firstElementChild.textContent = playing ? 'pause' : 'play_arrow';
  }

  elToggle.addEventListener('click', function () {
    playing = !playing;
    if (playing && reduced && t >= T_STATS + 940) t = 0;   // reduced motion: Play replays the run
    syncToggle();
    kick();
  });

  // Only spend frames while the section is on screen and the tab is visible.
  if ('IntersectionObserver' in window) {
    new IntersectionObserver(function (entries) { inView = entries[0].isIntersecting; kick(); }, { threshold: 0.15 }).observe(root);
  }
  document.addEventListener('visibilitychange', kick);
  window.addEventListener('resize', measure);
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(measure);

  // Reduced motion: show the finished run, paused.
  t = reduced ? T_STATS + 940 : 0;
  playing = !reduced;
  syncToggle();
  measure();
  kick();
})();

/* Agent catalog: instant search + department filter over one list that scrolls inside its own box.
   To add an agent, copy an <article> inside #cat-list and set data-dept to ops, mkt or sales.
   Optional data-keywords="tally, gst" adds search words that are not shown on the card. */
(function () {
  function byId(id) { return document.getElementById(id); }
  var list = byId('cat-list'), input = byId('cat-q');
  if (!list || !input) return;
  var clear = byId('cat-clear'), status = byId('cat-status'), empty = byId('cat-empty'), emptyMsg = byId('cat-empty-msg');
  var btnReset = byId('cat-reset'), btnAll = byId('cat-all'), hint = byId('cat-hint');
  var filters = document.querySelectorAll('.cat-filter');
  var NAMES = { all: '', ops: 'Operations', mkt: 'Marketing', sales: 'Sales' };
  var dept = 'all', timer = 0;
  function text(el) { return el ? el.textContent : ''; }
  var items = [].map.call(list.querySelectorAll('article'), function (a) {
    var n = a.querySelector('.cat-name'), x = a.querySelector('.cat-desc'), d = a.getAttribute('data-dept') || '';
    var hay = [text(n), text(x), text(a.querySelector('.cat-sub')), text(a.querySelector('.cat-id')), NAMES[d] || '', a.getAttribute('data-keywords') || '']
      .join(' ').replace(/\s+/g, ' ').toLowerCase();
    return { el: a, dept: d, n: n, x: x, name: text(n), desc: text(x), hay: hay };
  });

  function esc(s) { return s.replace(/[&<>"]/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]; }); }
  function mark(s, re) {   // split() with one capture group: odd parts are the matches
    return s.split(re).map(function (part, i) { return i % 2 ? '<mark>' + esc(part) + '</mark>' : esc(part); }).join('');
  }

  // Fades, the hint line and keyboard focus only when the list overflows its box.
  function shelf() {
    var over = !list.hidden && !list.hasAttribute('data-pager') && list.scrollHeight > list.clientHeight + 1;   // the lab's pager owns overflow
    var end = list.scrollTop + list.clientHeight >= list.scrollHeight - 2;
    list.classList.toggle('is-overflow', over);
    list.classList.toggle('is-scrolled', over && list.scrollTop > 2);
    list.classList.toggle('is-end', end);
    if (over) list.setAttribute('tabindex', '0'); else list.removeAttribute('tabindex');
    hint.hidden = !over;
    hint.classList.toggle('is-end', end);
  }

  function apply(now) {
    var q = input.value.trim().replace(/\s+/g, ' ');
    var words = q ? q.toLowerCase().split(' ') : [];
    var re = words.length ? new RegExp('(' + words.map(function (w) { return w.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'); }).join('|') + ')', 'gi') : null;
    var shown = 0;
    items.forEach(function (it) {
      var ok = (dept === 'all' || it.dept === dept) && words.every(function (w) { return it.hay.indexOf(w) !== -1; });
      it.el.hidden = !ok;
      if (!ok) return;
      shown++;
      if (!it.n || !it.x) return;
      if (re) { it.n.innerHTML = mark(it.name, re); it.x.innerHTML = mark(it.desc, re); }
      else { it.n.textContent = it.name; it.x.textContent = it.desc; }
    });
    var where = dept === 'all' ? '' : NAMES[dept] + ' ';
    clear.hidden = !q;
    list.hidden = shown === 0;
    empty.hidden = shown > 0;
    if (!shown) {
      emptyMsg.textContent = q ? 'No ' + where + 'agents match “' + q + '”.' : 'No ' + where + 'agents yet.';
      btnReset.hidden = !q;
      btnAll.hidden = dept === 'all';
    }
    list.scrollTop = 0;
    shelf();
    var msg = !q ? (dept === 'all' ? 'All ' + shown + ' agents' : shown + ' ' + where + (shown === 1 ? 'agent' : 'agents'))
      : shown === 0 ? 'No ' + where + 'agents match “' + q + '”'
      : shown + ' ' + where + (shown === 1 ? 'agent matches “' : 'agents match “') + q + '”';
    // Screen readers hear the count once typing pauses, not on every keystroke.
    clearTimeout(timer);
    timer = setTimeout(function () { status.textContent = msg; }, q && !now ? 300 : 0);
  }

  function select(d) {
    dept = NAMES.hasOwnProperty(d) ? d : 'all';
    filters.forEach(function (b) {
      var on = b.getAttribute('data-dept') === dept;
      b.setAttribute('aria-pressed', on ? 'true' : 'false');
    });
    apply(true);
  }
  function reset() { input.value = ''; apply(true); input.focus(); }

  filters.forEach(function (b) { b.addEventListener('click', function () { select(b.getAttribute('data-dept')); }); });
  // Department cards elsewhere on the page jump here with their department selected.
  document.querySelectorAll('a[data-tab]').forEach(function (a) {
    a.addEventListener('click', function () { input.value = ''; select(a.getAttribute('data-tab')); });
  });
  input.addEventListener('input', function () { apply(false); });
  input.addEventListener('keydown', function (ev) {
    if (ev.key === 'Escape' && input.value) { ev.preventDefault(); reset(); }
    else if (ev.key === 'Enter') { ev.preventDefault(); input.blur(); }   // closes the phone keyboard
  });
  clear.addEventListener('click', reset);
  btnReset.addEventListener('click', reset);
  btnAll.addEventListener('click', function () { select('all'); input.focus(); });
  list.addEventListener('scroll', shelf, { passive: true });
  window.addEventListener('resize', shelf);
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(shelf);
  apply(true);
})();

/* Blog search: instant filter over title, excerpt, category, date, author and topic.
   The list scrolls inside its own box; fades and the hint line show only when it overflows. */
(function () {
  var input = document.getElementById('blog-q');
  if (!input) return;
  function byId(id) { return document.getElementById(id); }
  var list = byId('blog-list'), clear = byId('blog-clear'), status = byId('blog-status');
  var empty = byId('blog-empty'), emptyQ = byId('blog-empty-q'), hint = byId('blog-hint');
  var TOTAL = list.children.length, timer = 0;
  var items = [].map.call(list.children, function (li) {
    var t = li.querySelector('.blog-title'), x = li.querySelector('.blog-excerpt');
    var hay = [t, x, li.querySelector('.blog-cat'), li.querySelector('time'), li.querySelector('.blog-foot')]
      .map(function (el) { return el.textContent; }).concat(li.getAttribute('data-topic') || '').join(' ').toLowerCase();
    return { li: li, t: t, x: x, title: t.textContent, excerpt: x.textContent, hay: hay };
  });

  function esc(s) { return s.replace(/[&<>"]/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]; }); }
  function mark(text, re) {   // split() with one capture group: odd parts are the matches
    return text.split(re).map(function (part, i) { return i % 2 ? '<mark>' + esc(part) + '</mark>' : esc(part); }).join('');
  }

  function shelf() {
    var over = !list.hasAttribute('data-pager') && list.scrollHeight > list.clientHeight + 1;   // the lab's pager owns overflow
    var end = list.scrollTop + list.clientHeight >= list.scrollHeight - 2;
    list.classList.toggle('is-overflow', over);
    list.classList.toggle('is-scrolled', over && list.scrollTop > 2);
    list.classList.toggle('is-end', end);
    if (over) list.setAttribute('tabindex', '0'); else list.removeAttribute('tabindex');
    hint.hidden = !over;
    hint.classList.toggle('is-end', end);
  }

  function apply() {
    var q = input.value.trim().replace(/\s+/g, ' ');
    var words = q ? q.toLowerCase().split(' ') : [];
    var re = words.length ? new RegExp('(' + words.map(function (w) { return w.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'); }).join('|') + ')', 'gi') : null;
    var shown = 0;
    items.forEach(function (it) {
      var ok = words.every(function (w) { return it.hay.indexOf(w) !== -1; });
      it.li.hidden = !ok;
      if (!ok) return;
      shown++;
      if (re) { it.t.innerHTML = mark(it.title, re); it.x.innerHTML = mark(it.excerpt, re); }
      else { it.t.textContent = it.title; it.x.textContent = it.excerpt; }
    });
    clear.hidden = !q;
    list.hidden = shown === 0;
    empty.hidden = shown > 0;
    emptyQ.textContent = q;
    list.scrollTop = 0;
    shelf();
    // Screen readers hear the count once typing pauses, not on every keystroke.
    clearTimeout(timer);
    timer = setTimeout(function () {
      status.textContent = !q ? 'All ' + TOTAL + ' articles'
        : shown === 0 ? 'No articles match “' + q + '”'
        : shown + (shown === 1 ? ' article matches “' : ' articles match “') + q + '”';
    }, q ? 300 : 0);
  }

  function reset() { input.value = ''; apply(); input.focus(); }
  input.addEventListener('input', apply);
  input.addEventListener('keydown', function (ev) {
    if (ev.key === 'Escape' && input.value) { ev.preventDefault(); reset(); }
    else if (ev.key === 'Enter') { ev.preventDefault(); input.blur(); }   // closes the phone keyboard
  });
  clear.addEventListener('click', reset);
  byId('blog-reset').addEventListener('click', reset);
  list.addEventListener('scroll', shelf, { passive: true });
  window.addEventListener('resize', shelf);
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(shelf);
  shelf();
})();

/* Shelves, off-screen pausing and the scroll progress line. */
(function () {
  var doc = document.documentElement;
  var reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  var hasIO = 'IntersectionObserver' in window;
  function $(sel) { return document.querySelector(sel); }

  // Shelves: a few rows show, the rest arrive on request, and the page keeps the wheel.
  function shelf(list, opts) {
    if (!list) return;
    var PEEK = 72, rows = 0, raf = 0;
    var row = document.createElement('div'), btn = document.createElement('button');
    row.className = 'pager';
    row.hidden = true;
    btn.type = 'button';
    btn.className = 'pager-btn';
    btn.setAttribute('aria-controls', list.id);
    row.appendChild(btn);
    list.parentNode.insertBefore(row, list.nextSibling);

    function shown() { return [].filter.call(list.children, function (k) { return !k.hidden; }); }
    function cols() { return Math.max(1, getComputedStyle(list).gridTemplateColumns.split(' ').length); }
    function firstRows(c) { return Math.max(opts.first, Math.ceil(opts.min / c)); }
    function stepRows(c) { return Math.max(opts.step, Math.ceil(opts.min / c)); }
    function layout() {
      raf = 0;
      var kids = shown(), c = list.hidden ? 1 : cols(), total = kids.length;
      if (!rows) rows = firstRows(c);
      var limit = rows * c;
      if (list.hidden || total <= firstRows(c) * c) {
        list.style.maxHeight = '';
        list.setAttribute('data-pager', 'all');
        row.hidden = true;
        return;
      }
      row.hidden = false;
      if (limit >= total) {
        list.style.maxHeight = '';
        list.setAttribute('data-pager', 'all');
        btn.textContent = 'Show fewer ' + opts.many;
        btn.setAttribute('aria-expanded', 'true');
      } else {
        list.style.maxHeight = (kids[limit].offsetTop + PEEK) + 'px';
        list.setAttribute('data-pager', 'more');
        var n = Math.min(stepRows(c) * c, total - limit);
        btn.textContent = 'Show ' + n + ' more ' + (n === 1 ? opts.one : opts.many);
        btn.setAttribute('aria-expanded', 'false');
      }
    }
    function later() { if (!raf) raf = requestAnimationFrame(layout); }

    btn.addEventListener('click', function () {
      var c = cols();
      if (list.getAttribute('data-pager') === 'all') {   // fold back up, keeping the button under the pointer
        var before = btn.getBoundingClientRect().top;
        rows = firstRows(c);
        layout();
        window.scrollTo(0, window.pageYOffset + btn.getBoundingClientRect().top - before);
      } else {
        rows += stepRows(c);
        layout();
      }
    });
    // Tabbing into a card that is still folded away opens the shelf down to it.
    list.addEventListener('focusin', function (e) {
      if (list.getAttribute('data-pager') !== 'more') return;
      var i = shown().indexOf(e.target.closest('#' + list.id + ' > *'));
      if (i >= rows * cols()) { rows = Math.floor(i / cols()) + 1; layout(); }
    });
    // Search and department filters hide and show cards: start the shelf over.
    new MutationObserver(function () { rows = 0; later(); })
      .observe(list, { attributes: true, attributeFilter: ['hidden'], subtree: true });
    var lastCols = 0;
    window.addEventListener('resize', function () {
      var c = cols();
      if (c !== lastCols) { lastCols = c; rows = 0; }
      later();
    });
    if (document.fonts && document.fonts.ready) document.fonts.ready.then(later);
    lastCols = cols();
    layout();
  }
  shelf($('#cat-list'), { first: 3, step: 3, min: 8, one: 'agent', many: 'agents' });
  shelf($('#blog-list'), { first: 3, step: 3, min: 6, one: 'article', many: 'articles' });

  // Loops pause while off screen: the two demos' ambient motion.
  if (hasIO) {
    var offscreen = new IntersectionObserver(function (entries) {
      entries.forEach(function (en) {
        if (en.isIntersecting) en.target.removeAttribute('data-offscreen');
        else en.target.setAttribute('data-offscreen', '');
      });
    }, { rootMargin: '120px 0px' });
    ['#ws', '#rt'].forEach(function (sel) { var el = $(sel); if (el) offscreen.observe(el); });
  }

  // Scroll progress under the fixed bar, where CSS scroll timelines are not supported.
  var ink = $('.az-scroll-ink');
  if (ink && !reduced && !(window.CSS && CSS.supports && CSS.supports('animation-timeline: scroll()'))) {
    var ticking = false;
    var paint = function () {
      ticking = false;
      var max = doc.scrollHeight - window.innerHeight;
      ink.style.transform = 'scaleX(' + (max > 0 ? Math.min(1, window.pageYOffset / max) : 0).toFixed(4) + ')';
    };
    window.addEventListener('scroll', function () { if (!ticking) { ticking = true; requestAnimationFrame(paint); } }, { passive: true });
    paint();
  }
})();
