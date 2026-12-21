/* Booking dialog for the home page (index.html) and the Anetazo AI page (ai.html).
   Styles: assets/css/anetazo-booking.css. Markup: <dialog id="bk"> near the end of each page.
   Any element with data-book="Demo" | "Consultation" | "Custom build" opens it. */
/* Booking: every [data-book] button (Book a Demo, Book a Consultation, Build Custom Agent) opens the dialog.
   Step 1 books a 30-minute slot and collects the email(s) for the Google Meet link: POSTed with stage=booking.
   Step 2 asks about the business (optional, skippable): POSTed with stage=details and the same slot + emails.
   Both are emailed to the team through Web3Forms (https://web3forms.com), straight from the visitor's browser.
   The team replies with the Google Meet link. BOOK_KEY is the Web3Forms access key for the receiving inbox;
   it is public by design. While it is empty the dialog runs in DEMO MODE: it shows the confirmation but sends nothing.
   SLOTS is a fixed daily schedule in India time (IST), not live calendar availability; visitors see it in their time zone. */
(function () {
  var BOOK_ENDPOINT = 'https://api.web3forms.com/submit';
  var BOOK_KEY = '';   // Web3Forms access key for contact@anetazo.com
  var OPEN_DAYS = [0, 1, 2, 3, 4, 5, 6];   // IST weekdays that take calls, 0 = Sunday. All days, as in the design.
  var SLOTS = ['09:00', '09:30', '10:00', '10:30', '11:00', '11:30', '13:00', '14:30', '17:30', '19:00'];   // IST start times
  var SLOT_MIN = 30, LEAD_MIN = 60, MAX_GUESTS = 5;    // same-day slots need an hour's notice
  var ZONES = [
    { tz: 'Asia/Kolkata', place: 'India', abbr: { 330: 'IST' } },
    { tz: 'America/New_York', place: 'US East', abbr: { '-300': 'EST', '-240': 'EDT' } },
    { tz: 'America/Los_Angeles', place: 'US West', abbr: { '-480': 'PST', '-420': 'PDT' } },
    { tz: 'Europe/London', place: 'UK', abbr: { 0: 'GMT', 60: 'BST' } },
    { tz: 'Asia/Dubai', place: 'UAE', abbr: { 240: 'GST' } },
    { tz: 'Asia/Riyadh', place: 'Saudi Arabia', abbr: { 180: 'AST' } },
    { tz: 'Asia/Singapore', place: 'Singapore', abbr: { 480: 'SGT' } },
    { tz: 'Australia/Sydney', place: 'Sydney', abbr: { 600: 'AEST', 660: 'AEDT' } }
  ];
  var KIND = {
    'Demo': { sub: '30-min live Anetazo AI agent walkthrough', badge: '30 min Demo' },
    'Consultation': { sub: '30-min consultation with our team', badge: '30 min Call' },
    'Custom build': { sub: '30-min call to plan your custom agent', badge: '30 min Call' }
  };
  var PARTS = [   // slots group by the visitor's local hour
    { name: 'Early morning', icon: 'dark_mode', to: 5 },
    { name: 'Morning', icon: 'wb_twilight', to: 12 },
    { name: 'Afternoon', icon: 'light_mode', to: 17 },
    { name: 'Evening', icon: 'bedtime', to: 21 },
    { name: 'Night', icon: 'nights_stay', to: 24 }
  ];

  var dlg = document.getElementById('bk');
  if (!dlg || typeof dlg.showModal !== 'function') return;
  function byId(id) { return document.getElementById(id); }
  var form = byId('book-form'), tzSel = byId('bk-tz'), daysBox = byId('bk-days'), timesBox = byId('bk-times');
  var steps = [byId('bk-s1'), byId('bk-s2'), byId('bk-s3')];
  var title = byId('bk-title'), sub = byId('bk-sub'), badge = byId('bk-badge'), tzWrap = byId('bk-tz-wrap'), xIco = byId('bk-x-ico');
  var emailBox = byId('bk-emails'), chips = byId('bk-chips'), emailIn = byId('bk-email-in'), emailErr = byId('bk-email-err'), emailStatus = byId('bk-email-status');
  var slotErr = byId('bk-slot-err'), banner = byId('bk-error'), banner2 = byId('bk-error2'), more = byId('bk-more');
  var btnProceed = byId('bk-proceed'), proceedLabel = byId('bk-proceed-label'), btnSkip = byId('bk-skip'), btnSubmit = byId('bk-submit'), submitLabel = byId('bk-submit-label'), btnDone = byId('bk-done');
  var PROCEED_HTML = proceedLabel.innerHTML;
  var MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  var EMAIL = /^[^\s@,;<>]+@[^\s@,;<>]+\.[^\s@,;<>]{2,}$/;
  var RULES = [
    { id: 'bk-name', ok: function (v) { return v.length >= 2; }, msg: 'Enter your name.' },
    { id: 'bk-company', ok: function (v) { return v.length >= 2; }, msg: 'Enter your company.' },
    { id: 'bk-phone', ok: function (v) { return !v || /^\+?[\d\s()-]{7,}$/.test(v); }, msg: 'Enter a valid phone number, or leave it blank.' }
  ];
  var wide = window.matchMedia('(min-width: 640px)');
  var days = [], guests = [], step = 1, attempted = false, booked = false, opener = null;

  function pad(n) { return (n < 10 ? '0' : '') + n; }
  function hm(h, mi) { return (h % 12 || 12) + ':' + pad(mi) + ' ' + (h < 12 ? 'AM' : 'PM'); }
  function utc(off) { var a = Math.abs(off); return 'UTC' + (off < 0 ? '-' : '+') + pad(Math.floor(a / 60)) + ':' + pad(a % 60); }

  // ---- time zones
  var fmts = {};
  function partsIn(tz, ms) {
    var f = fmts[tz] || (fmts[tz] = new Intl.DateTimeFormat('en-US', { timeZone: tz, year: 'numeric', month: 'numeric', day: 'numeric', hour: 'numeric', minute: 'numeric', weekday: 'short', hourCycle: 'h23' }));
    var p = {};
    f.formatToParts(new Date(ms)).forEach(function (x) { p[x.type] = x.value; });
    return { y: +p.year, m: +p.month, d: +p.day, h: +p.hour % 24, mi: +p.minute, wd: p.weekday };
  }
  function offsetMin(tz, ms) {
    ms = Math.floor(ms / 60000) * 60000;
    var p = partsIn(tz, ms);
    return Math.round((Date.UTC(p.y, p.m - 1, p.d, p.h, p.mi) - ms) / 60000);
  }
  function zoneOf(tz) { return ZONES.filter(function (z) { return z.tz === tz; })[0]; }
  function abbrAt(tz, ms) { var off = offsetMin(tz, ms), z = zoneOf(tz); return (z && z.abbr[off]) || utc(off); }

  function buildZones() {
    var now = Date.now(), local = '';
    try { local = Intl.DateTimeFormat().resolvedOptions().timeZone || ''; } catch (e) {}
    if (local === 'Asia/Calcutta') local = 'Asia/Kolkata';
    var list = ZONES.slice();
    if (local && !zoneOf(local)) list.unshift({ tz: local, place: local.split('/').pop().replace(/_/g, ' '), local: true });
    list.forEach(function (z) {
      var off;
      try { off = offsetMin(z.tz, now); } catch (e) { return; }   // browser without this zone: skip it
      var name = z.local ? 'Your time' : (z.abbr[off] || utc(off));
      tzSel.add(new Option(name + ' (' + utc(off) + ') · ' + z.place, z.tz));
    });
    tzSel.value = local && [].some.call(tzSel.options, function (o) { return o.value === local; }) ? local : 'Asia/Kolkata';
    tzSel.options[tzSel.selectedIndex].defaultSelected = true;   // form.reset() returns here
  }

  // ---- days and slots, in the chosen zone
  function key(p) { return p.y + '-' + pad(p.m) + '-' + pad(p.d); }
  function buildDays(tz, want) {
    var now = Date.now(), cut = now + LEAD_MIN * 60000, ist = partsIn('Asia/Kolkata', now), todayKey = key(partsIn(tz, now));
    var out = [], byKey = {};
    for (var i = 0; i < 31 && out.length <= want; i++) {
      var base = Date.UTC(ist.y, ist.m - 1, ist.d + i), isoDay = new Date(base).toISOString().slice(0, 10);
      if (OPEN_DAYS.indexOf(new Date(base).getUTCDay()) === -1) continue;
      SLOTS.forEach(function (s) {
        var t = base + (+s.slice(0, 2) * 60 + +s.slice(3, 5) - 330) * 60000;   // IST is UTC+05:30 all year
        if (t < cut) return;
        var p = partsIn(tz, t), k = key(p), e = partsIn(tz, t + SLOT_MIN * 60000);
        var day = byKey[k] || (byKey[k] = out[out.push({ key: k, wd: p.wd, d: p.d, mon: MONTHS[p.m - 1], today: k === todayKey, slots: [] }) - 1]);
        day.slots.push({ t: t, h: p.h, iso: isoDay + 'T' + s + ':00+05:30', label: hm(p.h, p.mi) + ' – ' + hm(e.h, e.mi) });
      });
    }
    return out.slice(0, want);   // slots run in time order, so every day kept is complete
  }

  function checked(name) { return form.querySelector('input[name="' + name + '"]:checked'); }
  function currentDay() {
    var r = checked('day');
    return days.filter(function (d) { return r && d.key === r.value; })[0] || days[0];
  }
  function chosen() {
    var r = checked('slot'), d = currentDay();
    var s = r && d && d.slots.filter(function (x) { return x.iso === r.value; })[0];
    return s ? { day: d, slot: s } : null;
  }
  function slotLabel() {
    var c = chosen();
    return c ? c.day.wd + ', ' + c.day.d + ' ' + c.day.mon + ' · ' + c.slot.label + ' ' + abbrAt(tzSel.value, c.slot.t) : '';
  }

  function renderDays(keepIso) {
    days = buildDays(tzSel.value, wide.matches ? 6 : 5);
    var pick = 0;
    days.forEach(function (d, k) { d.slots.forEach(function (s) { if (s.iso === keepIso) pick = k; }); });
    daysBox.innerHTML = days.map(function (d, k) {
      return '<label class="bk-day"><input type="radio" name="day" value="' + d.key + '" class="sr-only"' + (k === pick ? ' checked' : '') + '>'
        + '<span><small>' + (d.today ? 'Today' : d.wd) + '</small><b>' + d.d + ' ' + d.mon + '</b></span></label>';
    }).join('');
    renderTimes(keepIso, true);
  }
  function renderTimes(keepIso, quiet) {
    var d = currentDay(), html = '', from = 0;
    if (!d) { timesBox.innerHTML = '<p class="bk-none">No open times in the next few days. Please check back soon.</p>'; return; }
    PARTS.forEach(function (part) {
      var list = d.slots.filter(function (s) { return s.h >= from && s.h < part.to; });
      from = part.to;
      if (!list.length) return;
      html += '<fieldset class="bk-part"><legend><span class="material-symbols-outlined" aria-hidden="true">' + part.icon + '</span>' + part.name + '</legend><div class="bk-slots">'
        + list.map(function (s) {
            return '<label class="bk-slot"><input type="radio" name="slot" value="' + s.iso + '" class="sr-only"' + (s.iso === keepIso ? ' checked' : '') + '><span>' + s.label + '</span></label>';
          }).join('')
        + '</div></fieldset>';
    });
    timesBox.innerHTML = html;
    if (!quiet) { timesBox.classList.remove('is-new'); void timesBox.offsetWidth; timesBox.classList.add('is-new'); }
  }
  function keep() { var r = checked('slot'); return r ? r.value : ''; }
  daysBox.addEventListener('change', function () { renderTimes(''); });
  timesBox.addEventListener('change', function () { slotErr.hidden = true; });
  tzSel.addEventListener('change', function () { renderDays(keep()); });
  function onWide() { if (dlg.open && step === 1) renderDays(keep()); }
  if (wide.addEventListener) wide.addEventListener('change', onWide); else wide.addListener(onWide);

  // ---- Google Meet emails as chips
  function showEmailErr(msg) {
    emailErr.textContent = msg;
    emailErr.hidden = !msg;
    if (msg) { emailBox.setAttribute('data-invalid', ''); emailIn.setAttribute('aria-invalid', 'true'); }
    else { emailBox.removeAttribute('data-invalid'); emailIn.removeAttribute('aria-invalid'); }
  }
  function syncGuests() {
    byId('bk-emails-val').value = guests.join(', ');
    emailIn.placeholder = guests.length ? 'Add another guest…' : 'Add email for Google Meet link…';
  }
  function addChip(v) {
    var li = document.createElement('li'), span = document.createElement('span'), x = document.createElement('button');
    li.className = 'bk-chip';
    span.textContent = v;
    x.type = 'button';
    x.textContent = '×';
    x.setAttribute('aria-label', 'Remove ' + v);
    x.addEventListener('click', function () {
      guests = guests.filter(function (g) { return g !== v; });
      li.remove();
      syncGuests();
      emailStatus.textContent = 'Removed ' + v + '.';
      emailIn.focus();
    });
    li.appendChild(span);
    li.appendChild(x);
    chips.appendChild(li);
  }
  // Turn every finished address in `text` into a chip; anything not valid goes back into the box with a message.
  function commit(text, tail) {
    var bad = [], added = [], full = false;
    text.split(/[\s,;]+/).forEach(function (raw) {
      var v = raw.replace(/^<|>$/g, '');
      if (!v) return;
      if (!EMAIL.test(v)) { bad.push(v); return; }
      if (guests.some(function (g) { return g.toLowerCase() === v.toLowerCase(); })) return;
      if (guests.length >= MAX_GUESTS) { full = true; return; }
      guests.push(v); added.push(v); addChip(v);
    });
    emailIn.value = bad.concat(tail ? [tail] : []).join(' ');
    if (added.length) { syncGuests(); emailStatus.textContent = 'Added ' + added.join(', ') + '. ' + guests.length + (guests.length > 1 ? ' guests.' : ' guest.'); }
    showEmailErr(bad.length ? '“' + bad[0] + '” doesn’t look like an email. Use a format like you@company.com.'
      : full ? 'You can add up to ' + MAX_GUESTS + ' guests.' : '');
  }
  emailIn.addEventListener('keydown', function (e) {
    if (e.key === 'Enter') { e.preventDefault(); if (emailIn.value.trim()) commit(emailIn.value, ''); }
  });
  emailIn.addEventListener('input', function () {
    var v = emailIn.value;
    if (!/[\s,;]/.test(v)) { if (!emailErr.hidden && (!v || EMAIL.test(v))) showEmailErr(''); return; }   // fixed: clear the message early
    var tail = /[\s,;]$/.test(v) ? '' : v.split(/[\s,;]+/).pop();   // still typing the last one: leave it alone
    commit(v.slice(0, v.length - tail.length), tail);
  });
  emailIn.addEventListener('blur', function () { if (emailIn.value.trim()) commit(emailIn.value, ''); });
  emailBox.addEventListener('click', function (e) { if (e.target === emailBox || e.target.classList.contains('bk-emails-ico')) emailIn.focus(); });

  // ---- steps
  function go(n) {
    step = n;
    steps.forEach(function (s, k) { s.hidden = k !== n - 1; });
    title.textContent = n === 1 ? 'Select Slot' : n === 2 ? 'You’re booked' : 'All set';
    sub.hidden = badge.hidden = tzWrap.hidden = n !== 1;
    xIco.textContent = n === 1 ? 'arrow_back' : 'close';
    btnProceed.hidden = n !== 1;
    btnSkip.hidden = btnSubmit.hidden = n !== 2;
    btnDone.hidden = n !== 3;
    steps[n - 1].scrollTop = 0;
  }

  // One email per stage, with readable field names. Web3Forms lists the fields in the order they are added.
  function istLabel(iso) {
    try {
      return new Date(iso).toLocaleString('en-IN', { timeZone: 'Asia/Kolkata', weekday: 'short', day: 'numeric', month: 'short',
        hour: 'numeric', minute: '2-digit', hour12: true }) + ' IST';
    } catch (err) { return iso; }
  }
  function bookingData(stage) {
    var raw = new FormData(form), fd = new FormData();
    function val(name) { return String(raw.get(name) || '').trim(); }
    function add(label, value) { if (value) fd.append(label, value); }
    var kind = val('interest') || 'Demo', slot = val('slot'), name = val('name'), company = val('company');
    fd.append('access_key', BOOK_KEY);
    fd.append('subject', stage === 'booking'
      ? 'New ' + kind.toLowerCase() + ' booking: ' + val('slot_label')
      : 'Booking details from ' + (name || 'a visitor') + (company ? ', ' + company : '') + ': ' + val('slot_label'));
    fd.append('from_name', 'Anetazo AI website');
    if (guests[0]) fd.append('replyto', guests[0]);
    add('Stage', stage === 'booking' ? 'Slot booked (step 1 of 2)' : 'Details added (step 2 of 2)');
    add('Booking type', kind);
    add('Slot (visitor time)', val('slot_label'));
    add('Slot (India time)', slot ? istLabel(slot) : '');
    add('Visitor time zone', val('timezone'));
    add('Send Meet link to', guests.join(', '));
    if (stage === 'details') {
      add('Name', name);
      add('Company', company);
      add('What to automate', val('brief'));
      add('Building for', val('build_for'));
      add('Phone / WhatsApp', val('phone'));
      add('Systems to connect', raw.getAll('systems').join(', '));
    }
    add('Page', location.href.split('#')[0]);
    return fd;
  }
  function send(stage) {
    if (String(new FormData(form).get('company_website') || '').trim()) return Promise.resolve();   // spam trap filled: a bot
    if (!BOOK_KEY) {
      console.warn('[booking] DEMO MODE: BOOK_KEY is empty, so this ' + stage + ' request was not sent anywhere.');
      return Promise.resolve();
    }
    return fetch(BOOK_ENDPOINT, { method: 'POST', body: bookingData(stage), headers: { Accept: 'application/json' } })
      .then(function (res) {
        return res.json().catch(function () { return {}; }).then(function (json) {
          if (!res.ok || json.success === false) throw new Error(json.message || (json.body && json.body.message) || res.status);
        });
      });
  }

  function proceed() {
    if (btnProceed.disabled) return;
    banner.hidden = true;
    if (emailIn.value.trim()) commit(emailIn.value, '');
    var focusEl = null;
    if (!guests.length && emailErr.hidden) showEmailErr('Add the email where we should send the Google Meet link.');
    if (!emailErr.hidden) focusEl = emailIn;
    if (!checked('slot')) { slotErr.hidden = false; focusEl = focusEl || timesBox.querySelector('input'); }
    if (focusEl || !checked('slot')) { if (focusEl) focusEl.focus(); return; }
    byId('bk-slot-label').value = slotLabel();
    btnProceed.disabled = true;
    proceedLabel.textContent = 'Booking…';
    send('booking').then(function () {
      booked = true;
      byId('bk-booked-slot').textContent = slotLabel();
      byId('bk-booked-to').textContent = guests[0] + (guests.length > 1 ? ' and ' + (guests.length - 1) + ' more' : '');
      go(2);
      byId('bk-booked').focus();
    }, function () {
      banner.textContent = "We couldn't book this slot. Please check your connection and try again.";
      banner.hidden = false;
    }).then(function () { btnProceed.disabled = false; proceedLabel.innerHTML = PROCEED_HTML; });
  }
  btnProceed.addEventListener('click', proceed);

  function check(rule) {
    var input = byId(rule.id), err = byId(rule.id + '-err'), valid = rule.ok(input.value.trim());
    input.setAttribute('aria-invalid', valid ? 'false' : 'true');
    err.textContent = valid ? '' : rule.msg;
    err.hidden = valid;
    return valid;
  }
  RULES.forEach(function (rule) {
    byId(rule.id).addEventListener('input', function () { if (attempted) check(rule); });
  });

  function finish() {
    var first = byId('bk-name').value.trim().split(/\s+/)[0];
    byId('bk-done-title').textContent = 'Thanks, ' + first;
    byId('bk-done-slot').textContent = slotLabel();
    go(3);
    steps[2].focus();
  }

  form.addEventListener('submit', function (e) {
    e.preventDefault();
    if (step === 1) { proceed(); return; }   // Enter on a date or time
    if (step !== 2 || btnSubmit.disabled) return;
    attempted = true;
    banner2.hidden = true;
    var firstBad = null;
    RULES.forEach(function (rule) { if (!check(rule) && !firstBad) firstBad = rule.id; });
    if (firstBad) {
      var bad = byId(firstBad);
      if (bad.closest('details')) bad.closest('details').open = true;   // the phone field lives in "More details"
      bad.focus();
      return;
    }
    if (form.elements.company_website.value) { finish(); return; }   // spam trap tripped: pretend success
    btnSubmit.disabled = true;
    submitLabel.textContent = 'Sending…';
    send('details').then(finish, function () {
      banner2.textContent = "We couldn't send your details. Your slot is still booked; please try again.";
      banner2.hidden = false;
    }).then(function () { btnSubmit.disabled = false; submitLabel.textContent = 'Send details'; });
  });

  function reset() {
    form.reset();
    guests = [];
    chips.textContent = '';
    syncGuests();
    showEmailErr('');
    emailStatus.textContent = '';
    attempted = booked = false;
    RULES.forEach(function (rule) { byId(rule.id).removeAttribute('aria-invalid'); byId(rule.id + '-err').hidden = true; });
    slotErr.hidden = banner.hidden = banner2.hidden = true;
    more.open = false;
    renderDays('');
    go(1);
  }

  function open(interest) {
    var k = KIND[interest] ? interest : 'Demo';
    if (booked || step !== 1) reset(); else renderDays(keep());   // refresh: slots inside the next hour drop off
    byId('bk-interest').value = k;
    sub.textContent = KIND[k].sub;
    badge.textContent = KIND[k].badge;
    if (!dlg.open) dlg.showModal();
    document.documentElement.classList.add('bk-lock');
  }

  dlg.addEventListener('close', function () {
    document.documentElement.classList.remove('bk-lock');
    if (booked) reset();
    if (opener) opener.focus();
  });
  dlg.addEventListener('click', function (e) { if (e.target === dlg) dlg.close(); });   // click on the backdrop
  dlg.querySelectorAll('[data-bk-close]').forEach(function (b) { b.addEventListener('click', function () { dlg.close(); }); });

  buildZones();
  syncGuests();
  document.querySelectorAll('[data-book]').forEach(function (el) {
    el.addEventListener('click', function (e) {
      e.preventDefault();
      e.stopPropagation();   // Webflow would also scroll to the link's #book target
      var menuBtn = el.closest('.w-nav-menu') && document.querySelector('.w-nav-button.w--open');
      if (menuBtn && window.jQuery) window.jQuery(menuBtn).trigger('tap');   // close the phone menu first
      opener = el;
      open(el.getAttribute('data-book'));
    });
  });
})();
