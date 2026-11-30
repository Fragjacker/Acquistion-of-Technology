"""Check every `inline_script = { ... }` call against the parameter contract of
the script it invokes: all parameters the target reads must be passed, and a
parameter the caller does not need must be passed as an empty string (`NAME = ""`).

    python tools/acot_inline_param_audit.py [--root mod_dir] [--out report.txt]

Severity split
    violations    a required parameter is not passed, or `NAME = ""` is used where
                  the target splices `$NAME$` into an assignment value (`KEY = $NAME$`),
                  which would emit a broken `KEY =` line.
    advisories    a parameter is passed that the target never reads (STALE), or
                  `NAME = ""` splices into free text (EMPTYEMBED). Both are an
                  established convention in this mod - `PLANET_REQ = ""`,
                  `CONSTRUCTION_ENTITY = ""` - because the target gates that block
                  with a separate flag, so they are reported but not failed.

Parameter positions in the target file
    slot      the line is just `$NAME$`; an empty value removes the line cleanly.
    value     the line is `KEY = $NAME$`; an empty value breaks the syntax.
    key       the line is `$NAME$ = ...` inside a quoted body; an empty value leaves a
              stray `=` behind, so a resource or field name must be passed.
    embedded  `$NAME$` is spliced into surrounding text, including quoted pass-through
                  (`KEY = "$NAME$"`), which is how the building forwarders re-export a
                  parameter to the next inline layer; `NAME = ""` is the right spelling
                  there too, hence advisory rather than violation.
"""

import argparse
import re
from pathlib import Path

DEFAULT_ACOT = Path("D:/SteamLibrary/steamapps/workshop/content/281990/1419304439")


def blocks(text):
    """Yield (start, end_exclusive, body, bare_script) for every `inline_script = ...`
    call. Bare `inline_script = pop_jobs/foo` calls report body None and the path.
    Brace matching ignores braces inside double quotes, because parameter bodies such
    as UPKEEP / EXTRA_RESOURCES are quoted multi-line blocks full of braces.
    """
    for m in re.finditer(r"inline_script\s*=", text):
        i = m.end()
        mb = re.match(r"\s*([A-Za-z0-9_/]+)\s*$", text[i:], re.M)
        if mb:
            yield m.start(), i + mb.end(), None, mb.group(1)
            continue
        if text[i:i + 1] != "{" and not text[i:i + 1].isspace():
            continue
        j = text.find("{", i)
        if j == -1:
            continue
        depth, quote, k = 0, False, j
        while k < len(text):
            c = text[k]
            if c == '"':
                quote = not quote
            elif not quote and c == "{":
                depth += 1
            elif not quote and c == "}":
                depth -= 1
                if depth == 0:
                    yield m.start(), k + 1, text[j + 1:k], None
                    break
            k += 1


def parse(body):
    """Return (script, [(name, value)]) for *top-level* assignments in a call body.

    Nested `{ }` bodies and the content of quoted parameter values are skipped, so
    `sr_dark_matter = 2` inside a quoted UPKEEP body is not mistaken for a parameter.
    """
    script, params, depth, quote, buf = None, [], 0, False, ""

    def flush():
        nonlocal buf, script
        line = buf.strip()
        if line:
            name, sep, val = line.partition("=")
            name = name.strip()
            if sep and re.fullmatch(r"[A-Za-z0-9_]+", name):
                val = val.strip()
                if name == "script":
                    script = val.strip('"')
                else:
                    params.append((name, val))
        buf = ""

    for c in body:
        if c == '"':
            quote = not quote
            buf += c
            continue
        if not quote:
            if c == "{":
                depth += 1
            elif c == "}":
                depth -= 1
            elif depth == 0 and c == "\n":
                flush()
                continue
        buf += c
    flush()
    return script, params


