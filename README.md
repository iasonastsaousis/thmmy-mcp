# THMMY MCP

This repository contains two independent local MCP integrations:

- **THMMY MCP**, documented below: forum discussions and exam/study-material research.
- **[AUTh e-learning MCP](integrations/elearning-mcp/README.md)**: enrolled-course sources and selected local file fetching, with no portal action tools. It has its own package and environment; do not reinstall the root environment to use it.

A future AI-agent skill will coordinate these sources and user-approved local asset organization. Its implementation is out of the current MCP work's scope; [the handoff contract](docs/agent-skill-handoff.md) is available for that work. The existing THMMY commands and distribution name remain unchanged.

A local, read-only MCP server for studying AUTh Electrical and Computer Engineering courses. An agent can look up a course, follow past-exam discussions, read student explanations and inspect the actual exam pages. It fetches material on demand.

## Run with Codex

Use Python 3.11+ and install Poppler's `pdfinfo`, `pdftotext` and `pdftoppm` for PDF support. The forum tools work without Poppler.

From the project directory, create the environment once. Skip this step if the project already has a working `.venv/bin/thmmy-mcp`.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -e .
```

[Register the local server with Codex](https://developers.openai.com/codex/mcp/) and start a new session.

```sh
codex mcp add thmmy -- "$PWD/.venv/bin/thmmy-mcp"
```

For another MCP client, choose stdio and supply the absolute path to the same executable with no arguments. The process needs network access to `www.thmmy.gr`. Its standard output is reserved for MCP.

Try asking the agent in Greek or English.

> Χρησιμοποίησε το THMMY για τα Ηλεκτρικά Κυκλώματα Ι του τρέχοντος προγράμματος. Έχω 6 ώρες. Σύγκρινε τρεις εξεταστικές, βρες ποιες μέθοδοι επαναλαμβάνονται και δώσε μου μία άσκηση για κάθε μέθοδο. Ξεχώρισε τα θέματα που είδες από όσα λένε οι φοιτητές και δώσε πηγές.

> Find a past problem involving Thévenin. Show the original diagram, ask me for the next step, and wait before showing the solution. Check any forum advice against the circuit equations.

Clients that support MCP prompts can use `study_guide(course, goal)`. It asks the agent to check the current syllabus, identify repeated questions across distinct sessions, verify student solutions and explain the uncertainty in lower-priority recommendations.

## Member-only exams

Public threads work immediately. To access course downloads, run this once in a private local terminal from the project directory.

```sh
.venv/bin/thmmy-mcp --login
```

Enter your **THMMY forum username and password**. The password prompt hides your input. The helper submits the login form over HTTPS, requests a 30-day session and checks that Downloads recognizes you as signed in. It saves only the session cookies. Failed verification leaves the previous session file intact.

Keep the MCP launch command unchanged. The server picks up the session on the next request. Ask your agent to run `browse_downloads` and check that `guest` is false and the expected course folders appear. Access depends on your account permissions. Run `--login` again when the session expires.

If sign-in requires a browser, log in at [THMMY](https://www.thmmy.gr/smf/index.php). In browser developer tools, open Network, reload the page and select the main `index.php` request. Copy the Cookie request header value. Run `.venv/bin/thmmy-mcp --set-cookie` locally and paste the `name=value` pairs at the hidden prompt. Omit the `Cookie:` label. Keep passwords and cookies out of chat, command arguments, screenshots and source control.

The helper saves the cookie in plain text at `~/.config/thmmy-mcp/cookie` with owner-only permissions on POSIX. To choose another location, set `THMMY_COOKIE_FILE` for both setup and the server. Remove the default file to return to guest mode. Changing the cookie clears cached responses on the next request.

Only use this with trusted clients and your own account. The tools can return member content to the connected agent. Only the interactive `--login` command submits a form. The MCP tools send GET requests to the THMMY site only. They do not follow redirects, post messages, execute attachments or save course files to disk. The site may record views and downloads. Respect the forum's access rules and avoid bulk retrieval.

## How agents can investigate a course

| Tool | How to use it |
| --- | --- |
| `find_courses` | Try Greek words or initials such as `ΣΑΕ`, optionally with a semester. Check the returned hierarchy for ΠΠΣ, older boards and exam subboards. |
| `browse_board` | Set `include_resources=true` on the first page to look for download categories in a general information thread. Also check subboards, announcements and syllabus threads. |
| `read_topic` | Read a page of dated posts with permalinks. Start at the topic's `last_offset` for recent replies. Turn on `include_quotes` if context is missing. |
| `search_posts` | Search back through up to five pages per call, starting at an offset. Use short Greek stems and follow `resume_offset` to continue. Read surrounding posts before relying on a match. |
| `browse_downloads` | Browse the root or a category from a post. Follow subfolders. Filter titles and descriptions using words or a year. |
| `read_material` | Supply the file ID and 1-based page. Include the topic ID for post attachments only. Use `render=true` for formulas or figures. For ZIPs, choose a returned member index. |

Board and folder filters apply to the requested page. Follow `next_offset` and `previous_offset` from the site. Offsets are item positions, not page numbers. A course information post can be outdated or missing. Check adjacent threads and the download tree when needed.

PDF text is extracted one page at a time. Pages without extractable text return an image for a vision-capable agent. PNG and JPEG files are supported. ZIP contents stay in memory. Other formats require opening the source link independently. Limits include 24 MiB per file, 6 MiB per standalone image and 250 ZIP members. The server spaces network requests at least one second apart and caches responses in memory for five minutes.

## Tests

```sh
.venv/bin/python -m unittest discover -v
```

The tests use synthetic forum pages and an offline MCP child process. They require no account or internet access.
