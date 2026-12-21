# E-learning authentication proof

## Status and approved decisions

- Status: authentication proof complete, based on the user's sanitized output from the corrected live run. Actual course-content access remains untested.
- Approach: long-term-best API authentication, implemented as a minimal-complete proof.
- The user approved this scope before implementation.
- Future-server constraint confirmed by the user: READ AND FETCH ONLY, with no portal actions. The user subsequently approved the same-repository integration and GNOME Secret Service design in `docs/elearning-mcp-design.md`. Its independent implementation is installed and offline-tested; actual durable storage and live content validation retain separate runtime approval gates.
- The user later ran the independent integration's helper, separately authorized access/storage, and supplied a sanitized successful storage result for Moodle 4.5.14. This does not change the original memory-only proof's behavior; live course/file validation is still pending.
- Keep the working THMMY server, its environment and existing browser profiles unchanged.
- Use a separate, visible Playwright browser with its matching Chromium build.
- Install dependencies and browser files only in an ignored project-local experiment directory.
- The user signs in directly through the normal university SSO page.
- Require a separate interactive confirmation before requesting the mobile token.
- Do not deliberately persist credentials, tokens, cookies or authenticated browser state.
- Retrieve site information and the authenticated user's course list only.
- Print a sanitized capability summary and course count, not account details or course contents.
- Do not implement MCP tools, downloads, scheduling, submissions or enrolment changes.
- Do not reset or revoke tokens automatically: Moodle may reuse a phone-app token.
- Stop on unexpected redirects, permission errors, missing system dependencies or browser incompatibility.
- Do not install system packages, disable the browser sandbox or bypass certificate checks.
- Approved compatibility exception: use Playwright's Ubuntu 24.04 fallback browser build on this Manjaro host, confined to the isolated experiment directory. Verify a blank page with sandboxing enabled before any account test. Stop if system dependencies or weakened protections are required.
- After the blank-page smoke test failed, the user approved one diagnostic-only startup retry that exposes the startup exception. This retry must use only a blank page, retain sandboxing and TLS checks, and make no university or account requests. Local process/path details may appear in the terminal diagnostics; do not save them as project artifacts.
- The diagnostic identified a Chromium local-socket path-length failure, not an authentication failure. The user approved a surgical fix: shorten unique runtime directory names to `.tmp/ea-...`, check socket-path byte length before browser launch, add regression tests, then rerun the tests and blank-page check. Do not move runtime files outside the project or weaken protections.
- After a user-run attempt stopped before token access, the user approved a second surgical fix: replace the cached `page.url` check after terminal input with an active browser read of origin and pathname only. Retain the origin/path restrictions and separate token confirmation. Add stale-state regression tests and verify event handling on a credential-free blank page; do not capture credentials, cookies, URL queries or fragments.

## Evidence and limits

The public configuration returned by the live portal reports web services and mobile services enabled, with embedded-browser login and a SAML identity provider. The normal institutional button redirects to `login.auth.gr`. These observations do not establish current account-level API permissions.

Upstream Moodle reference implementation:

