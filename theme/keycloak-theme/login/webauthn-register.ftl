<#-- SPDX-License-Identifier: Apache-2.0 -->
<#-- Adapted from Keycloak 26.7.4 base login for external scripts. -->
<#import "template.ftl" as layout>
<#import "password-commons.ftl" as passwordCommons>

<@layout.registrationLayout; section>
    <#if section = "title">
        title
    <#elseif section = "header">
        <span class="${properties.kcWebAuthnKeyIcon!}"></span>
        ${msg("webauthn-registration-title")}
    <#elseif section = "form">

        <form id="register" class="${properties.kcFormClass!}" action="${url.loginAction}" method="post">
            <div class="${properties.kcFormGroupClass!}">
                <input type="hidden" id="clientDataJSON" name="clientDataJSON"/>
                <input type="hidden" id="attestationObject" name="attestationObject"/>
                <input type="hidden" id="publicKeyCredentialId" name="publicKeyCredentialId"/>
                <input type="hidden" id="authenticatorLabel" name="authenticatorLabel"/>
                <input type="hidden" id="transports" name="transports"/>
                <input type="hidden" id="authenticatorAttachment" name="authenticatorAttachment"/>
                <input type="hidden" id="error" name="error"/>
                <@passwordCommons.logoutOtherSessions/>
            </div>
        </form>

        <div hidden id="credential" data-flow="webauthn-register"
             data-challenge="${challenge}"
             data-userid="${userid}"
             data-username="${username}"
             data-rp-entity-name="${rpEntityName}"
             data-rp-id="${rpId}"
             data-attestation-conveyance-preference="${attestationConveyancePreference}"
             data-authenticator-attachment="${authenticatorAttachment}"
             data-require-resident-key="${requireResidentKey}"
             data-resident-key="${residentKey}"
             data-user-verification-requirement="${userVerificationRequirement}"
             data-create-timeout="${createTimeout}"
             data-exclude-credential-ids="${excludeCredentialIds}"
             data-init-label="${msg("webauthn-registration-init-label")}"
             data-init-label-prompt="${msg("webauthn-registration-init-label-prompt")}"
             data-errmsg="${msg("webauthn-unsupported-browser-text")}"
             data-signature-algorithms="${signatureAlgorithms?join(',')}"></div>

        <input type="submit"
               class="${properties.kcButtonClass!} ${properties.kcButtonPrimaryClass!} ${properties.kcButtonBlockClass!} ${properties.kcButtonLargeClass!}"
               id="registerWebAuthn" value="${msg("doRegisterSecurityKey")}"/>

        <#if !isSetRetry?has_content && isAppInitiatedAction?has_content>
            <form action="${url.loginAction}" class="${properties.kcFormClass!}" id="kc-webauthn-settings-form"
                  method="post">
                <button type="submit"
                        class="${properties.kcButtonClass!} ${properties.kcButtonDefaultClass!} ${properties.kcButtonBlockClass!} ${properties.kcButtonLargeClass!}"
                        id="cancelWebAuthnAIA" name="cancel-aia" value="true">${msg("doCancel")}
                </button>
            </form>
        </#if>

    </#if>
</@layout.registrationLayout>
