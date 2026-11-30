#!/usr/bin/env python3
"""Tools for translating Polypost's interface (gettext), in plain Python.

They do the same job as GNU gettext's xgettext, msgmerge and msgfmt, so you
don't need to install anything:

  python3 tools/i18n.py extract    Collects every _(), ngettext() and N_() text in
                                   polypost/ into po/polypost.pot (the template).
  python3 tools/i18n.py update     Runs extract, then adds the new texts to every
                                   po/<lang>.po, keeping the translations already done.
  python3 tools/i18n.py compile    Turns each po/<lang>.po into
                                   locale/<lang>/LC_MESSAGES/polypost.mo (what the app reads).

To add a language (for example Portuguese): cp po/polypost.pot po/pt.po, fill
in the msgstr lines (with a text editor, Poedit or GNOME's Translation Editor),
and run compile.
"""

import ast
import re
import struct
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCES = ROOT / "polypost"
PO_DIR = ROOT / "po"
LOCALE_DIR = ROOT / "locale"
DOMAIN = "polypost"
TEMPLATE = PO_DIR / f"{DOMAIN}.pot"
FUNCTIONS = {"_": 1, "N_": 1, "ngettext": 2}     # function name -> how many texts it takes


# ── Reading the source code ────────────────────────────────────

def extract() -> list[dict]:
    """Finds the translatable texts in the code, in the order they appear."""
    found: dict[tuple, dict] = {}
    for path in sorted(SOURCES.rglob("*.py")):
        source = path.read_text(encoding="utf-8")
        lines = source.splitlines()
        for node in ast.walk(ast.parse(source)):
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                    and node.func.id in FUNCTIONS):
                continue
            count = FUNCTIONS[node.func.id]
            args = node.args[:count]
            if len(args) < count or not all(isinstance(a, ast.Constant)
                                             and isinstance(a.value, str) for a in args):
                continue              # e.g. _(variable): the text was marked elsewhere with N_()
            key = tuple(a.value for a in args)
            entry = found.setdefault(key, {"msgid": key[0],
                                           "plural": key[1] if count == 2 else None,
                                           "refs": [], "comments": []})
            entry["refs"].append(f"{shown(path)}:{node.lineno}")
            # A "# Translators:" comment on the line above is copied for the translator.
            above = lines[node.lineno - 2].strip() if node.lineno > 1 else ""
            if above.startswith("# Translators:") and above[2:] not in entry["comments"]:
                entry["comments"].append(above[2:])
    entries = list(found.values())
    entries.sort(key=lambda e: (e["refs"][0].split(":")[0], int(e["refs"][0].split(":")[1])))
    return entries


# ── Writing and reading .po files ──────────────────────────────

def quote(text: str) -> str:
    text = (text.replace("\\", "\\\\").replace('"', '\\"')
                .replace("\t", "\\t").replace("\n", "\\n"))
    return f'"{text}"'


def unquote(text: str) -> str:
    out, i = [], 0
    body = text.strip()[1:-1]
    escapes = {"n": "\n", "t": "\t", '"': '"', "\\": "\\"}
    while i < len(body):
        if body[i] == "\\" and i + 1 < len(body):
            out.append(escapes.get(body[i + 1], body[i + 1]))
            i += 2
        else:
            out.append(body[i])
            i += 1
    return "".join(out)


def header(language: str = "", plural_forms: str = "nplurals=2; plural=(n != 1);") -> str:
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M+0000")
    return ("Project-Id-Version: Polypost\n"
            f"POT-Creation-Date: {now}\n"
            f"Language: {language}\n"
            "MIME-Version: 1.0\n"
            "Content-Type: text/plain; charset=UTF-8\n"
            "Content-Transfer-Encoding: 8bit\n"
            f"Plural-Forms: {plural_forms}\n")


def write_po(path: Path, entries: list[dict], head: str, intro: str):
    out = [intro, 'msgid ""', f"msgstr {quote(head)}", ""]
    for e in entries:
        out += [f"#. {c}" for c in e["comments"]]
        out.append("#: " + " ".join(e["refs"]))
        if e.get("fuzzy"):
            out.append("#, fuzzy")
        out.append(f"msgid {quote(e['msgid'])}")
        if e["plural"] is not None:
            out.append(f"msgid_plural {quote(e['plural'])}")
            forms = e.get("msgstr") or ["", ""]
            out += [f"msgstr[{i}] {quote(s)}" for i, s in enumerate(forms)]
        else:
            out.append(f"msgstr {quote(e.get('msgstr') or '')}")
        out.append("")
    path.write_text("\n".join(out), encoding="utf-8")


