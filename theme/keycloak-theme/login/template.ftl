<#-- SPDX-License-Identifier: Apache-2.0 -->
<#macro legal key>
  <#local link=(properties[key + "_url"]!"")?trim>
  <#if link?matches("https?://[a-zA-Z0-9.-]+(:[0-9]+)?(/[^\\s\\\\]*)?")>
    <a href="${link}">${msg(key)}</a>
  </#if>
</#macro>

<#macro registrationLayout bodyClass="" displayInfo=false displayMessage=true displayRequiredFields=false>
<#assign brand=(realm.displayName!"")?trim>
<#if !brand?has_content><#assign brand=realm.name></#if>
<!doctype html>
<html lang="${lang}" <#if realm.internationalizationEnabled && locale.rtl>dir="rtl"</#if>>
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title><#nested "header"> · ${brand}</title>
  <script src="${url.resourcesPath}/appearance.js"></script>
  <link rel="stylesheet" href="${url.resourcesPath}/theme.css">
  <script type="module" src="${url.resourcesPath}/js/page.js"></script>
  <#list scripts![] as script><script src="${script}"></script></#list>
<#-- Omit the optional end tag. BrowserHistoryHelper injects an inline script there. -->
<body data-common="${url.resourcesCommonPath}" data-poll="${url.ssoLoginInOtherTabsUrl}"
      <#if authenticationSession??>data-session="${authenticationSession.authSessionIdHash}"</#if>>
<header>
  <strong>${brand}</strong>
  <#if realm.internationalizationEnabled && locale.supported?size gt 1>
    <label class="locale">
      <svg class="flag" aria-hidden="true" focusable="false" viewBox="0 0 30 21" data-language="${lang}">
        <#if lang?starts_with("de")>
          <path fill="#000" d="M0 0h30v7H0z"/>
          <path fill="#d00" d="M0 7h30v7H0z"/>
          <path fill="#ffce00" d="M0 14h30v7H0z"/>
        <#else>
          <path fill="#fff" d="M0 0h30v21H0z"/>
          <path fill="#b31942" d="M0 0h30v3H0zM0 6h30v3H0zM0 12h30v3H0zM0 18h30v3H0z"/>
          <path fill="#0a3161" d="M0 0h14v11H0z"/>
          <#list [3,7,11] as x><#list [3,8] as y>
            <circle fill="#fff" cx="${x}" cy="${y}" r="1.2"/>
          </#list></#list>
        </#if>
      </svg>
      <select aria-label="${msg('languages')}" id="language">
        <#list locale.supported as l>
          <option value="${l.url}" <#if l.label == locale.current>selected</#if>>${l.label}</option>
        </#list>
      </select>
    </label>
  </#if>
  <button type="button" id="appearance" aria-label="${msg('appearance')}"
          data-system="${msg('systemMode')}" data-light="${msg('lightMode')}" data-dark="${msg('darkMode')}">
    <svg viewBox="0 0 24 24" aria-hidden="true">
      <g class="system"><rect x="3" y="4" width="18" height="12" rx="2"/><path d="M8 20h8M12 16v4"/></g>
      <g class="light"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M2 12h2M20 12h2M5 5l1.5 1.5M17.5 17.5l1.5 1.5M5 19l1.5-1.5M17.5 6.5 19 5"/></g>
      <path class="dark" d="M21 13A9 9 0 1 1 11 3a8 8 0 0 0 10 10Z"/>
    </svg>
  </button>
</header>
<main>
  <div class="intro">
    <h1><#nested "header"></h1>
    <#if client?? && (client.name!"")?trim?has_content>
      <p>${msg("continueTo",advancedMsg(client.name))}</p>
    </#if>
    <#if auth?has_content && auth.showUsername() && !auth.showResetCredentials()>
      <#nested "show-username">
      <div>${auth.attemptedUsername} <a href="${url.loginRestartFlowUrl}">${msg("restartLoginTooltip")}</a></div>
    </#if>
    <#if displayRequiredFields><small>* ${msg("requiredFields")}</small></#if>
  </div>
  <#if displayMessage && message?has_content && (message.type != 'warning' || !isAppInitiatedAction??)>
    <div role="alert" class="${message.type}">${kcSanitize(message.summary)?no_esc}</div>
  </#if>
  <#nested "form">
  <#if auth?has_content && auth.showTryAnotherWayLink()>
    <form action="${url.loginAction}" method="post">
      <button name="tryAnotherWay" value="on" id="try-another-way">${msg("doTryAnotherWay")}</button>
    </form>
  </#if>
  <#if switchOrganizationEnabled!false>
    <form action="${url.loginAction}" method="post">
      <button name="switchOrganization" value="true">${msg("doSwitchOrganization")}</button>
    </form>
  </#if>
  <#nested "socialProviders">
  <#if displayInfo><#nested "info"></#if>
</main>
<footer><@legal "imprint"/><@legal "privacy"/></footer>
</body>
</html>
</#macro>
