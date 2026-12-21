# E-learning MCP implementation plan

## Status and scope

Implementation approved by the user with relocation choice 1A. Design selections are recorded in `elearning-mcp-design.md`. Real credential storage, the first live content batch and client registration remain separate approval gates.

Current status: implementation, isolated installation, offline checks and the approved selected-course live validation are complete for the capabilities available in that course. Stored-credential use and token-in-body PDF retrieval succeeded. Published pages, substantive assignment instruction text and read/completion-state comparisons could not be validated from the selected course. Client registration remains pending explicit approval.

- Keep both MCPs in this repository.
- Preserve the existing THMMY package, root Python manifest, working environment and running processes.
- Add e-learning as an independently packaged subproject at `integrations/elearning-mcp`.
- Use GNOME Secret Service for the API token, with runtime consent and no plaintext fallback.
- Fetch selected files into dynamically resolved `Downloads/elearning` under the user's home.
- Enforce READ AND FETCH ONLY in the portal, allowing explicit authentication and incidental server housekeeping as selected by the user.
- Leave the future AI-agent skill to the other agent.

## Approved local-relocation choice

### A — Agent-managed handoff, approved, long-term-best

The MCP fetches files and returns exact local references, integrity data and provenance. The future agent/skill moves only those selected assets into the project destination approved by the user, using its local filesystem tools. It must not overwrite existing files. The future skill can organize both MCPs' outputs without putting general file-management authority inside the e-learning server.

This implementation provides and documents the handoff contract, but does not implement the future skill or move real assets. A later fetch must detect a missing staged file instead of trusting an old manifest entry.

### B — MCP-managed relocation, not selected

Add a local relocation tool restricted to this MCP's verified downloaded assets and explicitly configured project roots. This would require additional destination configuration, ownership/integrity validation, collision handling and cross-filesystem move semantics. It would be a larger local-filesystem capability and needs a revised detailed design before implementation. Arbitrary destination paths would remain forbidden.

## Exact proposed file changes for choice A

New subproject files:

- `integrations/elearning-mcp/pyproject.toml`: independent packaging and executable declarations.
- `integrations/elearning-mcp/README.md`: installation, authentication, read/fetch boundaries, tool usage, output handoff and limitations.
- `integrations/elearning-mcp/src/elearning_mcp/__init__.py`.
- `integrations/elearning-mcp/src/elearning_mcp/__main__.py`.
- `integrations/elearning-mcp/src/elearning_mcp/server.py`: the ten proposed stdio tools, no action/credential tool.
- `integrations/elearning-mcp/src/elearning_mcp/policy.py`: immutable positive operation and parameter allowlists.
- `integrations/elearning-mcp/src/elearning_mcp/client.py`: fixed-origin authenticated reads, size/rate bounds and memory cache.
- `integrations/elearning-mcp/src/elearning_mcp/credentials.py`: explicitly selected Secret Service backend, fail-closed errors and safe replacement.
- `integrations/elearning-mcp/src/elearning_mcp/auth.py`: explicit local sign-in and separate account-access/storage consent.
- `integrations/elearning-mcp/src/elearning_mcp/content.py`: course-bound discovery, normalized content, citations and opaque file handles.
- `integrations/elearning-mcp/src/elearning_mcp/materials.py`: independent bounded material inspection; no THMMY runtime import.
- `integrations/elearning-mcp/src/elearning_mcp/downloads.py`: confined local saves, immutable versions and provenance.
- `integrations/elearning-mcp/tests/__init__.py`.
- `integrations/elearning-mcp/tests/test_policy.py`.
- `integrations/elearning-mcp/tests/test_client.py`.
- `integrations/elearning-mcp/tests/test_credentials.py`.
- `integrations/elearning-mcp/tests/test_auth.py`.
- `integrations/elearning-mcp/tests/test_content.py`.
- `integrations/elearning-mcp/tests/test_materials.py`.
- `integrations/elearning-mcp/tests/test_downloads.py`.
- `integrations/elearning-mcp/tests/test_stdio.py`.
- `docs/agent-skill-handoff.md`: interface contract for the other agent, not an actual skill.

Existing files to update:

- Root `README.md`: explain the two-MCP repository and link the new subproject while preserving working THMMY instructions. State that the future skill is out of this implementation's scope.
- The design, authentication-proof and implementation-plan documents: record approved decisions, gates and sanitized validation outcomes.
- `.gitignore` only if a new generated artifact needs coverage not already provided by `.venv/`, `.tmp/` and `*.egg-info/` patterns.

Do not move/rename/delete existing source, change the root distribution name, create the future skill, commit unrelated files or register a new server in client configuration automatically.

## Install and runtime changes requiring approval

