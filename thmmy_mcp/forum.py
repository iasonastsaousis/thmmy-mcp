"""Parse course navigation, board listings, discussion pages and download folders."""

import re
import unicodedata
from urllib.parse import unquote, urljoin, urlsplit

from bs4 import BeautifulSoup

from .client import BASE, ThmmyError


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFD", text.casefold())
    text = "".join(c for c in text if not unicodedata.combining(c))
    return " ".join(re.findall(r"[^\W_]+", text.replace("ι", "i")))


def matches(query: str, text: str) -> bool:
    words = normalize(text).split()
    return all(
        term in words if term in {"i", "ii", "iii", "iv"} else any(term in w for w in words)
        for term in normalize(query).split()
    )


def label(node) -> str:
    return " ".join(node.stripped_strings) if node else ""


def courses(soup: BeautifulSoup, query: str, semester: int | None) -> list:
    # The SMF jump menu is the full tree. The forum index only shows two levels.
    options = soup.select("#jumpto option[value]")
    if not options:
        raise ThmmyError("Course navigation missing. Check the forum layout or login.")
    section = ""
    parents = []
    results = []
    for option in options:
        value, title = option["value"], label(option)
        if value.startswith("#"):
            section = title if value in {"#1", "#4", "#5", "#6"} else ""
            parents.clear()
            continue
        board = re.fullmatch(r"\?board=(\d+)\.0", value)
        indent = re.match(r"(=+)> *(.*)", title)
        if not (section and board and indent):
            continue
        depth = len(indent[1]) // 2
        name = indent[2].strip()
        parents[depth:] = [name]
        if depth == 0:
            continue
        term = re.match(r"(\d+)", parents[0])
        number = int(term[1]) if term else None
        if semester and semester != number:
            continue
        # Include nested exam boards and keep old curricula identifiable.
        acronym = "".join(word[0] for word in name.split() if word[0].isupper())
        if matches(query, f"{name} {acronym}"):
            results.append({
                "board_id": int(board[1]), "title": name, "semester": number,
                "path": " / ".join([section, *parents[:-1]]), "url": BASE + value[1:],
            })
    return results


def offsets(links, prefix: str) -> list[int]:
    found = set()
    for link in links:
        match = re.search(re.escape(prefix) + r"(\d+)", link["href"])
        if match:
            found.add(int(match[1]))
    return sorted(found)


def navigation(soup, prefix: str, offset: int) -> dict:
    pages = offsets(soup.select("a.navPages[href]"), prefix)
    return {
        "offset": offset,
        "previous_offset": max((p for p in pages if p < offset), default=None),
        "next_offset": min((p for p in pages if p > offset), default=None),
        "last_offset": max([offset, *pages]),
    }


def board(soup: BeautifulSoup, board_id: int, offset: int, query: str) -> dict:
    prefix = f"board={board_id}."
    children = [
        {"board_id": int(link["name"][1:]), "title": label(link)}
        for link in soup.select("a[name][href]") if re.fullmatch(r"b\d+", link["name"])
    ]
    topics = []
    for link in soup.select('span[id^="msg_"] a[href]'):
        match = re.search(r"\?topic=(\d+)\.", link["href"])
        title = label(link)
        if not match or not matches(query, title):
            continue
        row = link.find_parent("tr")
        topic = f"topic={match[1]}."
        pages = offsets(row.select("small a[href]"), topic)
        date = row.select_one("td:last-child span.smalltext")
        topics.append({
            "topic_id": int(match[1]), "title": title,
            "pinned": bool(row.select_one('img[id^="stickyicon"]')),
            "last_activity": next(date.stripped_strings, "") if date else "",
            "last_offset": max(pages, default=0), "url": BASE + topic + "0",
        })
    if not soup.select_one("#jumpto") and not children and not topics:
        raise ThmmyError("Could not recognize this board.")
    return {
        "url": BASE + prefix + str(offset), "path": label(soup.select_one("div.nav")),
        **navigation(soup, prefix, offset), "child_boards": children, "topics": topics,
    }


