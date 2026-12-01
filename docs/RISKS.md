# Risk analysis

This document collects the risks identified while building **digimobil-cli**, an unofficial CLI on top of the
internal API of the **Mi DIGI** customer area (`midigi.digimobil.es`). For each risk it states the
likelihood, the impact, how the project mitigates it and what risk remains afterwards.

> **Summary.** The most dangerous things are not technical but legal and security-related: using an undocumented API
> without DIGI's permission, and keeping a session token with access to personal and banking data on disk.
> That is why version 0.1 is **read-only**, never stores the password, never prints secrets and
> **neither imitates nor bypasses** the login's anti-bot protections.

Scale: **Likelihood** Low / Medium / High · **Impact** Low / Medium / High / Critical.

---

## 1. Legal and relationship with DIGI

| ID | Risk | Likelihood | Impact | Mitigation | Residual risk |
|----|------|------------|--------|------------|---------------|
| L1 | **Use of an undocumented, unauthorized API.** The terms of use of DIGI's website may forbid automated access. DIGI could consider the tool an unpermitted use. | Medium | High | Clear legal notice in the README and in `digi --help`. Use only for **your own account**. Human request pacing (≥ 350 ms between calls), no mass scraping or concurrency. Honest User-Agent that identifies the tool. | Medium. The user takes responsibility for their use. If DIGI asks, the project is withdrawn. |
| L2 | **Use of DIGI's brand and colors.** The visual look might suggest it is an official tool. | Medium | Medium | Descriptive name (`digimobil-cli`), "unofficial" tag in the banner, in the README and in `--version`. The original logo is not used (the banner is the word DIGI in a generic ASCII typeface). The colors are used only as a visual theme. | Low. |
| L3 | **Data protection (GDPR).** The CLI handles DNI, email, phone, address, invoices and, depending on the endpoint, IBAN. | High | High | Data only travels between your machine and DIGI: no telemetry or intermediate servers. The DNI and other identifiers are **masked** by default. Endpoints with IBAN are not used. | Low. |
| L4 | **Impersonating other users.** Mi DIGI's JavaScript contains a `login/as` flow with the `impersonate` parameter, meant for DIGI staff. | Low | Critical | The CLI **never** calls `login/as` or administration endpoints (`modifyLanguageEntry`, etc.). `digi raw` has them on an explicit blocklist. | Very low. |

## 2. Security

| ID | Risk | Likelihood | Impact | Mitigation | Residual risk |
|----|------|------------|--------|------------|---------------|
| S1 | **Session token theft.** With the saved cookies, invoices and personal data can be viewed and (from the website) the plan or IBAN changed until the session ends: 15 minutes after its last renewal in the observed account, so a session kept alive (the app while in use, `digi auth refresh` from a script) stays usable for longer. | Medium | Critical | The token is stored in `session.json` inside the user's configuration directory, with `0600` permissions on Linux/macOS. Atomic writes with a lock file. `digi auth logout` deletes it. The token is never printed: `auth status` only shows the last 4 characters. | Medium on **Windows**: `chmod` does not apply real ACLs and the file is protected only by your user profile. See S2. |
| S2 | **Weak file permissions on Windows.** | Medium | High | It is stored in `%APPDATA%\digimobil-cli`, which is inside the profile and not accessible to other unprivileged users. `digi doctor` warns if the file is readable by others (on POSIX). `DIGI_TOKEN` variable to avoid touching disk. | Medium. Recommendation: BitLocker or equivalent. |
| S3 | **Secrets leaked into shell history.** For example, `digi auth import --cookie "<token>"`. | High | High | The recommended mode is **interactive with hidden input** (`digi auth import`) or `--stdin`. If `--cookie` is used, the CLI shows a warning to clear the history. | Low. |
| S4 | **Personal data in the repository.** Fixtures, HAR captures or debug logs with DNIs or tokens that end up in a commit. | High | High | The `tests/` fixtures are **synthetic**, except `tests/fixtures/real/`: real responses with ids, names, addresses and the top-up channel replaced and the dates shifted. `.gitignore` excludes `*.har`, `session.json`, `.env`, `captures/`. `CONTRIBUTING.md` explains how to anonymize. `--verbose` and `--raw` redact secrets and personal fields (see `SECURITY.md`). | Low. |
| S5 | **Debug logs with secrets.** | Medium | High | The debug log goes through a redaction function that is covered by tests (`test_verbose_log_is_redacted`, `test_redaction_helpers`). | Low. |
| S6 | **Supply chain.** A compromised dependency could steal the token. | Low | Critical | Only 4 runtime dependencies, widely used (`httpx`, `typer`, `rich`, `platformdirs`). Bounded versions in `pyproject.toml` and `uv.lock` for reproducible installs. | Low. |
| S7 | **Phishing.** Someone distributes a modified version that sends the token to a third party. | Low | Critical | The CLI only talks to `*.digimobil.es` over HTTPS. The host is pinned and `DIGI_API_BASE` only accepts `digimobil.es` hosts unless `DIGI_ALLOW_ANY_HOST=1` is set (tests only). | Low. |
| S8 | **An AI agent runs unwanted actions.** | Medium | High | Version 0.1 **has no write commands**. When there are some (see `ROADMAP.md`) they will require an explicit `--yes` and have `--dry-run`. They are never retried. | Very low. |
| S9 | **The sign-in window's DevTools endpoint.** While the window of `digi auth login` is open, the browser listens for DevTools connections on `127.0.0.1` (random port). Any local program could connect and read that profile's cookies. | Low | High | Explicit consent that names this risk; a **new, empty, temporary profile** (never the usual one), so only Mi DIGI cookies are there; the window lives only until DIGI accepts the session, the timeout (300 s by default) or a cancel; the profile is deleted afterwards and stale ones are swept. No `--remote-allow-origins`. `--paste` avoids the window altogether. | Low; on a machine shared with untrusted programs, use `--paste`. |
| S10 | **Leaking secrets from the sign-in window.** The DevTools replies carry cookie values. | Medium | High | The browser's output goes to `/dev/null`; DevTools messages are never logged, and errors never include the payload. Only `*.digimobil.es` cookies are kept, the rest are dropped before parsing. Covered by tests. | Low. |