def position(path, name):
    """Where `$NAME$` sits in the target: slot, value, key or embedded.

    slot      the line is just `$NAME$`            -> `NAME = ""` removes the line cleanly.
    value     the line is `KEY = $NAME$`           -> empty breaks it;  must pass a value.
    key       the line is `$NAME$ = ...` (inside a quoted body) -> empty emits a stray
                `=` and breaks the file;  must pass a resource or field name.
    embedded  `$NAME$` is spliced into surrounding text, including quoted pass-through
                (`KEY = "$NAME$"`), which is how building forwarders re-export a parameter
                to the next inline layer;  `NAME = ""` is the right spelling there too.
    """
    txt = path.read_text(encoding="utf-8-sig", errors="replace")
    if re.search(r"^\s*\$%s\$\s*$" % name, txt, re.M):
        return "slot"
    if re.search(r"^\s*[A-Za-z_0-9]+\s*=\s*\$%s\$\s*$" % name, txt, re.M):
        return "value"
    if re.search(r"^\s*\$%s\$[A-Za-z_0-9]*\s*=" % name, txt, re.M):
        return "key"
    return "embedded"


def resolve(name, search_bases):
    """Locate an inline script by name using the game's own lookup order."""
    for base in search_bases:
        p = base / (name.strip("/") + ".txt")
        if p.exists():
            return p
    return None


def contract(path):
    """(parameter names the target reads, {name: slot|value|key|embedded})."""
    txt = path.read_text(encoding="utf-8-sig", errors="replace")
    names = sorted(set(re.findall(r"\$([A-Za-z0-9_]+)\$", txt)))
    return names, {n: position(path, n) for n in names}


def audit(root, search_bases):
    """Compare every call site in `root/common` with the contract of its target."""
    violations, advisories = [], []
    for p in sorted((root / "common").rglob("*.txt")):
        txt = p.read_text(encoding="utf-8-sig", errors="replace")
        for start, _, body, bare in blocks(txt):
            line = txt[:start].count("\n") + 1
            where = "%s:%d" % (p.relative_to(root), line)
            if bare:
                target = resolve(bare, search_bases)
                if target:
                    need, _ = contract(target)
                    if need:
                        violations.append((where, bare, "MISSING(whole call)", " ".join(need)))
                continue
            script, params = parse(body)
            if not script or "$" in script:
                continue
            target = resolve(script, search_bases)
            if not target:
                continue
            need, pos = contract(target)
            passed = {n for n, _ in params}
            for n in sorted(set(need) - passed):
                violations.append((where, script, "MISSING(%s)" % pos.get(n, "?"), n))
            for n in sorted(passed - set(need)):
                advisories.append((where, script, "STALE", n))
            for n, v in sorted(params):
                if v != '""':
                    continue
                kind = pos.get(n)
                if kind in ("value", "key"):
                    violations.append((where, script, "EMPTYVAL", n))
                elif kind != "slot":
                    advisories.append((where, script, "EMPTYEMBED", n))
    return violations, advisories


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default="acquistion_of_technology")
    ap.add_argument("--acot", default=str(DEFAULT_ACOT))
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    root = Path(args.root).resolve()
    search_bases = [root / "common/inline_scripts",
                    Path(args.acot) / "common/inline_scripts"]
    violations, advisories = audit(root, search_bases)

    lines = ["== violations: required parameter not passed, or empty where a value "
             "is needed (%d) ==" % len(violations)]
    lines += ["%s  %s  %-18s %s" % row for row in sorted(violations)]
    lines.append("== advisories: passed but unused, or empty spliced into text (%d) =="
                 % len(advisories))
    lines += ["%s  %s  %-11s %s" % row for row in sorted(advisories)]
    report = "\n".join(lines) + "\n"
    if args.out:
        Path(args.out).write_text(report, encoding="utf-8")
    print(report[:4000])
    print("violations: %d  advisories: %d%s"
          % (len(violations), len(advisories),
             ("  (full report in %s)" % args.out) if args.out else ""))
    return 1 if violations else 0


if __name__ == "__main__":
    raise SystemExit(main())