- [Mobile launch endpoint](https://github.com/moodle/moodle/blob/MOODLE_405_STABLE/admin/tool/mobile/launch.php): requires sign-in and returns the authorized mobile token through the app handoff.
- [Token handling](https://github.com/moodle/moodle/blob/MOODLE_405_STABLE/lib/external/classes/util.php): may return an existing service token or create a new one.
- [Site information](https://github.com/moodle/moodle/blob/MOODLE_405_STABLE/webservice/externallib.php): advertises service functions and file-download settings. Individual operations still enforce permissions.

The reference branch is not a claim about the deployed portal version. Local Chromium and a graphical session are available. The host uses Manjaro Linux; browser compatibility and shared-library availability remain execution checks, not established facts.

The initial browser startup failed because the original runtime prefix made Chromium's local socket path too long. The helper now uses a short `ea-` prefix and checks the filesystem-encoded path length, including the pinned browser's socket suffix, before launch. Linux pathname sockets have a 108-byte field; reserving a terminating NUL leaves 107 bytes for this check ([Linux socket documentation](https://man7.org/linux/man-pages/man7/unix.7.html)). The check intentionally refuses excessively long checkout paths rather than moving files outside the project.

A later user-run attempt stopped at the original page-location guard before requesting a token. Inspection of installed Playwright 1.66.1 showed that its synchronous event processing pauses between API calls and that `page.url` reads a navigation-event-updated cache. A credential-free blank-page test reproduced a stale URL during a blocking wait and verified that an active browser read processes the pending navigation. The helper now reads only `window.location.origin` and `window.location.pathname` after terminal input; it does not collect URL queries or fragments. This establishes the cache defect and its correction, not the outcome of the user's university sign-in or account API permissions.

## Authentication and account effects

This proof is not strictly read-only. Normal SSO and token access can create or reuse server-side credentials, update account/session records and produce access logs. Ending the helper does not revoke a server-side token. The token can permit more than the two read operations implemented here.

The helper does not read login fields, subscribe to form/request bodies, take screenshots or enable traces, video or HAR capture. It receives the token through an authenticated, fixed-origin HTTP request after the user confirms. It does not navigate to the token-bearing app URL or register a custom protocol handler. Any additional private token returned by Moodle is discarded.

Token-bearing REST requests use HTTPS POST bodies, with redirects and automatic retries disabled. Only `core_webservice_get_site_info` and `core_enrol_get_users_courses` are allowed. The user ID for the second call must come from the first response, not a command argument.

Application errors are reduced to fixed, secret-free messages. Debug logging must be disabled. Normal process memory, operating-system swap and browser crash behavior cannot be treated as secure memory erasure guarantees.

## Files and validation

- `tools/elearning_auth_probe.py`: standalone helper, independent of the THMMY package.
- `requirements-elearning-probe.txt`: pinned optional experiment dependency.
- `tests/test_elearning_auth_probe.py`: offline protocol, error handling and browser-lifecycle tests.
- `.gitignore`: ignore `.tmp/` experiment artifacts.

Before a live account test:

1. Run offline tests, including malformed handoffs, secret-free errors, unexpected redirects, denied access and the exact REST allowlist.
2. Verify existing THMMY tests still pass.
3. Install the isolated dependency and matching browser without system-package installation.
4. Smoke-test the isolated sandboxed browser without credentials.
5. Have the user run the interactive proof in a private local terminal. Token issuance requires an explicit local `yes`.

The experiment's environment, browser download and task-owned runtime directories are project-local. Browser runtime directories use unique names and owner-only permissions. Cleanup is restricted to that run's own temporary directory and browser instance. Installed experiment dependencies are retained unless the user approves removing them.

## Running the approved experiment

1. Use a private local terminal at the project root, not an MCP request or a terminal whose input is copied into chat.
2. Set `PLAYWRIGHT_BROWSERS_PATH` for this process to the `browsers` directory inside the exact approved experiment directory under `.tmp/`.
3. Use that experiment's `venv/bin/python` to run `tools/elearning_auth_probe.py`. The `--check-browser` option opens a blank page and performs no account or network test.
4. For the normal run, sign in through the blue university button in the separate browser. Check the `login.auth.gr` origin before entering university credentials.
5. After returning to a normal signed-in Moodle page, press Enter in the terminal. Read the token-access warning; enter `yes` only if that account access is authorized now.
6. Share only the sanitized terminal summary. Do not copy browser developer tools, request bodies, tokens, cookies, QR codes or account screenshots into chat.

Successful completion closes the experiment's browser. The browser does not replace or reuse an existing personal browser profile. Failed or cancelled runs must be investigated before retrying; a server-side token may already have been created even when no summary is returned.

## Validation results

- All 47 offline tests pass: 29 authentication-probe tests and 18 existing THMMY tests.
- Regression coverage includes the original long runtime prefix, the exact socket-path byte limit, multibyte paths and refusal before browser startup.
- Location regressions cover a stale cached login URL with a valid live page, invalid live destinations despite a valid cached URL, malformed browser responses and live-read failures before token confirmation.
- The isolated visible-browser blank-page check passes with sandboxing requested, TLS checks retained and no university/account requests.
- A separate credential-free blank-page event test reproduces the stale cache and verifies the live origin/pathname read and pending-navigation processing. Its synthetic navigation marker is not a real account URL.
- The helper cleans up its own runtime directory after the blank-page check.
- An earlier user-run sign-in attempt stopped at the previous cached-location guard before token access. The corrected user-run test subsequently reported successful token authentication and enrolled-course retrieval.
- The user-reported summary advertises file downloads, course contents, forum listing/discussions/posts, assignment instructions and page contents. No actual content operation was tested; advertised functions are not proof of per-course permissions or complete coverage.
- The successful run reported no locally saved token. A server-side token may remain valid, and no revocation was attempted. No account identity, course list or raw API response is recorded here.
- The existing THMMY package, project dependency manifest and working `.venv` are unchanged. The new dependency and browser remain isolated under `.tmp/`.

## Success criteria

- Normal university sign-in completes in the isolated browser.
- The mobile handoff returns a valid response for this run and the expected portal.
- A token-authenticated site-info request succeeds and identifies a non-guest user.
- The account's course-list request succeeds, including a valid empty list.
- Output contains only status, course count and explicitly selected capability indicators.
- No token, account identity or raw response is saved as a report, fixture or documentation.

File-download and announcement permissions are only advertised indicators at this stage. Actual content access, unattended operation and durable credential storage require a later design and approval.
