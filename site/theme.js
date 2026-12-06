(function () {
  const STORAGE_KEY = "hirosaki-gikai-theme";
  const VALID = ["light", "dark", "system"];

  function readStoredTheme() {
    try {
      const value = localStorage.getItem(STORAGE_KEY);
      if (VALID.includes(value)) return value;
    } catch (_) {
      // Ignore storage errors (e.g. private browsing restrictions)
    }
    return "system";
  }

  function applyTheme(choice) {
    const next = VALID.includes(choice) ? choice : "system";
    document.documentElement.setAttribute("data-theme", next);
    document.querySelectorAll(".theme-switch button[data-theme-choice]").forEach((btn) => {
      const pressed = btn.getAttribute("data-theme-choice") === next;
      btn.setAttribute("aria-pressed", String(pressed));
    });
  }

  function storeTheme(choice) {
    try {
      localStorage.setItem(STORAGE_KEY, choice);
    } catch (_) {
      // Ignore storage errors
    }
  }

  function initThemeSwitch() {
    applyTheme(readStoredTheme());
    document.querySelectorAll(".theme-switch button[data-theme-choice]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const choice = btn.getAttribute("data-theme-choice");
        if (!VALID.includes(choice)) return;
        storeTheme(choice);
        applyTheme(choice);
      });
    });

    window.addEventListener("storage", (event) => {
      if (event.key === STORAGE_KEY) {
        applyTheme(readStoredTheme());
      }
    });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initThemeSwitch);
  } else {
    initThemeSwitch();
  }
})();
