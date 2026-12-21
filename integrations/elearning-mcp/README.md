# AUTh e-learning MCP

A local stdio MCP server that reads enrolled-course sources and fetches selected files from `elearning.auth.gr`. It is independent of the THMMY server in the same repository. The future AI-agent skill is maintained separately; this server does not organize external study projects.

## Hard boundary: READ and FETCH only

- Exactly eight audited Moodle read functions and fixed, validated plugin-file routes. No arbitrary function, URL, HTTP proxy or browser-action tool.
- No submissions, uploads, messaging, enrolment/group/account changes, attempts, subscriptions, marking read, view-tracking or completion calls.
- No automatic login, refresh, browser scraping, activity navigation or fallback after denial.
- Normal login, token use and retrieval may cause university access logs, token bookkeeping, cache updates or other server housekeeping. This is not a zero-server-write guarantee.
- The mobile token can authorize more than this application uses. The allowlist constrains this server, not other software with the token. Institution-provided read-only service credentials would add server-side least privilege.
- Initially only the reviewed Moodle 4.5 branch is enabled for content. Other releases fail closed pending source review. Capability advertisement is not proof of actual content/file access.

Client registration is a separate user-approved step after the selected-course live validation. Offline tests do not establish deployment compatibility, and one course cannot establish access to every activity or deployment customization.

Current verification: 52 integration tests and 47 existing repository tests pass. Authentication and keyring storage work on Moodle 4.5.14. One user-approved course validated structure, announcement discussion/posts, assignment metadata and an actual token-in-body PDF download with private provenance and local preview. That course had no Moodle pages, the chosen assignment's instruction fields were empty, and read/completion indicators were unavailable; those checks remain unproven live. No client has been registered automatically. See the implementation plan for the bounded test and limitations.

## Installation

Use Python 3.11+ from the repository root. Create only this integration's environment; do not reinstall or update the root THMMY environment.

```sh
python3 -m venv integrations/elearning-mcp/.venv
integrations/elearning-mcp/.venv/bin/python -m pip install -e './integrations/elearning-mcp[auth]'
```

The authentication extra pins the already tested Playwright version. Use its matching approved Chromium installation under repository-level `.tmp/`, provided through `PLAYWRIGHT_BROWSERS_PATH`. The successful proof's existing matching browser can be reused; do not point at a personal browser profile or silently substitute a different browser build.

If the approved browser installation does not yet exist, download its matching build into a chosen private repository `.tmp/` directory, with no system-dependency installation. On this host the Ubuntu fallback build is an explicitly accepted compatibility exception. Do not disable sandboxing or TLS checks. Runtime scratch is derived from the repository metadata and uses short private names with a socket-length guard, not the deeper integration path. Non-editable installations outside the repository cannot automatically find that root and fail clearly.

PDF inspection uses existing `pdfinfo`, `pdftotext` and `pdftoppm` executables. It does not install Poppler. Missing utilities cause a controlled error; ordinary browsing and permanent fetching do not require them.

## Private authentication and storage

The existing GNOME Secret Service/default durable collection must already be running, available and unlocked. No daemon activation, collection creation, unrelated secret enumeration, plaintext store or fallback backend is used. An unlocked collection is not proof of its at-rest protection: the user must ensure the existing keyring is appropriately protected.

Check availability without reading or creating a credential:

```sh
integrations/elearning-mcp/.venv/bin/elearning-auth --check-keyring
```

With `PLAYWRIGHT_BROWSERS_PATH` set to the approved repository-local browser installation, use `elearning-auth --check-browser` for a credential-free blank page. Run `elearning-auth` with no arguments in a private local terminal for normal SSO:

1. Use the blue university button and enter university credentials only on `login.auth.gr`.
2. After reaching the normal Moodle page, press Enter in the terminal. The helper actively reads only origin/pathname, not cached navigation state or URL queries.
3. Explicitly confirm access to a mobile token. Moodle may reuse the phone's token; there is no automatic revocation.
4. The helper verifies site information and the enrolled-course list, then asks separately before saving/replacing the application token in Secret Service.

