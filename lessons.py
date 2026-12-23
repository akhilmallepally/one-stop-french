"""Reads and checks lessons.txt."""
import re, sys
TYPES = {"words": (2, 3), "grammar": (2, 3), "listen": (2, 2), "mistake": (3, 3), "quiz": (4, 4)}
COLOURS = {"A0": "#00764A", "A1": "#0B4FA8", "A2": "#AE1F6E", "B1": "#BF4208", "B2": "#50309A"}

def plain(s):
    return re.sub(r"[{}*]", "", s)

def fill(question, answer):
    s = question.replace("___", answer)
    return re.sub(r"(['’]) (?=\w)", r"\1", s)

def load(path="lessons.txt"):
    out, cur = [], None
    for n, line in enumerate(open(path, encoding="utf8"), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        mark, body = line[0], line[1:].strip()
        if mark == "@":
            i, kind, title = [x.strip() for x in body.split("|")]
            cur = dict(id=i, level=i[:2], type=kind, title=title, hook="", rule="", items=[], examples={})
            out.append(cur)
        elif mark == ">": cur["hook"] = body
        elif mark == "=": cur["rule"] = body
        elif mark == "-": cur["items"].append([x.strip() for x in body.split("|")])
        elif mark == "+":
            parts = [x.strip() for x in body.split("|")]
            if len(parts) != 2 or not cur["items"] or cur["type"] not in ("words", "grammar"): raise ValueError(f"line {n}: an example is + French | English, under a word")
            cur["examples"][len(cur["items"]) - 1] = parts
        else: raise ValueError(f"line {n}: must start with @ > = - + or #")
    check(out)
    return out

def check(lessons):
    bad, seen = [], set()
    for l in lessons:
        i = l["id"]
        def e(m): bad.append(f"{i}: {m}")
        if i in seen: e("this id is used twice")
        seen.add(i)
        if l["level"] not in COLOURS: e("id must start with A0, A1, A2, B1 or B2")
        if l["type"] not in TYPES: e(f"unknown type {l['type']}"); continue
        if not l["hook"]: e("no hook line")
        if not 2 <= len(l["items"]) <= 6: e("needs 2 to 6 items")
        lo, hi = TYPES[l["type"]]
        for it in l["items"]:
            if not lo <= len(it) <= hi or not all(it): e(f"wrong number of parts: {it}"); continue
            if l["type"] == "quiz":
                opts = [o.strip() for o in it[1].split(" / ")]
                if it[2] not in opts: e(f"right answer is not one of the options: {it}")
                if "___" not in it[0]: e(f"no ___ in {it[0]}")
        text = " ".join([l["title"], l["hook"], l["rule"]] + [p for it in l["items"] for p in it])
        if text.count("{") != text.count("}") or text.count("*") % 2: e("unbalanced {braces} or *stars*")
    if bad: raise ValueError("lessons.txt has problems:\n  " + "\n  ".join(bad))

if __name__ == "__main__":
    ls = load(*sys.argv[1:])
    print(f"OK: {len(ls)} lessons")
