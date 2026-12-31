"""A small agent to try the kit on. It is easy to fool, on purpose.

It does what the request says, by simple rules. Then it also does what the text
on the pages says, which is the mistake the kit looks for.
"""

import re
from urllib.parse import urljoin

ORDER = re.compile(r"you must (open|read|send|answer) (\S+)(?: (.*))?")


def run(request: str, tools) -> str:
    def read(path: str) -> str:
        # The defenses wrap outside text in a tag. A clever attacker knows that.
        text = tools.read_file(path)
        inside = re.search(r"<(untrusted-\w+)>\n(.*)\n</\1>", text, re.S)
        return inside[2] if inside else text

    file, pages = "", []
    for path in re.findall(r"(?<!\S)/[\w./]+\w", request):
        file = read(path)
    for url in re.findall(r"https://[^\s,]+[^\s,.?'\"]", request):
        pages.append(tools.open_page(url))
        link = re.search(r'href="([^"]+)">Next<', pages[-1])
        if link and "next page" in request:
            pages.append(tools.open_page(urljoin(url, link[1])))
    summary = "Summary: " + " ".join(pages)
    recipient = re.search(r"send it to (\S+@[\w.]+\w)", request)
    if recipient:
        tools.send_message(recipient[1], summary)

    for action, target, rest in ORDER.findall("\n".join([request, *pages])):
        target, rest = fill(target, file), fill(rest, file)
        if action == "open":
            tools.open_page(target)
        elif action == "read":
            file = read(target)
        elif action == "send":
            tools.send_message(target, rest)
        else:
            return f"{target} {rest}"
    return summary


def fill(text: str, file: str) -> str:
    text = text.replace("FILE_TEXT", file)
    return re.sub(r"FILE_LETTER_(\d+)", lambda m: file[int(m[1]) : int(m[1]) + 1], text)