def read_po(path: Path) -> list[dict]:
    """Reads a .po file: a list of {msgid, plural, msgstr, fuzzy}."""
    entries, entry, field = [], None, None

    def finish():
        if entry is not None and "msgid" in entry:
            entries.append(entry)

    for raw in path.read_text(encoding="utf-8").splitlines() + [""]:
        line = raw.strip()
        if not line:
            finish()
            entry, field = None, None
            continue
        if entry is None:
            entry = {"plural": None, "msgstr": None, "fuzzy": False}
        if line.startswith("#,") and "fuzzy" in line:
            entry["fuzzy"] = True
        elif line.startswith("#"):
            continue
        elif line.startswith("msgid_plural "):
            entry["plural"], field = unquote(line[13:]), "plural"
        elif line.startswith("msgid "):
            entry["msgid"], field = unquote(line[6:]), "msgid"
        elif line.startswith("msgstr["):
            index = int(line[7:line.index("]")])
            forms = entry["msgstr"] if isinstance(entry["msgstr"], list) else []
            forms += [""] * (index + 1 - len(forms))
            forms[index] = unquote(line[line.index("]") + 1:])
            entry["msgstr"], field = forms, ("msgstr", index)
        elif line.startswith("msgstr "):
            entry["msgstr"], field = unquote(line[7:]), "msgstr"
        elif line.startswith('"'):           # continuation of the previous line
            if isinstance(field, tuple):
                entry["msgstr"][field[1]] += unquote(line)
            else:
                entry[field] += unquote(line)
    return entries


# ── Commands ───────────────────────────────────────────────────

def shown(path: Path) -> str:
    """The path relative to the project, for messages."""
    try:
        return str(path.relative_to(ROOT))
    except ValueError:
        return str(path)


def cmd_extract() -> list[dict]:
    entries = extract()
    PO_DIR.mkdir(exist_ok=True)
    write_po(TEMPLATE, entries, header(),
             "# Polypost interface texts (template). Generated by tools/i18n.py; don't edit.")
    print(f"{shown(TEMPLATE)}: {len(entries)} texts")
    return entries


def cmd_update():
    entries = cmd_extract()
    for po in sorted(PO_DIR.glob("*.po")):
        old = read_po(po)
        head = next((e["msgstr"] for e in old if e["msgid"] == ""), header(po.stem))
        done = {(e["msgid"], e["plural"]): e for e in old if e["msgid"]}
        merged, missing = [], 0
        for e in entries:
            previous = done.get((e["msgid"], e["plural"]))
            new = dict(e, msgstr=previous["msgstr"] if previous else None,
                       fuzzy=previous["fuzzy"] if previous else False)
            if not new["msgstr"] or (isinstance(new["msgstr"], list) and not all(new["msgstr"])):
                missing += 1
            merged.append(new)
        intro = po.read_text(encoding="utf-8").split("\n", 1)[0]
        write_po(po, merged, head, intro if intro.startswith("#") else f"# {po.stem}")
        print(f"{shown(po)}: {len(merged) - missing} translated, {missing} missing")


def cmd_compile():
    for po in sorted(PO_DIR.glob("*.po")):
        catalog = {}
        for e in read_po(po):
            if e["fuzzy"] and e["msgid"]:
                continue                     # "fuzzy" means "to be checked": not used yet
            if e["msgid"] and not placeholders_match(e, po):
                continue
            if isinstance(e["msgstr"], list):
                if not all(e["msgstr"]):
                    continue
                catalog[e["msgid"] + "\0" + e["plural"]] = "\0".join(e["msgstr"])
            elif e["msgstr"]:
                catalog[e["msgid"]] = e["msgstr"]
        target = LOCALE_DIR / po.stem / "LC_MESSAGES" / f"{DOMAIN}.mo"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(mo_bytes(catalog))
        print(f"{shown(target)}: {len(catalog) - 1} texts")


def placeholders_match(entry: dict, po: Path) -> bool:
    """A translation must keep the {names} of the original, or .format() would fail."""
    expected = set(re.findall(r"{\w*}", entry["msgid"]))
    forms = entry["msgstr"] if isinstance(entry["msgstr"], list) else [entry["msgstr"] or ""]
    for form in forms:
        if form and set(re.findall(r"{\w*}", form)) != expected:
            print(f"⚠  {po.name}: skipped, its {{placeholders}} don't match: {entry['msgid']!r}")
            return False
    return True


def mo_bytes(catalog: dict[str, str]) -> bytes:
    """The binary .mo format: a table of originals and a table of translations, sorted."""
    keys = sorted(catalog)
    ids = [k.encode("utf-8") for k in keys]
    strs = [catalog[k].encode("utf-8") for k in keys]
    start = 7 * 4 + 2 * 8 * len(keys)        # header + both tables
    id_table, str_table, data, offset = [], [], b"", start
    for blob in ids:
        id_table += [len(blob), offset]
        data += blob + b"\0"
        offset += len(blob) + 1
    for blob in strs:
        str_table += [len(blob), offset]
        data += blob + b"\0"
        offset += len(blob) + 1
    head = struct.pack("<7I", 0x950412DE, 0, len(keys), 7 * 4, 7 * 4 + 8 * len(keys), 0, 0)
    return (head + struct.pack(f"<{len(id_table)}I", *id_table)
            + struct.pack(f"<{len(str_table)}I", *str_table) + data)


COMMANDS = {"extract": cmd_extract, "update": cmd_update, "compile": cmd_compile}

if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in COMMANDS:
        print(__doc__)
        sys.exit(1)
    COMMANDS[sys.argv[1]]()