def references(body, topic_id: int) -> list:
    """Only hand back canonical THMMY links, never session parameters."""
    refs = {}
    for link in body.select("a[href], img[src]"):
        try:
            url = urlsplit(urljoin(BASE, link.get("href") or link.get("src")))
        except ValueError:
            continue
        if url.hostname not in {"thmmy.gr", "www.thmmy.gr"}:
            continue
        query = unquote(url.query)
        if match := re.search(r"\bdl=(cat|item|get)(\d+)", query):
            category = match[1] == "cat"
            field = "category_id" if category else "file_id"
            target = "action=tpmod;dl=" + ("cat" if category else "item") + match[2]
            ref = {field: int(match[2])}
        elif match := re.search(r"\battach=(\d+)", query):
            target = f"action=dlattach;topic={topic_id}.0;attach={match[1]}"
            ref = {"file_id": int(match[1]), "topic_id": topic_id}
        elif match := re.search(r"\b(topic|board)=(\d+)(?:\.(?:msg)?\d+)?", query):
            target = match[0]
            ref = {match[1] + "_id": int(match[2])}
        else:
            continue
        refs[target] = {**ref, "title": label(link)[:180], "url": BASE + target}
    return list(refs.values())


def discussion(soup: BeautifulSoup, topic_id: int, offset: int, query: str,
               include_quotes: bool = False) -> dict:
    posts = []
    bodies = soup.select("div.post")
    if not bodies:
        raise ThmmyError("No readable posts. Check the topic ID and access.")
    for body in bodies:
        cell = body.find_parent("td")
        heading = cell.select_one('div[id^="subject_"]')
        if not heading:
            raise ThmmyError("Missing SMF post header.")
        msg = int(heading["id"].split("_")[1])
        date = label(heading.find_next_sibling("div", class_="smalltext"))
        author = cell.find_previous_sibling("td")
        if not include_quotes:
            for quote in body.select(".quoteheader, .quote, blockquote"):
                quote.decompose()
        for br in body.select("br"):
            br.replace_with("\n")
        text = re.sub(r"\n{3,}", "\n\n", body.get_text().strip())
        refs = references(body, topic_id)
        # SMF can put attachments in the next table row, beside the edit footer.
        footer = cell.find_parent("tr").find_next_sibling("tr")
        for area in [*body.find_next_siblings(), footer]:
            if area and not area.select_one("div.post"):
                for signature in area.select(".signature"):
                    signature.decompose()
                for ref in references(area, topic_id):
                    if "file_id" in ref and ref not in refs:
                        refs.append(ref)
        if not matches(query, text):
            continue
        posts.append({
            "post_id": msg, "author": label(author.find("b")) if author else "",
            "date": date.split(":", 1)[-1].strip(" «»"),
            "text": text, "references": refs,
            "url": BASE + f"topic={topic_id}.msg{msg}#msg{msg}",
        })
    prefix = f"topic={topic_id}."
    return {
        "url": BASE + prefix + str(offset), "path": label(soup.select_one("div.nav")),
        **navigation(soup, prefix, offset), "posts": posts,
    }


def downloads(soup: BeautifulSoup, category_id: int, offset: int, query: str) -> dict:
    folder = f"action=tpmod;dl=cat{category_id}" if category_id else "action=tpmod;dl"
    guest = bool(soup.select_one('form[action*="action=login2"]'))
    if not soup.select_one('div.nav a[href*="action=tpmod"]'):
        raise ThmmyError("Missing download navigation. Check the category and login.")
    categories, files = {}, {}
    for link in soup.select('a[href*="dl=cat"], a[href*="dl=item"]'):
        if link.find_parent(class_="nav") or "navPages" in link.get("class", []):
            continue
        match = re.search(r"dl=(cat|item)(\d+)", link["href"])
        if not match:
            continue
        number = int(match[2])
        title = label(link)
        url = BASE + "action=tpmod;" + match[0]
        if match[1] == "cat":
            if number != category_id:
                categories[number] = {"category_id": number, "title": title, "url": url}
        else:
            cell = link.find_parent("td")
            description = label(cell.select_one("div.smalltext")) if cell else ""
            if matches(query, title + " " + description):
                files[number] = {"file_id": number, "title": title, "url": url,
                                 "description": description[:500]}
    return {
        "url": BASE + folder + (f";tpstart={offset}" if offset else ""),
        "path": label(soup.select_one("div.nav")), "guest": guest,
        **navigation(soup, "tpstart=", offset),
        "categories": list(categories.values()), "files": list(files.values()),
    }
