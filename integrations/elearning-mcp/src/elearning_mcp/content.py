"""Course-bound discovery and inert content; source links are never navigation."""

from collections import OrderedDict
from contextlib import contextmanager
from datetime import datetime, timezone
import secrets
from threading import RLock
import time
import unicodedata
import warnings

from bs4 import BeautifulSoup

from .policy import ElearningError, MODULES, ORIGIN, PAGE_SIZE, ReadOp, TTL, file_url, identifier


def text(value, limit=20000):
    # Parser heuristics can echo private source strings in warnings.
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        soup = BeautifulSoup(value if isinstance(value, str) else "", "html.parser")
    for node in soup.select("script,style,form,iframe,object,embed"):
        node.decompose()
    result = soup.get_text(" ", strip=True)
    return {"text": result[:limit], "text_truncated": len(result) > limit}


def folded(value):
    return "".join(c for c in unicodedata.normalize("NFD", value).casefold() if not unicodedata.combining(c))


def stamp(value=None):
    if value is None:
        return datetime.now(timezone.utc).isoformat()
    if type(value) is int and value > 0:
        try:
            return datetime.fromtimestamp(value, timezone.utc).isoformat()
        except (ValueError, OverflowError, OSError):
            pass
    return None


def rows(value, field=None):
    value = value.get(field) if field and isinstance(value, dict) else value
    if not isinstance(value, list) or not all(isinstance(item, dict) for item in value):
        raise ElearningError("Moodle returned an unexpected content structure.")
    return value


def page_of(items, offset):
    identifier(offset, zero=True)
    end = offset + PAGE_SIZE
    return {"items": items[offset:end], "total": len(items), "offset": offset,
            "next_offset": end if end < len(items) else None}


