<#-- SPDX-License-Identifier: Apache-2.0 -->
<#-- Adapted from Keycloak 26.7.4 base login for external scripts. -->
<#macro conditionalUIData>
    <#if enableWebAuthnConditionalUI?has_content>
        <form id="webauth" action="${url.loginAction}" method="post">
            <input type="hidden" id="clientDataJSON" name="clientDataJSON"/>
            <input type="hidden" id="authenticatorData" name="authenticatorData"/>
            <input type="hidden" id="signature" name="signature"/>
            <input type="hidden" id="credentialId" name="credentialId"/>
            <input type="hidden" id="userHandle" name="userHandle"/>
            <input type="hidden" id="error" name="error"/>
        </form>
        <#if authenticators??>
            <form id="authn_select" class="${properties.kcFormClass!}">
                <#list authenticators.authenticators as authenticator>
                    <input type="hidden" name="authn_use_chk" value="${authenticator.credentialId}"/>
                </#list>
            </form>
        </#if>
        <div hidden id="credential" data-flow="passkeys"
             data-is-user-identified="${isUserIdentified}"
             data-challenge="${challenge}"
             data-user-verification="${userVerification}"
             data-rp-id="${rpId}"
             data-create-timeout="${createTimeout}"
             data-mediation="${(mediation!'conditional')}"
             data-authenticator-attachment="${authenticatorAttachment}"
             data-errmsg="${msg("webauthn-unsupported-browser-text")}"></div>
        <div class="divider">${msg("alternative")}</div>
        <button id="authenticateWebAuthnButton" type="button">
          <svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="8" cy="15" r="4.5"/><path d="M11.5 12 20 3.5M16 7.5l3 3M14 9.5l1.5 1.5"/></svg>
          ${msg("usePasskey")}
        </button>
    </#if>
</#macro>
