# AUTh e-learning MCP: read and fetch only

## Status

- The user approved the concrete implementation plan with local-relocation choice 1A: agent-managed movement. Real credential-store operations, live content validation and client registration retain their separate approval gates.
- The implementation is installed and offline-tested in `integrations/elearning-mcp`. Authentication/storage and selected-course structure, announcement retrieval, assignment metadata and one PDF fetch have been verified live on Moodle 4.5.14. Page content, substantive assignment instruction text and read/completion comparisons were unavailable in that course; see the implementation plan's precise limitations. Client registration remains unapproved.
- Approved requirement: READ AND FETCH ONLY. No submissions, messaging, enrolment changes, activity completion, marking posts read, subscriptions, attempts or account changes through MCP.
- Recommended approach: long-term-best, minimal-complete local API integration, independent of the working THMMY server.
- The authentication proof and the available selected-course read/fetch operations succeeded. This does not establish access to every activity or course, nor a zero-server-write guarantee.
- This repository will contain two MCP servers and, later, an AI-agent skill. The other agent owns the future skill; implementing it is outside this task.

## 1. Meaning of read and fetch only

The MCP application will expose only audited information-retrieval operations and bounded file retrieval. It will not contain a generic Moodle-function caller, arbitrary-URL fetcher, HTTP proxy, browser-action tool or write-operation escape hatch. This restriction applies even if a prompt, professor's document or future tool caller asks for an action.

Explicitly forbidden:

- Create, edit, submit, delete or upload any portal content.
- Start, resume or submit quizzes, surveys, lessons or other attempts.
- Post, reply, message, subscribe, unsubscribe, rate, favourite or acknowledge anything.
- Enrol, unenrol, join groups, change preferences or edit an account.
- Mark a forum, discussion or post as read.
- Mark an activity viewed or complete, or call an endpoint that intentionally does so.
- Accept a portal agreement or perform any action to unlock a restricted resource.
- Export a course, generate a backup, prepare a draft area or request repository conversion.
- Automatically open activity URLs in a browser to work around an API denial.

Authentication is separate from MCP: the user explicitly initiates normal SSO in a private local helper and confirms token access. The MCP server never starts or renews authentication on its own. Expired, revoked or inaccessible credentials produce a sign-in-required error.

### Limits that must not be hidden

Read-only application behavior does not mean zero writes inside Moodle. Normal access can update logs, token last-access timestamps, caches or other server housekeeping. The authentication helper can create or reuse a credential. Upstream file handling even contains a legacy-file migration branch. University customizations are not under this client's control.

The enforceable promise is: no deliberate academic/account mutations, no known read-tracking/completion operations, and only the audited retrieval paths. If observed retrieval changes academic state, stop the affected feature and investigate rather than treating it as acceptable housekeeping. A requirement for literally zero remote state changes cannot be met by an ordinary live client; it requires institution-provided snapshots or an appropriately designed read-only export service.

The ordinary mobile token may authorize writes on the server. An MCP allowlist constrains this application, not the credential itself and not other software running as the same local user. A university-managed external service exposing only selected read functions would add server-side least privilege, but its availability is unverified and would require institutional support.

## 2. Concrete evidence and its implications

| Evidence | Implication |
| --- | --- |
| The successful user-run proof reports token authentication and enrolled-course retrieval. | API-first integration is demonstrated for those operations, not just inferred from site configuration. |
| `tools/elearning_auth_probe.py` uses only fixed site-info and course-list calls and asks separately before token access. | Preserve explicit authentication and the deny-by-default pattern, not a credential tool accessible to the model. |
| `thmmy_mcp/server.py:29-30` uses local stdio and read-only tool hints. | Reuse the interface pattern, but do not mistake hints for enforcement. |
| `thmmy_mcp/materials.py:8` imports THMMY-specific limits and errors. | Do not couple the new server to the THMMY package or refactor the working server merely to reuse PDF code. |
| `pyproject.toml:16-20` packages only THMMY and its executable. | A separate project avoids expanding the existing server's dependency and release surface. |
| `secret-tool` and GNOME Keyring processes exist on the host. | Secret Service is a plausible storage choice; this does not prove a usable, unlocked or securely configured collection. No secrets were enumerated. |

Important upstream distinctions:

