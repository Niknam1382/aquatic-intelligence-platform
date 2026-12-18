# ADR-000 — Runtime and framework version selection

- **Status:** Proposed (awaiting architecture review)
- **Date:** 2026-12-15
- **Verified on:** 2026-12-15

## Sources checked

| Topic | Source | Checked |
| --- | --- | --- |
| Django supported versions | https://www.djangoproject.com/download/ | 2026-12-15 |
| Django annual release cycle | https://www.djangoproject.com/weblog/2026/aug/10/annual-release-cycle | 2026-12-15 |
| Django 6.0 release notes (CSP, tasks, partials, Python support) | https://docs.djangoproject.com/en/6.0/releases/6.0/ | 2026-12-15 |
| Django/Python compatibility table | https://docs.djangoproject.com/en/6.1/faq/install/ | 2026-12-15 |
| Python version status | https://devguide.python.org/versions/ | 2026-12-15 |
| Python 3.14 release schedule (PEP 745) | https://peps.python.org/pep-0745/ | 2026-12-15 |
| Python downloads and lifecycle table | https://www.python.org/downloads/ | 2026-12-15 |
| PostgreSQL versioning policy | https://www.postgresql.org/support/versioning/ | 2026-12-15 |

Verified support facts at check date (2026-12-15):
- Django 5.2 LTS: security support until April 2028. Supports Python 3.10–3.14.
- Django 6.0: security/secondary support until April 2027. Supports Python 3.12–3.14. Built-in CSP, template partials, and the Tasks framework were introduced in Django 6.0.
- Django 6.1: mainstream support until April 2027, security support until December 2027. Supports Python 3.12–3.15 (3.15 added in 6.1.3). Latest release at check date: 6.1.4.
- Django 6.2 LTS: planned for April 2027, extended support until April 2030.
- Python 3.14: first release 2025-10-07; status `bugfix`. Regular bugfix releases run for about 24 months; the final regular bugfix release (3.14.16) is expected 2027-10-05, and the devguide lists end of bugfix as 2027-10-07. After that, source-only security releases continue until end of life, 2030-10-01. The Python lifecycle table's "End of life 2030-10" column means the end of all support, not the end of bugfix support.
- Python 3.15: first release 2026-10-09; status `bugfix`; end of life 2031-10.
- PostgreSQL 18: supported to November 14, 2030. PostgreSQL 19.0 was released 2026-11-19; it has no patch release history at check date.

## Context

The platform needs a supported runtime with a long security window, good library support, and features that reduce custom security code. The project starts implementation after this mission. Production launch is expected after April 2027.

## Decision

- **Python 3.14.x** (latest patch).
- **Django 6.1.x** for implementation start, with a planned upgrade to **Django 6.2 LTS** after its release in April 2027, before production launch.
- **PostgreSQL 18** (latest minor).
- Exact third-party package versions are pinned in Mission A1 after compatibility checks.

Reasons:
- Django 6.1 includes built-in Content Security Policy support, template partials, and the Tasks framework (introduced in 6.0, present in 6.1). CSP is a required security control.
- Python 3.14 has about two years (24 months) of regular bugfix releases through October 2027, then source-only security fixes to October 2030, and good wheel coverage for database, image, and task libraries. Python 3.15 is too new for the full dependency set to be proven.
- PostgreSQL 18 has a stable release history and support to November 2030. PostgreSQL 19.0 was released about four weeks before this check and has no patch history yet; a newer major number alone is not a reason to upgrade.
- The 6.1 to 6.2 LTS upgrade is a single minor-step path. Starting on 6.1 avoids migrations from 5.2 and keeps the project on the LTS track from April 2027 to April 2030.

## Alternatives considered

1. **Django 5.2 LTS + Python 3.14.** Longer current support (April 2028) and very mature. Rejected as primary because it lacks built-in CSP and template partials, so more third-party dependencies are needed. It remains the fallback if a critical dependency blocks 6.1 in Mission A1.
2. **Django 6.0.** Rejected: already in security-only phase and its support ends in April 2027, the same month as 6.2 LTS.
3. **Python 3.15 + Django 6.1.** Rejected: newest Python has the shortest real-world package support record. Revisit at the 6.2 LTS upgrade.
4. **PostgreSQL 19.** Rejected for now: 19.0 has no patch release history. Revisit when a 19.x patch exists.

## Advantages

- Built-in CSP and template partials reduce custom code and JavaScript risk.
- Security support remains active through and beyond launch.
- Newer Python improves performance and type-hint tooling.

## Disadvantages

- Django 6.1 is not LTS. The team must complete the 6.2 LTS upgrade on schedule.
- Some third-party packages may lag on Django 6.1.
- Newer Django versions removed some legacy behavior, so older tutorials and packages may not apply.

## Consequences

- Mission A1 must run a dependency compatibility check. A blocked critical dependency triggers the 5.2 LTS fallback and a new ADR revision.
- A calendar reminder for the Django 6.2 LTS release (April 2027) is required.
- The Python 3.14 plan includes a move from bugfix to source-only security releases in October 2027; the runtime image is updated to the final bugfix release and then to security releases when published.
- Package pins are recorded in the lock file when implementation starts.

## Security implications

- Built-in CSP (`ContentSecurityPolicyMiddleware`, `SECURE_CSP`) is available without an extra package.
- Only supported versions receive security patches. Staying current is a control, not an option.
- Security support for 6.1 ends December 2027, which makes the 6.2 LTS upgrade a hard deadline, not a preference.

## Performance implications

- Python 3.14 and Django 6.1 are current releases. No specific gain is claimed without measurement.

## Operational implications

- The Docker base image uses Python 3.14 slim. PostgreSQL image uses major version 18.
- Upgrade to 6.2 LTS is a planned maintenance task before launch.

## Migration implications

- Fresh project, so no data migration exists now.
- Future upgrade 6.1 to 6.2 requires the normal deprecation-warning test pass.

## Conditions that justify revisiting

- A critical dependency has no Django 6.1 support at Mission A1.
- Django 6.2 LTS ships (planned April 2027) or its schedule changes.
- Python 3.15 becomes the recommended target of Django 6.2 or a major dependency.
- Python 3.14 enters the source-only security phase (October 2027) and rebuilds without binary installers are needed.
- PostgreSQL 19 receives patch releases and is adopted by the hosting provider; reconsider 19 only when it has a patch history and a measured benefit over 18.
