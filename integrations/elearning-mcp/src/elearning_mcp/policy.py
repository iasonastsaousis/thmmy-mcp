"""Positive, parameter-specific policy for every authenticated network operation."""

from enum import Enum
import re
from types import MappingProxyType
from urllib.parse import parse_qsl, quote, unquote, urlsplit


ORIGIN = "https://elearning.auth.gr"
REST_URL = ORIGIN + "/webservice/rest/server.php"
SUPPORTED_BRANCHES = frozenset({"4.5"})
MODULES = frozenset({"label", "page", "resource", "folder", "forum", "assign"})
FILE_AREAS = MappingProxyType({
    "mod_resource": frozenset({"content"}),
    "mod_folder": frozenset({"content"}),
    "mod_page": frozenset({"content"}),
    "mod_forum": frozenset({"attachment", "post"}),
    "mod_assign": frozenset({"intro", "introattachment", "activityattachment"}),
})
MAX_JSON = 8 * 1024**2
MAX_INSPECT = 24 * 1024**2
MAX_FILE = 64 * 1024**2
MAX_BATCH = 256 * 1024**2
MAX_FILES = 20
PAGE_SIZE = 20
TTL = 300


class ElearningError(RuntimeError):
    """Only controlled messages, never raw HTTP/library failures, reach callers."""


class ReadOp(Enum):
    SITE = "core_webservice_get_site_info"
    COURSES = "core_enrol_get_users_courses"
    CONTENTS = "core_course_get_contents"
    FORUMS = "mod_forum_get_forums_by_courses"
    DISCUSSIONS = "mod_forum_get_forum_discussions"
    POSTS = "mod_forum_get_discussion_posts"
    PAGES = "mod_page_get_pages_by_courses"
    ASSIGNMENTS = "mod_assign_get_assignments"


def identifier(value, *, zero=False):
    if type(value) is not int or not (0 if zero else 1) <= value <= 999999999:
        raise ElearningError("Invalid identifier or pagination value.")
    return value


def token_value(value):
    if not isinstance(value, str) or not re.fullmatch(r"[a-f0-9]{32}", value):
        raise ElearningError("No valid local API token. Run elearning-auth privately; never share credentials in chat.")
    return value


def form_for(operation, parameters):
    if type(operation) is not ReadOp or not isinstance(parameters, dict):
        raise ElearningError("Network operation is outside the read-only allowlist.")
    expected = {
        ReadOp.SITE: set(), ReadOp.COURSES: {"userid"},
        ReadOp.CONTENTS: {"courseid", "sectionid", "module"},
        ReadOp.FORUMS: {"courseid"}, ReadOp.PAGES: {"courseid"}, ReadOp.ASSIGNMENTS: {"courseid"},
        ReadOp.DISCUSSIONS: {"forumid", "page"}, ReadOp.POSTS: {"discussionid"},
    }[operation]
    if set(parameters) != expected:
        raise ElearningError("Unexpected parameters are not permitted by the read-only policy.")
    result = {"wsfunction": operation.value, "moodlewsrestformat": "json"}
    if operation is ReadOp.COURSES:
        result["userid"] = str(identifier(parameters["userid"]))
    elif operation in (ReadOp.FORUMS, ReadOp.PAGES, ReadOp.ASSIGNMENTS):
        result["courseids[0]"] = str(identifier(parameters["courseid"]))
        if operation is ReadOp.ASSIGNMENTS:
            result["includenotenrolledcourses"] = "0"
    elif operation is ReadOp.CONTENTS:
        result["courseid"] = str(identifier(parameters["courseid"]))
        options = []
        module = parameters["module"]
        if module is None:
            options.append(("excludemodules", "1"))
        elif isinstance(module, str) and module in MODULES:
            options.append(("modname", module))
        else:
            raise ElearningError("Unreviewed course-module exports are not permitted.")
        if parameters["sectionid"] is not None:
            options.append(("sectionid", str(identifier(parameters["sectionid"]))))
        for i, (name, value) in enumerate(options):
            result[f"options[{i}][name]"] = name
            result[f"options[{i}][value]"] = value
    elif operation is ReadOp.DISCUSSIONS:
        result.update(forumid=str(identifier(parameters["forumid"])),
                      page=str(identifier(parameters["page"], zero=True)), perpage=str(PAGE_SIZE), sortorder="1")
    elif operation is ReadOp.POSTS:
        result.update(discussionid=str(identifier(parameters["discussionid"])), sortby="created", sortdirection="ASC",
                      includeinlineattachments="1")
    return result


def file_url(value, *, external=False):
    if external or not isinstance(value, str) or len(value) > 4096:
        raise ElearningError("External, missing or oversized file references are not supported.")
    try:
        url = urlsplit(value)
        if url.scheme != "https" or url.netloc != "elearning.auth.gr" or url.fragment:
            raise ValueError
        query = parse_qsl(url.query, keep_blank_values=True, strict_parsing=True)
        if query not in ([], [("forcedownload", "1")], [("forcedownload", "0")]):
            raise ValueError
        prefix = "/webservice/pluginfile.php/"
        if not url.path.startswith(prefix):
            raise ValueError
        pieces = []
        for piece in url.path[len(prefix):].split("/"):
            decoded = unquote(piece, errors="strict")
            if (not decoded or decoded in (".", "..") or any(c in decoded for c in "/\\")
                    or any(ord(c) < 32 or ord(c) == 127 for c in decoded)
                    or re.search(r"%[0-9a-fA-F]{2}", decoded)):
                raise ValueError
            pieces.append(decoded)
        if (len(pieces) < 5 or not pieces[0].isdigit() or int(pieces[0]) <= 0
                or pieces[1] not in FILE_AREAS or pieces[2] not in FILE_AREAS[pieces[1]]
                or not pieces[3].isdigit()):
            raise ValueError
        return ORIGIN + prefix + "/".join(quote(piece, safe="") for piece in pieces)
    except (ValueError, UnicodeError):
        raise ElearningError("File reference is outside the reviewed portal file routes.") from None


def branch_for(release):
    if not isinstance(release, str):
        raise ElearningError("Moodle did not identify its release.")
    match = re.match(r"^(\d+\.\d+)(?:[.\s+]|$)", release)
    if not match or match[1] not in SUPPORTED_BRANCHES:
        raise ElearningError("This Moodle release requires a source compatibility review before content access.")
    return match[1]
