# THMMY MCP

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

Public threads work immediately. The guest download tree omits most course materials. To use your own account, sign in at [THMMY](https://www.thmmy.gr/smf/index.php) and verify that you can open a course download in your browser.

1. Open browser developer tools on THMMY. In Network, reload the page and select the main `index.php` request. In Request Headers, locate the Cookie header.
2. Run the following in a private local terminal. Paste the forum login cookie as `name=value` at the hidden prompt. If the forum needs multiple cookies, separate the pairs with `; `. Omit the `Cookie:` label. Keep the cookie out of chat, command arguments, screenshots and source control.

   ```sh
   .venv/bin/thmmy-mcp --set-cookie
   ```

3. Ask the agent to run `browse_downloads` and check that `guest` is false and course folders appear. Repeat setup after the session expires.

The helper saves the cookie in plain text at `~/.config/thmmy-mcp/cookie` with owner-only permissions on POSIX. To choose another location, set `THMMY_COOKIE_FILE` for both setup and the server. Remove the default file to return to guest mode. Changing the cookie clears cached responses on the next request.

Only use this with trusted clients and your own account. The tools can return member content to the connected agent. They accept numeric IDs and send GET requests to the THMMY site only. They do not follow redirects, post messages, execute attachments or save course files to disk. The site may record views and downloads. Respect the forum's access rules and avoid bulk retrieval.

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