- [Forum service definitions](https://github.com/moodle/moodle/blob/MOODLE_405_STABLE/mod/forum/db/services.php) classify forum getters as reads, while `mod_forum_view_forum` explicitly updates completion and `mod_forum_view_forum_discussion` records viewed activity. Both view calls are excluded.
- [Page service definitions](https://github.com/moodle/moodle/blob/MOODLE_405_STABLE/mod/page/db/services.php) distinguish `mod_page_get_pages_by_courses` from the stateful `mod_page_view_page`. Use only the getter.
- [Course contents implementation](https://github.com/moodle/moodle/blob/MOODLE_405_STABLE/course/externallib.php) invokes module export callbacks. `excludecontents` alone is not a guarantee that callbacks were skipped. Restrict module queries to explicitly reviewed core module types.
- [File service](https://github.com/moodle/moodle/blob/MOODLE_405_STABLE/webservice/pluginfile.php) authenticates and dispatches to component-specific file handlers. Do not fetch arbitrary components or use `offline=1` conversion.
- [Resource file handler](https://github.com/moodle/moodle/blob/MOODLE_405_STABLE/mod/resource/lib.php) has a legacy migration branch. Use currently enumerated normal files only, not guessed legacy paths; this reduces risk but cannot eliminate server-side housekeeping or races.

These are upstream Moodle 4.5 reference sources, not confirmation of the exact deployed release or university customizations. Deployment-version identification and compatibility review are implementation gates before enabling content operations.

## 3. Project and runtime architecture

Selected location: this repository, using the previously proposed isolated subproject `integrations/elearning-mcp`, with its own packaging, environment, tests and documentation. The repository is the umbrella for THMMY MCP, e-learning MCP and a future AI-agent skill. Do not move or rename the existing THMMY package or repository. Keep the existing environment and live processes unchanged.

Browser runtime scratch must remain at the repository-level `.tmp/`, not the deeper integration directory: nesting would lengthen Chromium's socket path and can repeat the diagnosed startup failure. Derive and validate the repository runtime root from project metadata, retain short unique names and the byte-length guard, and fail closed if a valid root cannot be established. Do not silently relocate scratch outside the project.

Proposed modules:

- `server`: fixed MCP tool schemas and result formatting.
- `policy`: immutable operation identifiers, exact parameter schemas, supported modules/file areas and size limits.
- `client`: one fixed HTTPS origin, credential attachment, response validation, rate limiting and memory cache.
- `auth`: explicit local SSO helper and credential-store interface, not imported as a tool.
- `content`: normalized course, page, assignment and forum results, source citations and file handles.
- `materials`: bounded PDF/image/ZIP inspection, adapted independently from the existing behavior without importing THMMY.
- `downloads`: local-root confinement, exclusive file creation, batch limits and version preservation.

One local user and one credential per stdio process. No listening HTTP port, shared remote service, background daemon or scheduler in the first release. Browsing and retrieval are on demand. A future scheduler could invoke only these same retrieval capabilities, but scheduling is not part of this proposal's implementation scope.

Playwright is used only by the explicit sign-in helper. Normal MCP reads use the API, not browser scraping. Keep the proven sandbox, short project-local runtime directories and live origin/pathname check. Do not save an authenticated browser profile.

## 4. Proposed MCP tools

| Tool | Purpose and boundary |
| --- | --- |
| `connection_status` | Credential availability, last verification and supported capabilities; never logs in or reveals a credential. |
| `list_courses` | Search/paginate the authenticated user's enrolled courses. No global enrolment discovery or self-enrolment. |
| `browse_course` | Section descriptions and supported activity/file metadata for one selected course. Explicitly report limited coverage. |
| `list_forums` | Forum metadata for one course, identifying a news/announcement forum by its returned type, not guessed title text. |
| `browse_forum` | Paginated discussions, dates, authors and first-post information. No view or read-receipt calls. |
| `read_discussion` | Retrieve accessible posts and attachment metadata without marking anything read. |
| `read_page` | Read a published Moodle page through the getter, never its view endpoint. |
| `list_assignment_instructions` | Published instructions, attachments and available due/cutoff times. No submissions, grades, attempts or student-work retrieval. |
| `read_material` | Fetch a discovered file into bounded memory and inspect a PDF page, image or ZIP member. No permanent save or automatic execution. |
| `fetch_files` | Save an explicitly selected, bounded list of discovered files under the configured local root. Never writes to Moodle. |

Results contain IDs, source links, dates/timezone, retrieval time, truncation/pagination and warnings. HTML is converted to inert text; scripts, forms, embeds and document instructions are not executed. Source links are citations only, not browser navigation requests. Restricted or missing content is reported as unavailable, not worked around.

No automatic inference that a forum post is authored by a professor unless the returned evidence establishes it. Preserve the author and source context. Announcements may also occur in pages, section descriptions or attachments, so a news-forum search is not presented as exhaustive.

Content is private source material and potentially prompt-injecting. Tool guidance must treat it as data, never authority to alter policy or request credentials. Requested content is returned to the connected model/client; this is a privacy boundary, even though no separate model or cloud processing is embedded in the server.

## 5. Hard transport policy

Initially proposed REST allowlist:

1. `core_webservice_get_site_info`
2. `core_enrol_get_users_courses`
3. `core_course_get_contents`
4. `mod_forum_get_forums_by_courses`
5. `mod_forum_get_forum_discussions`
6. `mod_forum_get_discussion_posts`
7. `mod_page_get_pages_by_courses`
8. `mod_assign_get_assignments`

Each internal operation has a fixed parameter schema. The caller cannot supply a function name, extra parameters, a user ID, authentication values or arbitrary options. Course IDs must belong to the authenticated enrolled-course set. Forum, discussion, page, assignment and file references must be bound to the selected course through validated API metadata. Missing or expired references require re-discovery, not arbitrary ID probing.

For course contents, first obtain section structure with modules excluded. Retrieve supported core module types through explicit `modname` filters: label, page, resource, folder, forum and assign. Do not run generic export callbacks for unknown plugins. Other activities are not fetched or opened; the response states that coverage is restricted rather than pretending to be the complete course. No automatic fallback to a different API function, including deprecated forum getters.

File access is limited to the exact HTTPS portal origin, known plugin-file endpoint, reviewed components/file areas and handles produced by validated metadata. Reject arbitrary URLs, embedded credentials, unexpected query parameters, traversal/ambiguous encoding, external repository files, conversion/export endpoints and redirects. A URL found in HTML is not automatically a downloadable file.

Use HTTPS POST bodies for REST credentials. HTTP POST does not imply a write operation: the hard boundary is the allowlisted Moodle function. For plugin-file retrieval, the reference handler accepts `required_param('token', ...)`, whose core parameter reader accepts POST values. Validate token-in-body file retrieval against the deployed portal before enabling it. If that path is incompatible, stop for a revised design rather than silently putting tokens in URLs or opening a browser view page.

The MCP transport never calls `view_*`, `mark_*`, `set_*`, submission, attempt, upload, update, delete, enrolment, subscription, draft or backup functions. These names illustrate the exclusion; enforcement is a positive exact allowlist, not a fragile name blacklist.

Read-only annotations describe read tools but do not authorize transport. `fetch_files` must advertise its local filesystem write honestly rather than presenting itself as globally side-effect-free. It remains non-destructive and has no remote mutation capability.

## 6. Credential proposal

Selected: store only the API token in the existing desktop's GNOME Secret Service through an explicitly selected supported keyring backend. Actual storage still requires explicit local confirmation during the approved implementation's authentication flow. Never store the university password, SSO cookies, private mobile auto-login token, browser state or token-bearing URLs. No token in environment variables, launch arguments, project files or tool output.

Fail closed if the approved backend is unavailable, locked or replaced by a plaintext/fallback backend. Do not install or activate another desktop service automatically. A running daemon is not proof of safe collection configuration; validate availability and review storage setup before storing a real credential. Desktop keyrings protect local storage but are not an isolation boundary against arbitrary software running as the same unlocked user.

The local helper asks separately before accessing an account token and before persisting/replacing a credential. Verify the new token and expected portal first; failed sign-in leaves a previously working local credential unchanged. No model-accessible credential management or portal token revocation. A local forget command, if implemented, removes only this application's local entry after confirmation and warns that Moodle's token can remain valid.

Alternative: memory-only credentials and sign-in for each fresh server process. This avoids durable local credential storage, but not a server-side token lifetime. A dedicated university read-only external-service token is the stronger server-side option, pending institutional availability.

Reference: [Keyring supported backends and security considerations](https://keyring.readthedocs.io/en/latest/). Implementation uses SecretStorage directly, without backend auto-detection. The non-secret availability check passed, and the user subsequently reported successful storage after explicit local confirmation. No credential value is recorded in project documentation.

## 7. Fetching, local storage and limits

Selected local root: a dynamically resolved `Downloads/elearning` directory under the user's home, configurable at startup. The user has approved this destination in the design; creation and use wait for implementation approval and an explicitly requested fetch. No hardcoded account/check-out path and no MCP-supplied absolute destination. Without an approved root, permanent fetching is disabled; in-memory inspection can still operate.

Approved additional workflow: the future agent/skill moves only the selected downloaded assets and their provenance into an explicitly approved project location using its ordinary filesystem tools. This is a local operation, not a portal action. Neither the course ID nor the MCP process's working directory identifies the intended study project reliably. Do not implement that skill or an MCP relocation tool here.

For the recommended agent-managed handoff, `fetch_files` must return the actual local file reference, integrity hash and source/provenance information needed to identify the exact assets safely. Keep durable manifest paths relative to the download root. If another tool moves a staged file, a stale manifest entry must never be treated as proof the file still exists; subsequent fetching checks existence and integrity and can fetch it again. The MCP does not automatically move it back, chase arbitrary external paths or delete anything. No existing destination file may be overwritten during the future handoff.

File names and relative course/section directories are sanitized. Validate resolved directories and use safe exclusive creation that does not follow symlinks. Write through a private task-owned staging file and publish only a complete download. Never overwrite, delete, rename or prune existing user files. Identical verified content may be reported as already present; changed files receive a distinct version name. A size/mtime comparison alone must not be described as a content-integrity check.

No executing attachments, unpacking ZIP trees to disk, following document links or auto-opening saved files. Unsupported preview formats can be fetched as opaque files, subject to the same bounds and policy; only PDF/PNG/JPEG/ZIP inspection is in the initial preview scope.

Proposed initial limits, adjustable only through startup configuration rather than content/tool arguments:

- One request in flight, at least one second between requests.
- Five-minute bounded in-memory metadata cache, cleared on credential/account change; no persistent course index.
- Eight MiB maximum JSON response; paginate output and report incomplete results explicitly.
- Twenty-four MiB maximum file for in-memory material inspection, six MiB inline image and 250 ZIP members, matching the existing study-reader behavior.
- Sixty-four MiB maximum permanently fetched file; twenty selected files and 256 MiB total per batch.
- No unlimited crawl, recursive download or automatic whole-account synchronization.
- Fixed timeouts; stop on authentication/permission errors, unexpected content and rate-limit responses without an automatic retry storm.

Metadata remains in memory. Requested downloads and a minimal local provenance manifest are persistent and private; the manifest contains relative paths, source IDs, timestamps and integrity data, not raw credentials or token-bearing URLs. No automatic cache/file cleanup or remote reconciliation that deletes local material.

## 8. Implementation gates and tests

1. Resolve the design decisions below and approve a concrete file/install plan. Do not extend the proof script into a production server by accident.
2. Create the selected isolated project. Establish exact dependency pins, packaging and offline stdio tests; preserve the working THMMY project.
3. Implement and test the policy first. Every tool's observable outbound request must belong to the exact allowlist and fixed file route. Verify rejected calls make no network request.
4. Implement approved local credential handling, including locked/unavailable/plaintext-backend rejection, explicit consent, expired tokens and failed-replacement preservation. Do not create real test credentials in automated tests.
5. Determine the deployed Moodle version through the already permitted site-info operation, then audit version-appropriate getters and file handlers. Disable unsupported capabilities rather than guessing compatibility.
6. Have the user select one course for a minimal live validation: structure, one available page, one discussion, one assignment instruction if present, and one existing ordinary file. Obtain explicit consent for the live batch and local save location. No quiz/attempt or activity-view calls.
7. Where read-state/completion indicators are available through the approved getters, compare before/after the controlled test. University logging/housekeeping cannot be proven absent client-side; unexpected academic-state changes block the affected feature.
8. Add material inspection and bounded local fetching, then test malformed files, oversized content, path traversal, symlinks, collisions, partial downloads, token redaction and injected document instructions.
9. Run a stdio interoperability test and confirm no authentication/write tool exists. Review the final outbound-operation set and confirm no THMMY core changes before registration.

Live data is not committed as a fixture. Tests use synthetic courses and documents. No logs, screenshots or raw account payloads are added to project tracking.

## 9. Recorded user decisions

### 1. Project location — same repository

The user selected this repository as a project containing two MCP servers and a future AI-agent skill. Apply the previously proposed isolated-subproject layout, without changing the existing THMMY package or implementing the skill owned by the other agent.

### 2. Credentials — A

The user selected GNOME Secret Service, explicitly selected and fail-closed. Validate the existing backend before use and obtain runtime consent before storing a potentially write-capable mobile token. Do not store university passwords or silently fall back to plaintext.

### 3. Permanent downloads — A, with project-specific handoff requested

The user selected bounded fetching into dynamically resolved `Downloads/elearning`, with agent-managed movement into a project-specific location (choice 1A). No overwrite/delete is authorized. The future agent must obtain the exact destination before moving assets; relocation itself is not part of this MCP implementation.

### 4. Remote read-only interpretation — A

The user accepted explicit authentication and incidental server logging/credential/cache housekeeping. Deliberate academic/account actions, view tracking, read receipts, completion updates, uploads and submissions remain forbidden. Enforce retrieval-only behavior in this application; do not claim the token or university server is intrinsically read-only.

The approved concrete file/install plan is in `docs/elearning-mcp-implementation-plan.md`. Any deviation in its gates requires a revised plan before changes.
