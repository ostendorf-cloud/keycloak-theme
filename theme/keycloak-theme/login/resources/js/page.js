// SPDX-License-Identifier: Apache-2.0
import { startSessionPolling, checkAuthSession } from "./authChecker.js";

const { poll, session } = document.body.dataset;
startSessionPolling(poll);
if (session) checkAuthSession(session);
document.querySelector("#language")?.addEventListener("change", event => {
  location.assign(event.target.value);
});
document.addEventListener("click", event => {
  const link = event.target.closest("[data-once-link]");
  if (!link) return;
  if (link.hasAttribute("aria-disabled")) event.preventDefault();
  link.setAttribute("aria-disabled", "true");
});
document.addEventListener("submit", event => {
  const button = event.submitter;
  if (button && ["login", "confirmLogout"].includes(button.name)) button.disabled = true;
});

// Replace the submitted action with its resumable GET URL, without the one-time code.
if (new URL(location.href).searchParams.has("session_code")) {
  const action = document.querySelector("main form[method=post][action]");
  const resume = new URL(action?.action || location.href);
  if (resume.origin === location.origin && resume.pathname.includes("/login-actions/")) {
    resume.searchParams.delete("session_code");
    history.replaceState({}, "", resume);
  }
}

const config = document.querySelector("#credential");
if (config) {
  const input = { ...config.dataset };
  input.createTimeout = Number(input.createTimeout);
  input.isUserIdentified = input.isUserIdentified === "true";
  if (input.flow === "webauthn-register") {
    const { registerByWebAuthn } = await import("./webauthnRegister.js");
    input.signatureAlgorithms = input.signatureAlgorithms.split(",").filter(Boolean).map(Number);
    document.querySelector("#registerWebAuthn").addEventListener("click",
      () => registerByWebAuthn(input), { once: true });
  } else {
    const { authenticateByWebAuthn } = await import("./webauthnAuthenticate.js");
    document.querySelector("#authenticateWebAuthnButton")?.addEventListener("click",
      () => authenticateByWebAuthn(input), { once: true });
    if (input.flow !== "webauthn-authenticate") {
      const { initAuthenticate } = await import("./passkeysConditionalAuth.js");
      initAuthenticate(input, available => {
        if (input.flow === "login-passkeys-conditional-authenticate") {
          document.querySelector(available ? "#kc-form-login" : "#kc-form-passkey-button").hidden = false;
        }
      });
    }
  }
}
