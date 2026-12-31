(function () {
  function revealFocusedField() {
    var el = document.activeElement;
    if (!el || !/^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName)) return;
    var vv = window.visualViewport;
    var visibleBottom = vv ? vv.height : window.innerHeight;
    var rect = el.getBoundingClientRect();
    var margin = 16;
    if (rect.bottom > visibleBottom - margin) {
      window.scrollBy(0, rect.bottom - visibleBottom + margin);
    } else if (rect.top < margin) {
      window.scrollBy(0, rect.top - margin);
    }
  }
  document.addEventListener("focusin", function () {
    window.setTimeout(revealFocusedField, 50);
  });
  if (window.visualViewport && window.visualViewport.addEventListener) {
    window.visualViewport.addEventListener("resize", function () {
      window.setTimeout(revealFocusedField, 50);
    });
  }
})();

(function () {
  function openHashTarget() {
    var id = window.location.hash
      ? decodeURIComponent(window.location.hash.slice(1))
      : "";
    if (!id) return;
    var el = document.getElementById(id);
    if (!el) return;
    var holder =
      el.tagName === "DETAILS" ? el : el.closest ? el.closest("details") : null;
    if (holder && !holder.open) {
      holder.open = true;
    }
    if (el.scrollIntoView) {
      el.scrollIntoView();
    }
  }
  window.addEventListener("hashchange", openHashTarget);
  document.addEventListener("click", function (event) {
    var link =
      event.target && event.target.closest
        ? event.target.closest('a[href*="#"]')
        : null;
    if (link) {
      window.setTimeout(openHashTarget, 0);
    }
  });
  document.addEventListener("DOMContentLoaded", function () {
    if (window.htmx && window.htmx.config) {
      window.htmx.config.defaultSettleDelay = 280;
    }
    openHashTarget();
  });
})();

/*
 * 错误片段（非 2xx）默认会被 htmx 忽略，不替换目标区域；
 * 社交检索等表单在失败时仍希望展示角色错误提示，故带专用响应头时允许交换。
 */
document.addEventListener("htmx:beforeSwap", function (event) {
  var xhr = event.detail && event.detail.xhr;
  var marker =
    xhr && xhr.getResponseHeader
      ? xhr.getResponseHeader("X-HTMX-Error-Fragment")
      : null;
  if (marker === "1") {
    event.detail.shouldSwap = true;
    event.detail.isError = false;
  }
});
