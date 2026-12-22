"""Checks that a message would be accepted by Telegram with parse_mode=HTML."""

from __future__ import annotations

import re
from html.parser import HTMLParser

# Tags Telegram supports in HTML parse mode
ALLOWED_TAGS = {
    "b", "strong", "i", "em", "u", "ins", "s", "strike", "del", "a", "code", "pre",
    "span", "tg-spoiler", "tg-emoji", "blockquote",
}
MAX_MESSAGE_LENGTH = 4096

_TAG = re.compile(r"</?[a-z][a-z-]*\b[^>]*>")
_ENTITY = re.compile(r"&(lt|gt|amp|quot|#\d+|#x[0-9a-fA-F]+);")


class _TagChecker(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.stack: list[str] = []
        self.errors: list[str] = []

    def handle_starttag(self, tag: str, attrs) -> None:
        if tag not in ALLOWED_TAGS:
            self.errors.append(f"tag <{tag}> is not supported")
        self.stack.append(tag)

    def handle_endtag(self, tag: str) -> None:
        if not self.stack or self.stack[-1] != tag:
            self.errors.append(f"</{tag}> closes {self.stack[-1:] or 'nothing'}")
            return
        self.stack.pop()


def html_errors(text: str) -> list[str]:
    """Problems that would make Telegram reject the message; empty if it is fine."""
    errors = []
    if not text.strip():
        errors.append("empty message")
    if len(text) > MAX_MESSAGE_LENGTH:
        errors.append(f"too long: {len(text)} > {MAX_MESSAGE_LENGTH}")
    plain = _TAG.sub("", text)
    if "<" in plain or ">" in plain:
        errors.append("unescaped < or > outside a tag")
    if "&" in _ENTITY.sub("", plain):
        errors.append("unescaped &")
    checker = _TagChecker()
    checker.feed(text)
    checker.close()
    errors.extend(checker.errors)
    if checker.stack:
        errors.append(f"unclosed tags: {checker.stack}")
    return errors
