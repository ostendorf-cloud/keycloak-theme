# Concept of keycloak-theme

## Purpose

The sign-in page is the first page that people see of every app behind one Keycloak. The page of Keycloak looks like none of them and names the product instead of the address that people know. keycloak-theme gives it one quiet look.

## Users

Operators of a Keycloak who want a plain sign-in page, and everybody who signs in there.

## What it does

- It covers the login pages: user name or email address, password, passkey, one-time code, one-time code setup, new password, profile update, sign-in choices, messages, errors, expired sessions and sign-out.
- It names the app that the person continues to.
- It has a light and a dark look and follows the device until the person chooses one.
- It speaks English and German.
- The realm supplies the page name. Two optional theme properties supply the legal links.

## What it does not do

- No theme for the admin console, the account pages or the emails: Keycloak changes them often, and few people see them.
- No sign-in logic of its own: Keycloak decides who gets in.
- No requests to other hosts: fonts and icons are part of the theme.

## Basics

- Keycloak owns the forms, sessions and authentication decisions.
- The theme inherits the base login pages. Its templates adapt the layout and load scripts from the same origin.
- A release carries the same JAR as a download and as the only file in an image for two platforms.