## 3. Technical

| ID | Risk | Likelihood | Impact | Mitigation | Residual risk |
|----|------|------------|--------|------------|---------------|
| T1 | **The API changes without notice.** It is internal: DIGI can rename fields or endpoints (`/v2` already exists, there will be `/v3`). | High | High | Defensive normalizers that do not break on missing fields. If the shape is not recognized, an error with **exit code 7** ("the API has changed") instead of bogus data. `--json` includes the original `raw` block. `digi doctor` checks the shape of the responses. | Medium. It will need maintenance. |
| T2 | **The login has anti-bot protection.** The public requests (`/login`, `/login/2fa`…) carry obfuscated challenge headers (`X-C`, `X-S`) and the website can enable **reCAPTCHA v3** (`CAPTCHAEXCEPTION 9000`). | High | High | **Design decision: the CLI does not log in with a password.** It neither reproduces the challenge headers nor tries to solve captchas. You sign in in the browser and the CLI imports the session: by default from a dedicated sign-in window where you sign in yourself (the CLI never fills in the form, runs scripts in the page or hides the debugging), or by pasting the Cookie header. | Low. In exchange, the session must be re-imported when it expires. Not yet confirmed on a real account: whether DIGI's anti-bot rules accept a debug-enabled window; if not, the paste import remains. |
| T3 | **The anti-bot protections spread** to authenticated endpoints. | Medium | High | If the backend answers 403 or 9000 on an authenticated endpoint, the CLI stops with **code 8** and neither retries nor tries to get around it. | Medium. If it happens, the CLI stops working for that endpoint. |
| T4 | **WAF or volume-based blocking** (Cloudflare/Akamai, 429). | Medium | Medium | Minimum pacing between requests, at most 2 retries and only on `GET` with 502/503/504, and `Retry-After` is honored. No parallel requests. | Low. |
| T5 | **Account lockout** due to anomalous activity. | Low | High | Since there is no automatic login, there are no failed password attempts. Human pacing. | Low. |
| T6 | **The session depends on `httpOnly` cookies.** The website uses `credentials: "include"` and the PDF download does not send `Authorization`. | High | Medium | **Confirmed on a real account:** the `midigi` cookie alone gets a 401. The sign-in window hands over every cookie the browser would send to the API host (including `httpOnly` ones), so nothing has to be copied. For the manual import, the full `Cookie` header copied from DevTools is the recommended one, and `auth login` says so when the `midigi` cookie alone is rejected. The cookies are sent on all requests to `*.digimobil.es`. | Low. |
| T7 | **The session expires.** The opaque token has no `exp`, and the `midigi` cookie's 24-day lifetime is not the server-side session lifetime. The session ends when its `midigi_bearer` JWT expires, 15 minutes after it was issued; some answers (a mobile line's details and services) issue a new one (`AUTHENTICATION.md`). | High | Low | The client keeps a renewed `midigi_bearer` and saves its expiry; `digi auth refresh` and the app's keep-alive renew it. The CLI reads the expiry offline: `auth status` shows it, and once it has passed account commands fail with **code 3** and the hint to sign in again, without asking DIGI. A 401 also returns code 3. | Low. Renewal is only checked on a prepaid line, and DIGI can change it at any time: then sessions go back to 15 minutes. |
| T8 | **Data shape deduced, not documented.** The fields of usage (`subscriber.gauge`), invoices (`invoices[].price`) and others were taken from the public JavaScript, not from real responses. | High | Medium | The parsers accept field aliases and missing values. The tests cover variants. With `digi raw` you can see the real response and adjust. | Medium. It has to be validated with a real account. |
| T9 | **Regional formats.** Decimal commas, `{day, month, year}` dates, MB/GB units. | Medium | Low | Centralized conversion in `models.py` (`parse_amount`, `parse_date`, `to_gb`), with tests. | Low. |
| T10 | **Prepaid and postpaid use different endpoints** (`prepaid-mobiles` vs `postpaid-mobiles`). | High | Low | The line type comes from `isPrepaid` in the package and the right endpoint is chosen. If it fails, it tries the other one. | Low. |
| T11 | **Several contracts and lines.** | High | Low | The `LINE` selector accepts number, alias, ID or index. Default line configurable with `digi config set default-line`. | Low. |
| T12 | **Old Windows console.** `cmd.exe` may lack true color and UTF-8. | Medium | Low | Rich detects the capabilities and degrades. With `--plain` or `NO_COLOR=1` there are no colors. The bar characters have an ASCII fallback. | Low. |
| T13 | **The data is not real-time.** DIGI updates usage with a delay. | High | Low | The output says it is "DIGI data" and shows the query time (`fetched_at`). | Low. |
| T14 | **Keeping the session alive looks automated.** The app renews the session on a timer while it is used, and `digi auth refresh` can be run from a cron to keep a session going for days. | Medium | Medium | The app sends one request about every 10 minutes, only shortly before the session ends and only until `keep_alive_minutes` without a key press or a click (60 by default, `0` turns it off): about what the website does while it is open. It asks the same endpoint the website asks, with no anti-bot header, and stops at the first block (code 8). `auth refresh` never runs by itself. | Medium: a cron with `auth refresh` keeps a session (and its theft window, S1) open indefinitely; that is the user's choice. |