- Create only the subproject's own `.venv` and ignored runtime directories.
- Install runtime dependencies for MCP, HTTP/HTML parsing and supported Secret Service access into that environment only. Record exact compatible pins before installation. Authentication-only Playwright remains separate from normal MCP execution and retains the proven browser version unless a newly approved plan changes it.
- Do not update the existing root `.venv`, install system packages, change network rules or restart any service.
- Keep browser scratch at repository-level `.tmp/`, with short unique private directories and the socket byte-length guard. The deeper integration path is not a suitable default for Chromium's socket directory.
- Derive and validate paths from package/repository metadata, not a developer account or fixed checkout path. Fail clearly if the approved repository/runtime root cannot be resolved.
- Validate the existing Secret Service without enumerating unrelated credentials or creating a test secret. Store a real token only when the user explicitly confirms in the local authentication flow.
- Create the approved local download root only for an explicitly requested fetch. No academic portal mutation, remote credential revocation, actual asset relocation or client configuration change is included.

## Execution and validation order

1. Record the approved implementation plan and relocation choice before code changes.
2. Implement the positive policy and offline tests before enabling portal content requests.
3. Implement independent packaging, client, credential/authentication boundaries and content tools.
4. Implement material inspection and bounded local fetching, including tests for an externally moved staged file, symlinks, collisions, partial downloads and provenance integrity.
5. Run the existing 47 tests, the isolated subproject suite, negative network-policy tests and offline stdio interoperability checks. Use synthetic data, not real account payloads, as fixtures.
6. Smoke-test only a blank sandboxed browser and the credential-free event-handling regression before another account test.
7. Ask the user to run explicit sign-in, authorize token access and choose whether to save it to the approved Secret Service.
8. Identify the deployed Moodle release and audit its version-specific read/file paths before enabling new content operations. Missing capabilities or incompatible semantics stop the affected feature; no browser/action fallback.
9. Request one user-selected course and approve the bounded live read/fetch batch before account content is retrieved or saved. The existing token proof does not authorize an account-wide crawl.
10. Document sanitized outcomes and provide registration instructions; do not register or commit without approval.

## Implementation dependency baseline

- Runtime: `mcp==1.30.0`, `requests==2.34.2`, `beautifulsoup4==4.15.0`, `SecretStorage==3.5.0`.
- Authentication extra: `playwright==1.66.1`, preserving the tested browser/API version.
- The first three runtime versions match the existing tested environment; they will be installed only into the integration's own environment. The existing environment will not be modified.
- Use SecretStorage directly against the existing Secret Service default collection, without backend auto-detection, plaintext fallback, collection creation or service activation. This implements the selected GNOME Secret Service storage; it is not a change of credential provider.
- A missing, locked or ambiguous collection/credential fails closed. Inspect only this application's credential attributes, never enumerate unrelated secrets.

## Acceptance criteria

- THMMY remains independently runnable and unchanged in behavior.
- E-learning has only the documented read/fetch tools and exact outbound allowlist; forbidden operations make no network request.
- No model-driven login, credential disclosure, plaintext fallback, arbitrary URL fetching or automatic activity-view call exists.
- Local fetches are bounded, confined and non-destructive; missing files after an external handoff cannot cause false already-present results.
- The future skill has a documented output/provenance contract, but no skill implementation or ownership conflict is introduced.
- University logging and token bookkeeping limitations are explicit. Unsupported academic side effects or compatibility failures stop implementation for renewed approval.

## Verification outcomes

- The existing root suite passes all 47 tests, including the previous authentication proof. THMMY source, root package manifest and root environment were not changed.
- The integration's installed environment passes all 52 tests, including a real offline stdio child process exposing exactly ten tools. Only `fetch_files` advertises a local write; no authentication or portal-action tool is exposed.
- Tests cover the exact eight-read allowlist, fixed file routes, course/account-bound references, unknown plugin rejection, release gating, redirect/error handling, actual response byte limits, request spacing and token redaction.
- Local-fetch tests cover safe exclusive publication, symlink rejection, collisions, partial batches, provenance failure, moving both files and asset-only moves that leave an old sidecar behind. Existing assets/provenance are preserved and a missing staged asset is fetched anew.
- Auth tests preserve separate account-access and storage confirmations, failed-verification preservation, live browser location reads and the repository-level short runtime root.
- Installation succeeded solely in `integrations/elearning-mcp/.venv`; dependency checks report no broken requirements. The existing matching Playwright browser was reused, not replaced.
- The installed helper passes a sandbox-requested blank-page check and the credential-free stale-cache/live-location event regression. No university request was made by these checks.
- The non-secret Secret Service check reports an existing available, unlocked default durable collection. This check read no application credential, created no item/collection and did not verify at-rest protection.
- No real credential was saved, no live course content/file was fetched, no asset was relocated, no client configuration was changed and no commit was created during implementation.

## User-run authentication/storage result and release review

