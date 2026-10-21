#!/usr/bin/env python3
"""Check that translated strings keep the Pango markup of their msgid.

`msgfmt --check` validates printf-style format strings but knows nothing about
markup.  A translation that mangles a tag (a lost `<`, a missing `/`, an
unescaped `<` or `&`) makes `Gtk.Label.set_markup()` fail, so the label is
rendered completely empty instead of falling back to English.

For every entry whose msgid is well-formed markup (it contains a tag or an
entity), the msgstr must be well-formed markup too and only use tags Pango
knows.  Dropping or adding a harmless tag such as <b> is left to translators.

Usage: utils/check_po_markup.py [FILE.po ...]   (defaults to po/*.po)
"""

import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

# The elements Pango accepts in markup (see pango_parse_markup()).
PANGO_TAGS = {"markup", "a", "b", "big", "i", "s", "span", "sub", "sup", "small", "tt", "u"}

MARKUP_HINT = re.compile(r"<[A-Za-z/]|&[A-Za-z#][A-Za-z0-9]*;")
STRING_PART = re.compile(r'\s*"((?:[^"\\]|\\.)*)"\s*$')
ESCAPES = {"n": "\n", "t": "\t", "r": "\r", '"': '"', "\\": "\\"}


def unescape(text):
    return re.sub(r"\\(.)", lambda m: ESCAPES.get(m.group(1), m.group(0)), text)


def parse_po(path):
    """Yield (line, flags, msgid, msgid_plural, [msgstr, ...]) for each entry.

    Only what this check needs is parsed: msgctxt, comments and obsolete
    (#~) entries are skipped.  `line` is the line of the msgid.
    """
    entries = []
    current = None
    field = None
    flags = ""
    for number, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = raw.strip()
        if line.startswith("#,"):
            flags = line
            continue
        if line.startswith("#"):
            continue
        if not line:
            current = field = None
            flags = ""
            continue
        match = re.match(r"(msgctxt|msgid_plural|msgid|msgstr(?:\[\d+\])?)\s+(.*)", line)
        if match:
            keyword, rest = match.groups()
            if keyword == "msgctxt":
                field = "ctxt"
            elif keyword == "msgid":
                current = {"line": number, "flags": flags, "msgid": "", "plural": "", "ctxt": "", "msgstr": []}
                entries.append(current)
                field = "msgid"
            elif keyword == "msgid_plural":
                field = "plural"
            else:
                current["msgstr"].append("")
                field = "msgstr"
            line = rest
        part = STRING_PART.match(line)
        if part and current is not None and field is not None:
            text = unescape(part.group(1))
            if field == "msgstr":
                current["msgstr"][-1] += text
            else:
                current[field] += text
    return entries


def parse_markup(text):
    """Return the root element of `text` parsed as markup, or raise ParseError."""
    return ET.fromstring("<markup>%s</markup>" % text)


def check_entry(msgid, msgstr):
    """Return an error message for a bad translation of `msgid`, or None."""
    try:
        parse_markup(msgid)
    except ET.ParseError:
        return None  # The source string is not markup, so it is not parsed as such.
    if not MARKUP_HINT.search(msgid) or not msgstr:
        return None
    try:
        translated = parse_markup(msgstr)
    except ET.ParseError as ex:
        return "malformed markup: %s" % ex
    unknown = sorted({el.tag for el in translated.iter()} - PANGO_TAGS)
    if unknown:
        return "unknown markup tag(s): %s" % ", ".join("<%s>" % tag for tag in unknown)
    return None


def check_file(path):
    problems = []
    for entry in parse_po(path):
        if "fuzzy" in entry["flags"] or not entry["msgid"]:
            continue  # Fuzzy entries are never used at runtime.
        sources = [entry["msgid"], entry["plural"] or entry["msgid"]]
        for index, msgstr in enumerate(entry["msgstr"]):
            error = check_entry(sources[min(index, 1)], msgstr)
            if error:
                problems.append((entry["line"], error, msgstr))
    return problems


def main(argv):
    paths = [Path(arg) for arg in argv] or sorted(Path("po").glob("*.po"))
    failed = 0
    for path in paths:
        for line, error, msgstr in check_file(path):
            failed += 1
            print("%s:%d: %s\n    %s" % (path, line, error, msgstr))
    if failed:
        print("\n%d translation(s) with broken markup" % failed, file=sys.stderr)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
