(function () {
  try {
    var theme = window.localStorage.getItem("hrp-theme");
    if (theme === "light" || theme === "dark") {
      document.documentElement.dataset.theme = theme;
    }
  } catch (error) {
    /* localStorage 不可用时保持跟随系统 */
  }
})();
