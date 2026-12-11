# Security policy

Prompt Regression Studio is a K11 Software Solutions product. We take security reports seriously.

## Supported versions

| Version | Supported |
|---|---|
| `v0` (latest `0.x` release) | ✅ |
| older tags | ❌ upgrade to the latest `v0` |

## Reporting a vulnerability

Please **do not open a public issue** for security problems.

Report privately through GitHub: **Security → Report a vulnerability** on
[prompt-regression-studio](https://github.com/K11-Software-Solutions/prompt-regression-studio/security/advisories/new), or email **k11softwaresolutions@gmail.com** with "SECURITY: Prompt Regression Studio" in the subject.

Include the version or tag, what you found, how to reproduce it, and the impact you expect.

What to expect:

- acknowledgement within **3 business days**;
- an assessment and planned fix date within **10 business days**;
- a GitHub security advisory and a patched release, crediting you if you wish.

## Scope

In scope: this repository's code, its GitHub Action (`action.yml`) and released packages.
Out of scope: vulnerabilities in third-party dependencies (report them upstream; we will update quickly),
and findings that need a compromised GitHub runner or maintainer account.

## How we handle data

The Action runs entirely inside your GitHub runner. It sends nothing to K11 Software Solutions and
collects no telemetry.
