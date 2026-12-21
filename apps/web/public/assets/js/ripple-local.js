/* Local form handling, badge removal, and media helpers for offline/local hosting */
(function () {
  function removeWebflowBadge() {
    document.querySelectorAll('a.w-webflow-badge, .w-webflow-badge').forEach(function (el) {
      el.remove();
    });
  }

  function handleForms() {
    document.querySelectorAll('.w-form form').forEach(function (form) {
      if (form.dataset.rippleLocalBound) return;
      form.dataset.rippleLocalBound = 'true';

      form.addEventListener('submit', function (e) {
        e.preventDefault();
        e.stopImmediatePropagation();

        if (typeof form.reportValidity === 'function' && !form.reportValidity()) {
          return false;
        }

        var wrapper = form.closest('.w-form');
        var doneEl = wrapper ? wrapper.querySelector('.w-form-done') : null;
        var failEl = wrapper ? wrapper.querySelector('.w-form-fail') : null;

        if (failEl) failEl.style.display = 'none';
        form.style.display = 'none';
        if (doneEl) {
          doneEl.style.display = 'block';
        }
        return false;
      }, true);
    });

    // Password page demo handler (/401)
    var pwForm = document.querySelector('form.w-password-page');
    if (pwForm && !pwForm.dataset.rippleLocalBound) {
      pwForm.dataset.rippleLocalBound = 'true';
      pwForm.addEventListener('submit', function (e) {
        e.preventDefault();
        e.stopImmediatePropagation();
        var failEl = pwForm.querySelector('.w-password-page.w-form-fail');
        var input = pwForm.querySelector('input[type="password"]');
        if (input && input.value.trim().length > 0) {
          window.location.href = '../index.html';
        } else if (failEl) {
          failEl.style.display = 'block';
        }
      }, true);
    }
  }

  function ensureBackgroundVideos() {
    document.querySelectorAll('video[autoplay]').forEach(function (video) {
      video.muted = true;
      video.playsInline = true;
      var p = video.play();
      if (p && typeof p.catch === 'function') {
        p.catch(function () {});
      }
    });
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', function () {
      removeWebflowBadge();
      handleForms();
      ensureBackgroundVideos();
    });
  } else {
    removeWebflowBadge();
    handleForms();
    ensureBackgroundVideos();
  }

  // Watch for Webflow badge injection
  var obs = new MutationObserver(function () {
    removeWebflowBadge();
  });
  obs.observe(document.documentElement, { childList: true, subtree: true });
})();