- The user supplied a sanitized successful helper result after separately confirming account access and durable storage. The helper reported `token_saved: true`; no credential value was supplied in chat or recorded here. This result is user-reported, not a separate read-back of the stored credential by this investigation.
- Reported release: `4.5.14 (Build: 20260914)`, matching the [upstream v4.5.14 version declaration](https://github.com/moodle/moodle/blob/v4.5.14/version.php).
- All eight selected read operations and file-download capability were advertised. Actual content and file retrieval still report untested.
- Compared all eight getter implementations in tag `v4.5.14` to the previously reviewed `MOODLE_405_STABLE` implementations; the relevant method bodies matched. Reviewed the exact-tag resource/folder/page/forum/assignment file handlers and the request-parameter reader as well. The selected file handlers matched the prior branch; legacy housekeeping caveats remain.
- The exact-tag [page](https://github.com/moodle/moodle/blob/v4.5.14/mod/page/db/services.php) and [forum](https://github.com/moodle/moodle/blob/v4.5.14/mod/forum/db/services.php) definitions retain the separation between getters and excluded stateful view calls. The [file entry point](https://github.com/moodle/moodle/blob/v4.5.14/webservice/pluginfile.php) and [parameter reader](https://github.com/moodle/moodle/blob/v4.5.14/lib/classes/param.php) support the proposed token-in-body path at the upstream-code level; deployment behavior remains to be tested.
- This review used public upstream sources only. It did not load the saved token, query the university account or fetch course material. Matching a reported upstream version does not prove that the university has no customizations.

Next user step: identify one course and explicitly approve the bounded live read/fetch validation before content access or registration. No real asset relocation or client registration is authorized by the authentication result alone.

## Approved first live validation

The user selected one enrolled course in chat and approved validation option 2A. Scope: identify only that course, retrieve its reviewed structure and available published page/announcement-discussion/assignment instructions, and fetch at most one existing PDF of at most 24 MiB into the approved local download root. Some getters return lists internally; scope remains within that one course. Compare available read/completion indicators where feasible. No portal action/view endpoint, overwrite, asset relocation, credential change, client registration or account-wide crawl is authorized. Stop on unexpected errors or academic-state changes. Do not write real course content or account payloads into project tracking or test fixtures.

## First live validation outcomes

- The stored application credential was loaded successfully and used to identify one unique enrolled-course match for the user's selection. The release remained Moodle 4.5.14.
- Reviewed course-structure retrieval and paginated local output succeeded. Unknown module exporters were not enabled or opened.
- News-forum discovery, discussion retrieval and post retrieval succeeded. No view or mark-read operation was called.
- The assignment getter returned metadata and deadlines successfully. The chosen assignment's returned instruction/activity strings were empty; this is not evidence that substantive assignment-instruction content has been validated or that no instructions exist elsewhere.
- No Moodle page activity was returned in the selected course, so the page getter was not exercised live. It retains source-review and offline-test coverage only.
- Exactly one ordinary existing PDF was fetched using a credential in the POST body, not the URL, and saved through the non-overwriting local publisher with its provenance sidecar. Actual bytes were below the approved 24 MiB limit. No second file was fetched and no asset was moved.
- Local-only checks confirmed the saved PDF and sidecar agree on byte count and SHA-256 integrity, both have owner-only file permissions, and the PDF is valid for local inspection. First-page text extraction and page-count inspection succeeded without another portal request. No PDF text or raw payload is recorded here.
- Fresh allowed reads were made for the after-snapshot, rather than relying on cached results. This course exposed no completion-state indicators and the selected forum was not tracked; no usable post-read indicators were returned. A before/after academic-state comparison was therefore unavailable. Do not describe this result as proof that no portal state changed.
- No deliberate academic/account mutation, activity-view request, overwrite, remote credential change, asset relocation, client registration or commit was performed. Normal server-side logging/token/cache/legacy-housekeeping caveats still apply.
- Raw account/course payloads and private document text remain outside repository tracking. The downloaded asset's provenance is stored beside the asset in the separately approved download root.

Next step: obtain explicit client-registration approval, or request a separately approved course containing the still-untested content types if broader live coverage is desired. Registration does not authorize an account-wide crawl or any portal action.

## Approved development checkpoint

- The user approved choice A: a surgical development-checkpoint commit and a normal, non-force push from `master` to `origin/master`. This is not a production-release or cross-platform compatibility claim.
- Include only the independently packaged integration and its tests, the authentication proof and its tests/dependency file, the four e-learning/handoff documents, root README and `.gitignore`. Stage the thirty approved files explicitly.
- Exclude the separately maintained skill and its development document, all credentials, downloaded course assets, browser installations, environments and scratch data. Do not modify client registration or unrelated work.
- Subsequent user-requested live fetching completed the selected lecture-note folder's eight PDFs and eight PowerPoint files. Existing identical content was preserved; saved files and provenance passed integrity checks. No real filenames, account payloads or document contents are recorded here.
- Immediately before this checkpoint, all 47 root tests and 52 integration tests passed again, and the integration dependency-consistency check passed. The remote branch matched the local starting commit. The repository reported no GitHub Actions workflows or runs at preflight.
- Remaining limitations: no clean-machine or second-account reproduction, no full transitive dependency lockfile, no established Windows/macOS support, no registered-client live session, and the previously documented unavailable page/instruction/state-indicator live checks. Fresh-machine setup documentation still needs refinement before presenting this as a reproducible release.
