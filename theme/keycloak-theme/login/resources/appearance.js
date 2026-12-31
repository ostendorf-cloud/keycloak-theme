// SPDX-License-Identifier: Apache-2.0
(() => {
  const root = document.documentElement;
  const modes = ["system", "light", "dark"];
  let mode = "system";
  try {
    const saved = localStorage.getItem("appearance");
    if (modes.includes(saved)) mode = saved;
  } catch {}
  root.dataset.mode = mode;
  document.addEventListener("DOMContentLoaded", () => {
    const button = document.querySelector("#appearance");
    const label = button.getAttribute("aria-label");
    function describe() {
      button.title = label + " · " + button.dataset[mode];
      button.setAttribute("aria-label", button.title);
    }
    describe();
    button.addEventListener("click", () => {
      mode = modes[(modes.indexOf(mode) + 1) % modes.length];
      root.dataset.mode = mode;
      describe();
      try {
        if (mode === "system") localStorage.removeItem("appearance");
        else localStorage.setItem("appearance", mode);
      } catch {}
    });
  });
})();