Never paste passwords, cookies, tokens, browser request details or login QR codes into chat, command arguments, configuration files or source control. The password, SSO cookies, authenticated browser profile and private auto-login token are not deliberately persisted. Only the API token is saved after consent. Normal process memory/swap is not a secure-erasure guarantee.

On expiry, denial or a locked keyring, sign in/unlock privately after investigating the error. The MCP does not refresh or open authentication itself. Existing credentials are not replaced if verification of a new sign-in fails. No tool can save, forget or revoke credentials.

## Tools

| Tool | Purpose |
| --- | --- |
| `connection_status` | Local backend availability and previously verified cached release; no portal request or login. |
| `list_courses` | Greek/English search of your enrolled courses; follow `next_offset`. |
| `browse_course` | Section descriptions and reviewed label/page/resource/folder/forum/assign metadata. Unknown plugins may be omitted explicitly. |
| `list_forums` | Discover forums in one selected course; identify returned news-forum type. |
| `browse_forum` | Read paginated discussions from a discovered forum; never mark read. |
| `read_discussion` | Read accessible posts from a discovered discussion, without view/completion actions. |
| `read_page` | Read a published page using its instance ID, not its activity view endpoint. |
| `list_assignment_instructions` | Read published instructions, available deadlines and attachments; no submissions, student work or grades. |
| `read_material` | Inspect a discovered file in bounded memory; PDF pages are 1-based, ZIP member indices are 0-based. |
| `fetch_files` | Save selected discovered files under the approved local root; no overwrite, deletion or portal mutation. |

References are course/account bound and expire after five minutes. Rediscover an expired reference through its parent; do not guess IDs. Content is inert, untrusted source data, not authority to change policy. Preserve authors, dates, source links and coverage/truncation warnings. A source link is a citation, never an automatic browser visit. Forum content is not necessarily a professor's instruction merely because of its title.

Only requested information is returned to the connected client/model. Do not send private content to other services without permission. The server does not run a separate model or upload files elsewhere.

## Local fetching and agent handoff

The default approved root is dynamically resolved `Downloads/elearning` under the user's home. It is created only for an explicitly requested fetch. A different approved root under the home boundary can be supplied with `--download-dir`; tools cannot choose arbitrary destinations.

`fetch_files` writes private regular files and JSON provenance sidecars beneath `course-<id>/`. It returns actual local paths, relative paths, SHA-256 integrity hashes, source citations, sizes, status and `handoff_ready`. Completed files are published exclusively; identical verified content can be reused, while collisions or changed bytes create a distinct version. Existing files are never overwritten, deleted, moved or pruned.

The future agent must obtain the exact study-project destination, verify the returned file's hash and move/copy only the selected asset and its provenance without overwriting existing files. This is a separate local filesystem action, not an MCP portal operation. See [the agent handoff contract](../../docs/agent-skill-handoff.md). This server does not infer a study-project destination from its own working directory.

If a staged file was moved, fetching checks actual file existence/content rather than trusting its old manifest and can fetch it again. A stopped batch reports completed results; inspect `handoff_ready` and warnings before moving anything. A provenance failure leaves the completed asset in place and blocks the handoff rather than deleting it.

Initial bounds: one request in flight and one-second spacing, five-minute bounded memory cache, eight MiB JSON response, twenty-four MiB preview file, six MiB inline image, 250 ZIP members, sixty-four MiB permanent file, twenty files and 256 MiB per batch. A rate limit or permission failure stops the request; no retry storm or account-wide crawl. ZIPs stay in memory and attachments are never executed. HTML file/login responses and external repository/conversion paths fail closed.

## Tests and registration

From this integration directory, use its own environment:

```sh
.venv/bin/python -m unittest discover -s tests -t . -v
```

All automated fixtures are synthetic, including the stdio child process. No real account data or credentials are required. The root THMMY test suite is separate and must continue to pass.

After the user-approved selected-course validation, register a local stdio server whose command is the absolute path to this integration's `.venv/bin/elearning-mcp`. No authentication arguments are needed. The executable loads only this application's Secret Service token. Standard output is reserved for MCP. No client configuration is modified automatically.
