// Native buttons activate the theme's existing checkbox state on every input method.
(() => {
  // Code actions are controls, not page navigation landmarks.
  window.document$?.subscribe(() => {
    document.querySelectorAll("nav.md-code__nav").forEach((nav) => nav.setAttribute("role", "presentation"));
    // The theme labels the breadcrumbs "Navigation", the same as the main navigation.
    document.querySelector("nav.md-path")?.setAttribute("aria-label", "Breadcrumb");
    markScrollingTables();
  });

  // The coverage page and the docs share one theme choice, under the coverage page's key; the
  // palette inputs run in the same System, Light, Dark order as its modes.
  const themeKey = "codemeta-drift-theme";
  const modes = ["system", "light", "dark"];
  const palettes = [...document.querySelectorAll('input[name="__palette"]')];
  const store = (mode) => {
    try {
      localStorage.setItem(themeKey, mode);
    } catch {
      // The docs keep their own choice when browser storage is blocked.
    }
  };
  palettes.forEach((input, i) => input.addEventListener("change", () => store(modes[i])));
  // The theme names each radio for the next mode, so the checked one would announce the mode it is not.
  // Each radio is named for its own mode; the visible buttons keep their "Switch to" titles.
  const names = ["System theme", "Light theme", "Dark theme"];
  palettes.forEach((input, i) => input.setAttribute("aria-label", names[i]));
  palettes[0]?.form?.setAttribute("role", "radiogroup");
  palettes[0]?.form?.setAttribute("aria-label", "Colour theme");
  let shared = -1;
  let own = 0;
  try {
    shared = modes.indexOf(localStorage.getItem(themeKey));
    // The theme's own record; the inputs are not checked from it yet when this runs.
    own = window.__md_get?.("__palette")?.index ?? 0;
  } catch {
    // As above.
  }
  if (shared < 0) store(modes[own] ?? modes[0]);
  else if (shared !== own) palettes[shared]?.click();

  // A table wider than the page scrolls; keyboard users can only scroll a focusable region.
  function markScrollingTables() {
    let number = 0;
    document.querySelectorAll(".md-typeset__scrollwrap").forEach((wrap) => {
      if (wrap.scrollWidth > wrap.clientWidth) {
        wrap.tabIndex = 0;
        wrap.setAttribute("role", "region");
        wrap.setAttribute("aria-label", `Table ${++number}, scrolls sideways`);
      } else {
        wrap.removeAttribute("tabindex");
        wrap.removeAttribute("role");
        wrap.removeAttribute("aria-label");
      }
    });
  }
  window.addEventListener("resize", markScrollingTables);

  function toggleButton(id) {
    const label = document.querySelector(`.md-header label[for="${id}"]`);
    if (!label) return null;
    const button = document.createElement("button");
    button.type = "button";
    button.className = label.className;
    button.dataset.docsToggle = id;
    button.append(...label.childNodes);
    button.addEventListener("click", () => document.getElementById(id).click());
    label.replaceWith(button);
    return button;
  }

  const menu = toggleButton("__drawer");
  const search = toggleButton("__search");
  search?.setAttribute("aria-haspopup", "dialog");
  const drawer = document.querySelector("#__drawer");
  const sidebar = document.querySelector(".md-sidebar--primary");
  if (!menu || !sidebar) return;
  sidebar.id = "docs-navigation";
  menu.setAttribute("aria-controls", sidebar.id);

  function syncDrawer() {
    menu.setAttribute("aria-expanded", String(drawer.checked));
    if (drawer.checked) {
      sidebar.querySelector("a[href]")?.focus();
    } else if (sidebar.contains(document.activeElement)) {
      menu.focus();
    }
  }
  drawer.addEventListener("change", syncDrawer);
  syncDrawer();
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && drawer.checked && !document.querySelector("#__search")?.checked) {
      drawer.click();
      menu.focus();
    }
  });
})();
