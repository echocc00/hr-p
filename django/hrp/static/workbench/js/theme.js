(function () {
  var KEY = "hrp-theme";
  var root = document.documentElement;
  var options = document.querySelectorAll("[data-theme-option]");

  function isMode(value) {
    return value === "light" || value === "dark";
  }

  function storedMode() {
    try {
      var value = window.localStorage.getItem(KEY);
      return isMode(value) ? value : "auto";
    } catch (error) {
      return "auto";
    }
  }

  function apply(mode) {
    if (isMode(mode)) {
      root.dataset.theme = mode;
    } else {
      delete root.dataset.theme;
    }
    for (var i = 0; i < options.length; i += 1) {
      var active = options[i].getAttribute("data-theme-option") === mode;
      options[i].setAttribute("aria-pressed", active ? "true" : "false");
    }
  }

  function select(mode) {
    try {
      if (mode === "auto") {
        window.localStorage.removeItem(KEY);
      } else {
        window.localStorage.setItem(KEY, mode);
      }
    } catch (error) {
      /* 存储不可用时只影响本次会话 */
    }
    apply(mode);
  }

  for (var i = 0; i < options.length; i += 1) {
    options[i].addEventListener("click", function () {
      select(this.getAttribute("data-theme-option") || "auto");
    });
  }

  apply(storedMode());

  window.addEventListener("storage", function (event) {
    if (event.key === KEY || event.key === null) {
      apply(storedMode());
    }
  });
})();
