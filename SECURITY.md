# Security policy

Ultron runs on the owner's machine with real tools and real files, so a
security report is welcome and taken seriously.

## Supported versions

There is no public release yet. Only the `main` branch is supported. Fixes
land there first; there is no backport policy for older commits.

## Reporting a vulnerability

**Do not open a public issue for a security problem.**

Use GitHub's private reporting instead:

1. Open <https://github.com/tanushgargjanuary-bot/ULTRON---AGI-like-JARVIS/security/advisories/new>
   (or the repository's **Security** tab and **Report a vulnerability**).
2. Describe the problem privately. Only the owner can see it.

Please include:

- the affected version or commit SHA, and the operating system;
- steps to reproduce, or a small proof of concept;
- what an attacker could do, and what you expected instead;
- any suggested fix, if you have one.

Never paste a live credential, key or token into a report. Revoke it first,
then describe where it leaked.

## What to expect

This is maintained by one person on a best-effort basis:

- acknowledgement within about 7 days;
- an assessment and, where it is a real issue, a fix on `main`;
- credit in the advisory if you want it.

Please give time for a fix before disclosing publicly. If a report is not a
security issue, it may be moved to a normal issue with your agreement.

## Scope

In scope: the Python application, the Rust helpers under `crates/` and
`native/`, the launchers and installer in this repository, and anything that
lets code, a plugin, a model response or a downloaded file escape the
permissions the app intends to give it.

Out of scope: vulnerabilities in third-party services or packages (report
those upstream), social engineering, and denial of service from unrealistic
inputs.
