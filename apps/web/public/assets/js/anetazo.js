/* Anetazo home page behaviour: scroll reveals and hero video handling.
   Everything degrades to fully visible, static content if this file fails
   or motion is reduced. */
(function () {
  'use strict';

  var root = document.documentElement;
  var reduceMotion = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  window.__azReady = true;

  function ready(fn) {
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', fn);
    else fn();
  }

  /* ---------- Reveal on scroll ---------- */
  function initReveals() {
    var items = [].slice.call(document.querySelectorAll('.az-reveal'));
    if (!items.length) return;
    if (reduceMotion || !('IntersectionObserver' in window)) {
      items.forEach(function (el) { el.classList.add('is-in'); });
      return;
    }
    var io = new IntersectionObserver(function (entries) {
      entries.forEach(function (entry) {
        if (entry.isIntersecting) {
          entry.target.classList.add('is-in');
          io.unobserve(entry.target);
        }
      });
    }, { rootMargin: '0px 0px -8% 0px', threshold: 0.08 });
    items.forEach(function (el) { io.observe(el); });
  }

  /* ---------- Hero video ----------
     Desktop and mobile each have their own montage. Only the one whose
     wrapper is displayed gets a src, so phones never download the desktop
     file. Without JS (or with reduced motion) the poster frame shows. */
  function initHeroVideo() {
    var videos = [].slice.call(document.querySelectorAll('.az-hero-video'));
    if (!videos.length) return;
    var hero = document.querySelector('.az-hero');
    var heroVisible = true;

    function isShown(v) {
      var wrap = v.parentElement;
      return !!wrap && window.getComputedStyle(wrap).display !== 'none';
    }
    function play(v) {
      var p = v.play();
      if (p && typeof p.catch === 'function') p.catch(function () {});
    }
    function sync() {
      videos.forEach(function (v) {
        v.muted = true;
        v.playsInline = true;
        if (reduceMotion) { v.removeAttribute('autoplay'); v.pause(); return; }
        if (isShown(v)) {
          if (!v.getAttribute('src') && v.getAttribute('data-src')) {
            v.setAttribute('src', v.getAttribute('data-src'));
            v.load();
          }
          if (heroVisible) play(v); else v.pause();
        } else if (!v.paused) {
          v.pause();
        }
      });
    }

    var resizeTimer;
    window.addEventListener('resize', function () {
      clearTimeout(resizeTimer);
      resizeTimer = setTimeout(sync, 200);
    });
    if (hero && 'IntersectionObserver' in window) {
      new IntersectionObserver(function (entries) {
        heroVisible = entries[0].isIntersecting;
        sync();
      }, { threshold: 0 }).observe(hero);
    }
    sync();
  }

  /* ---------- Fail-safe for the Ripple (Webflow) scroll animations ----------
     Ripple elements start at opacity 0 and are revealed by Webflow IX2. If IX2
     never initialises, show them instead of leaving the page blank. */
  function revealNow(el) {
    el.style.transition = 'opacity .8s cubic-bezier(.23,1,.32,1), transform .8s cubic-bezier(.23,1,.32,1)';
    el.style.opacity = '1';
    el.style.transform = 'none';
  }
  function initIxFailsafe() {
    var hiddenSel = '[style*="opacity:0"], [style*="opacity: 0"]';
    // Collect now: this script runs at the end of <body>, before Webflow IX2
    // initialises on DOM ready and rewrites the inline styles.
    var initiallyHidden = [].slice.call(document.querySelectorAll(hiddenSel));
    // 1) IX2 never started: show everything.
    window.addEventListener('load', function () {
      setTimeout(function () {
        if (root.classList.contains('w-mod-ix')) return;
        initiallyHidden.forEach(revealNow);
      }, 2500);
    });
    // 2) IX2 runs but missed a trigger (fast flick or anchor jump past a short
    //    element): once an element has been on screen for a moment and is
    //    still invisible, reveal it.
    if (!('IntersectionObserver' in window)) return;
    var timers = new WeakMap();
    var io = new IntersectionObserver(function (entries) {
      entries.forEach(function (entry) {
        var el = entry.target;
        if (entry.isIntersecting) {
          if (timers.has(el)) return;
          timers.set(el, setTimeout(function () {
            if (parseFloat(window.getComputedStyle(el).opacity) < 0.05) revealNow(el);
            io.unobserve(el);
          }, 1400));
        } else if (timers.has(el)) {
          clearTimeout(timers.get(el));
          timers.delete(el);
        }
      });
    }, { threshold: 0.01 });
    initiallyHidden.forEach(function (el) { io.observe(el); });
  }

  /* ---------- Footer year ---------- */
  function initYear() {
    var y = document.querySelector('[data-az-year]');
    if (y) y.textContent = String(new Date().getFullYear());
  }

  ready(function () {
    initReveals();
    initHeroVideo();
    initYear();
  });
  initIxFailsafe();
})();