## 4. Product and maintenance

| ID | Risk | Likelihood | Impact | Mitigation |
|----|------|------------|--------|------------|
| P1 | One-person project: it gets abandoned when the API changes. | Medium | Medium | API documentation (`API.md`), tests with fixtures and an isolated `api/` layer so adapting it is easy. |
| P2 | Expectations: the user expects to be able to change plan or top up. | High | Low | `ROADMAP.md` explains which writes will arrive and with which safeguards. |
| P3 | DIGI changes its customer area (it already happened with `micuentadigi` → `mcd` → `midigi`). | Medium | High | The base URL is configurable (`DIGI_API_BASE`) and validated against the `digimobil.es` domain. |

## 5. What the CLI **never does**

- It does not store your password or ask for it.
- It does not solve, bypass or imitate captchas or the login's anti-bot headers.
- It does not fill in or submit the login form, run scripts in DIGI's pages or open your usual browser profile.
- It does not call `login/as`, `impersonate`, `modifyLanguageEntry`, `deleteUser` or payment endpoints (Redsys/TPV).
- It does not make parallel requests or requests to other accounts.
- It does not send data to anyone other than `*.digimobil.es`.
- It does not print the token or full cookies, not even with `--verbose`.

## 6. What to review before publishing

1. Test every command with a real account (postpaid **and** prepaid) and adjust the normalizers (risk T8).
2. Confirm whether the PDF download needs the full `Cookie` header (risk T6).
3. Read the current terms of use of `digimobil.es` (risk L1).
4. Run `pip-audit` on the dependencies.