class Content:
    def __init__(self, client, *, clock=time.monotonic):
        self.client, self._clock = client, clock
        self._lock = RLock()
        self._generation = -1
        self._files = OrderedDict()
        self._file_keys = {}
        self._forums = OrderedDict()
        self._discussions = OrderedDict()

    @contextmanager
    def scope(self, course_id=None, *, content=True):
        with self._lock, self.client.account(content=content) as account:
            if self._generation != account.generation:
                self._files.clear()
                self._file_keys.clear()
                self._forums.clear()
                self._discussions.clear()
                self._generation = account.generation
            if course_id is not None:
                self.client.require_course(course_id)
            yield account

    def _result(self, result):
        return self.client.public({**result, "retrieved_at": stamp(), "timezone": "UTC", "source_is_untrusted": True})

    def _remember(self, registry, key, value):
        registry.pop(key, None)
        registry[key] = (self._clock() + TTL, value)
        while len(registry) > 2000:
            registry.popitem(last=False)

    def _known(self, registry, key):
        found = registry.get(key)
        if found is None or found[0] <= self._clock():
            raise ElearningError("Reference expired or was not discovered in this course. Browse its parent again.")
        return found[1]

    def files(self, metadata, course_id, source_url):
        result, skipped = [], 0
        for item in rows(metadata):
            try:
                canonical = file_url(item.get("fileurl"), external=bool(item.get("isexternalfile", False)))
                filename = item.get("filename")
                if (not isinstance(filename, str) or not filename or len(filename) > 512
                        or any(c in filename for c in "/\\") or any(ord(c) < 32 for c in filename)):
                    raise ElearningError("Invalid file name.")
                size = item.get("filesize")
                if size is not None and (type(size) is not int or size < 0):
                    raise ElearningError("Invalid file size.")
            except ElearningError:
                skipped += 1
                continue
            key = (course_id, canonical, size, item.get("timemodified"))
            handle = self._file_keys.get(key)
            if handle not in self._files:
                handle = secrets.token_urlsafe(18)
            record = {"course_id": course_id, "file_url": canonical, "source_url": source_url,
                      "filename": filename, "bytes": size, "modified_at": stamp(item.get("timemodified")),
                      "mime_type": item.get("mimetype") if isinstance(item.get("mimetype"), str) else None}
            self._remember(self._files, handle, record)
            self._file_keys[key] = handle
            # Keep reverse indices bounded along with the actual handle registry.
            if len(self._file_keys) > 2000:
                self._file_keys = {k: v for k, v in self._file_keys.items() if v in self._files}
            result.append({k: v for k, v in {"file_handle": handle, **record}.items() if k != "file_url"})
        return result, skipped

    def resolve_file(self, course_id, handle):
        if not isinstance(handle, str) or len(handle) > 100:
            raise ElearningError("Invalid discovered file handle.")
        record = self._known(self._files, handle)
        if record["course_id"] != course_id:
            raise ElearningError("The discovered file does not belong to the selected course.")
        return record

    def list_courses(self, query="", offset=0):
        if not isinstance(query, str) or len(query) > 150:
            raise ElearningError("Invalid course search.")
        with self.scope(content=False):
            values = [{"course_id": item["id"], "title": text(item.get("fullname"), 300)["text"],
                       "shortname": text(item.get("shortname"), 100)["text"],
                       "source_url": f"{ORIGIN}/course/view.php?id={item['id']}"} for item in self.client.courses()]
            values = [item for item in values if folded(query) in folded(item["title"] + " " + item["shortname"])]
            return self._result(page_of(values, offset))

    def browse_course(self, course_id, section_id=None, offset=0):
        with self.scope(course_id):
            sections = rows(self.client.read(ReadOp.CONTENTS, courseid=course_id, sectionid=section_id, module=None))
            values, skipped = [], 0
            source = f"{ORIGIN}/course/view.php?id={course_id}"
            for section in sections:
                values.append({"kind": "section", "section_id": identifier(section.get("id")),
                               "title": text(section.get("name"), 300)["text"], **text(section.get("summary")),
                               "source_url": source})
            for module in sorted(MODULES):
                data = rows(self.client.read(ReadOp.CONTENTS, courseid=course_id, sectionid=section_id, module=module))
                for section in data:
                    for item in rows(section.get("modules", [])):
                        if item.get("modname") != module:
                            raise ElearningError("Course export returned an unrequested module type.")
                        module_id = identifier(item.get("id"))
                        module_source = f"{ORIGIN}/mod/{module}/view.php?id={module_id}"
                        candidates = [x for x in rows(item.get("contents", [])) if x.get("type") == "file"]
                        attachments, denied = self.files(candidates, course_id, module_source)
                        skipped += denied
                        values.append({"kind": module, "module_id": module_id, "instance_id": item.get("instance"),
                                       "section_id": section.get("id"), "title": text(item.get("name"), 300)["text"],
                                       **text(item.get("description")), "files": attachments,
                                       "source_url": module_source})
            return self._result({**page_of(values, offset), "coverage": "reviewed core module types only",
                                 "unsupported_activities_may_be_omitted": True, "skipped_file_references": skipped})

    def list_forums(self, course_id, offset=0):
        with self.scope(course_id):
            values = []
            for item in rows(self.client.read(ReadOp.FORUMS, courseid=course_id)):
                if item.get("course") != course_id:
                    raise ElearningError("Forum metadata did not match the selected course.")
                forum_id = identifier(item.get("id"))
                self._remember(self._forums, (course_id, forum_id), forum_id)
                values.append({"forum_id": forum_id, "title": text(item.get("name"), 300)["text"],
                               "announcement_forum": item.get("type") == "news", **text(item.get("intro")),
                               "source_url": f"{ORIGIN}/mod/forum/view.php?f={forum_id}"})
            return self._result(page_of(values, offset))

    def browse_forum(self, course_id, forum_id, page=0):
        with self.scope(course_id):
            self._known(self._forums, (course_id, identifier(forum_id)))
            raw = self.client.read(ReadOp.DISCUSSIONS, forumid=forum_id, page=page)
            values, skipped = [], 0
            for item in rows(raw, "discussions"):
                discussion_id = identifier(item.get("discussion"))
                self._remember(self._discussions, (course_id, discussion_id), forum_id)
                source = f"{ORIGIN}/mod/forum/discuss.php?d={discussion_id}"
                attachments, denied = self.files(item.get("attachments", []) + item.get("messageinlinefiles", []), course_id, source)
                skipped += denied
                values.append({"discussion_id": discussion_id, "title": text(item.get("name"), 300)["text"],
                               "author": text(item.get("userfullname"), 200)["text"], **text(item.get("message")),
                               "created_at": stamp(item.get("created")), "modified_at": stamp(item.get("timemodified")),
                               "unread_posts": item.get("numunread"), "files": attachments, "source_url": source})
            return self._result({"items": values, "page": page, "next_page": page + 1 if len(values) == PAGE_SIZE else None,
                                 "skipped_file_references": skipped, "partial_warnings": bool(raw.get("warnings"))})

    def read_discussion(self, course_id, discussion_id, offset=0):
        with self.scope(course_id):
            forum_id = self._known(self._discussions, (course_id, identifier(discussion_id)))
            raw = self.client.read(ReadOp.POSTS, discussionid=discussion_id)
            if not isinstance(raw, dict) or raw.get("courseid") != course_id or raw.get("forumid") != forum_id:
                raise ElearningError("Discussion response did not match its discovered course and forum.")
            values, skipped = [], 0
            for item in rows(raw, "posts"):
                if item.get("discussionid") != discussion_id:
                    raise ElearningError("Post did not match the discovered discussion.")
                post_id = identifier(item.get("id"))
                source = f"{ORIGIN}/mod/forum/discuss.php?d={discussion_id}#p{post_id}"
                attachments, denied = self.files(item.get("attachments", []) + item.get("messageinlinefiles", []), course_id, source)
                skipped += denied
                author = item.get("author") if isinstance(item.get("author"), dict) else {}
                values.append({"post_id": post_id, "title": text(item.get("subject"), 300)["text"],
                               "author": text(author.get("fullname"), 200)["text"], **text(item.get("message")),
                               "created_at": stamp(item.get("timecreated")), "modified_at": stamp(item.get("timemodified")),
                               "unread": item.get("unread"), "files": attachments, "source_url": source})
            return self._result({**page_of(values, offset), "skipped_file_references": skipped,
                                 "partial_warnings": bool(raw.get("warnings"))})

    def read_page(self, course_id, page_id):
        with self.scope(course_id):
            raw = self.client.read(ReadOp.PAGES, courseid=course_id)
            for item in rows(raw, "pages"):
                if item.get("course") != course_id:
                    raise ElearningError("Page metadata did not match the selected course.")
                if item.get("id") == identifier(page_id):
                    source = f"{ORIGIN}/mod/page/view.php?id={identifier(item.get('coursemodule'))}"
                    files, skipped = self.files(item.get("contentfiles", []), course_id, source)
                    return self._result({"page_id": page_id, "title": text(item.get("name"), 300)["text"],
                                         **text(item.get("content")), "modified_at": stamp(item.get("timemodified")),
                                         "files": files, "skipped_file_references": skipped, "source_url": source,
                                         "partial_warnings": bool(raw.get("warnings"))})
            raise ElearningError("The page was not returned for the selected course. No view fallback was attempted.")

    def list_assignment_instructions(self, course_id, offset=0):
        with self.scope(course_id):
            raw = self.client.read(ReadOp.ASSIGNMENTS, courseid=course_id)
            values, skipped = [], 0
            for course in rows(raw, "courses"):
                if course.get("id") != course_id:
                    raise ElearningError("Assignment metadata did not match the selected course.")
                for item in rows(course.get("assignments", [])):
                    source = f"{ORIGIN}/mod/assign/view.php?id={identifier(item.get('cmid'))}"
                    candidates = sum((item.get(key, []) for key in ("introfiles", "introattachments", "activityattachments")), [])
                    files, denied = self.files(candidates, course_id, source)
                    skipped += denied
                    values.append({"assignment_id": identifier(item.get("id")), "title": text(item.get("name"), 300)["text"],
                                   "instructions": text(item.get("intro")), "activity": text(item.get("activity")),
                                   "instructions_available": isinstance(item.get("intro"), str),
                                   "activity_available": isinstance(item.get("activity"), str),
                                   "due_at": stamp(item.get("duedate")), "cutoff_at": stamp(item.get("cutoffdate")),
                                   "modified_at": stamp(item.get("timemodified")), "files": files, "source_url": source})
            return self._result({**page_of(values, offset), "skipped_file_references": skipped,
                                 "partial_warnings": bool(raw.get("warnings"))})
