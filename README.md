<div align="center">

<h1>
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset=".github/assets/wordmark-dark.svg">
    <img src=".github/assets/wordmark.svg" alt="keycloak-theme" height="48">
  </picture>
</h1>

**A calm sign-in page for Keycloak**

[![License](https://img.shields.io/badge/license-Apache--2.0-00656e?style=flat-square&labelColor=24292f)](LICENSE)
[![CI](https://img.shields.io/github/actions/workflow/status/ostendorf-cloud/keycloak-theme/check.yaml?label=CI&style=flat-square&labelColor=24292f)](https://github.com/ostendorf-cloud/keycloak-theme/actions/workflows/check.yaml)
[![Scorecard](https://img.shields.io/ossf-scorecard/github.com/ostendorf-cloud/keycloak-theme?label=scorecard&style=flat-square&labelColor=24292f&color=00656e)](https://scorecard.dev/viewer/?uri=github.com/ostendorf-cloud/keycloak-theme)

**[🤝 Contributing](CONTRIBUTING.md)** · **[🔒 Security](SECURITY.md)**

</div>

---

## ✨ What it is

A login theme for Keycloak. It replaces the pages around the sign-in: user name and password, passkey, one-time code, new password, errors and sign-out. The admin console and the account pages stay as they are. The theme is in development and has no release yet.

## 📦 Install on Keycloak 26.7.4

Download `keycloak-theme.jar` from the [release](https://github.com/ostendorf-cloud/keycloak-theme/releases) and copy it to `/opt/keycloak/providers/`. For a local build, run `task build` and use `dist/keycloak-theme.jar`.

For Kubernetes with image volumes and subpath support, mount the file from the matching image. The example uses the planned first release. The image supports Linux on amd64 and arm64 and has no process to start.

```yaml
volumes:
  - name: theme
    image:
      reference: ghcr.io/ostendorf-cloud/keycloak-theme:0.1.0
      pullPolicy: IfNotPresent
containers:
  - name: keycloak
    volumeMounts:
      - name: theme
        mountPath: /opt/keycloak/providers/keycloak-theme.jar
        subPath: keycloak-theme.jar
        readOnly: true
```

Make the file available before Keycloak builds its provider list. Run `/opt/keycloak/bin/kc.sh build` with your usual build options before an optimized start, or use the regular startup build. Restart Keycloak after each change. In **Realm settings → Themes**, choose **keycloak-theme** as the login theme and save.

## ⚙️ Settings

| Setting | Source | Default and behavior |
| --- | --- | --- |
| Wordmark | Realm display name | An empty display name falls back to the realm name. |
| Destination | Client name | An empty name hides the sentence. |
| Language | Realm internationalization and enabled locales | Keycloak chooses the language. Enable English and German to show the switch. One language hides it. |
| Appearance | Device and browser storage | The monitor follows the device. Press the button to cycle through light, dark and system. Only an explicit override persists. |
| Sign-in options | Realm login settings and authentication flow | Keycloak decides whether to offer registration, remember me, password reset and passkeys. |
| `imprint_url` | Server environment variable `IMPRINT_URL` | Empty. For example, `https://example.org/legal`. |
| `privacy_url` | Server environment variable `PRIVACY_URL` | Empty. For example, `https://example.org/privacy`. |

Each link appears independently. Use an absolute HTTP or HTTPS address with a host and an optional path. The environment settings apply to all realms using this theme.

## 🛠️ Development

Run `task setup` once, then `task check` before every push. See [Contributing](CONTRIBUTING.md) for the browser and image requirements.

The templates and WebAuthn modules adapt Keycloak's Apache-2.0 base theme. The icons use the repository license. [Inter](theme/keycloak-theme/login/resources/Inter-LICENSE.txt) uses the SIL Open Font License.
