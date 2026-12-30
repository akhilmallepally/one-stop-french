"""Reads and checks lessons.txt."""
import re, sys
TYPES = {"words": (2, 3), "grammar": (2, 3), "listen": (2, 2), "mistake": (3, 3), "quiz": (4, 4), "facts": (2, 2)}
GOALS = {"CA": "French for Canada", "FR": "Life in France", "EX": "French exams"}
COLOURS = {"A0": "#00764A", "A1": "#0B4FA8", "A2": "#AE1F6E", "B1": "#BF4208", "B2": "#50309A", "CA": "#B3241C", "FR": "#1D3A8F", "EX": "#0A646E", "QK": "#7A1F9C"}

def plain(s):
    return re.sub(r"[{}*]", "", s)

def fill(question, answer):
    s = question.replace("___", answer)
    return re.sub(r"(['’]) (?=\w)", r"\1", s)

def load(*paths):
    out = [l for p in paths or ("lessons.txt", "goals.txt") for l in read(p)]
    check(out)
    return out

def is_goal(l): return l["level"] in GOALS

# These change places with the lesson just before them, so quizzes and listening lessons go out at two different times on Instagram.
EARLIER = ("A0-14", "A0-20", "A1-08")

def posting_order(ls):
    """The series, with one goal lesson after every two series lessons (the first comes after three)."""
    series, goals, out = [l for l in ls if not is_goal(l)], [l for l in ls if is_goal(l)], []
    for n, l in enumerate(series, 1):
        out.append(l)
        if n >= 3 and n % 2 and goals: out.append(goals.pop(0))
    out += goals
    for n in range(1, len(out)):
        if out[n]["id"] in EARLIER: out[n - 1], out[n] = out[n], out[n - 1]
    return out

def following(ls, l):
    """What the ending announces: the next one of the same kind. Goal lessons go round in a circle."""
    same = [x for x in ls if is_goal(x) == is_goal(l)]; i = same.index(l) + 1
    return same[i] if i < len(same) else same[0] if is_goal(l) else None

# The looks each kind of video can have ("" is the metro line). They take turns, and two videos in a row never look the same.
LOOKS = {"words": ("poster", "", "note", "chat"), "grammar": ("note", "", "poster"), "listen": ("chat", "game", ""), "quiz": ("game", ""), "mistake": ("note", "chat", ""), "facts": ("poster", ""), "quick": ("game", "chat")}

def is_quick(l): return l["level"] == "QK"

def pick_look(l, memory):
    """memory remembers whose turn it is and the look of the video before."""
    kind = "quick" if is_quick(l) else l["type"]; choice = LOOKS[kind]
    k = 0 if is_quick(l) else memory.setdefault("turn", {}).get(kind, 0)      # quick questions are a quiz show whenever possible
    while choice[k % len(choice)] == memory.get("last"): k += 1
    if not is_quick(l): memory["turn"][kind] = (k + 1) % len(choice)
    memory["last"] = choice[k % len(choice)]
    return memory["last"]

def read(path):
    out, cur = [], None
    for n, line in enumerate(open(path, encoding="utf8"), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        mark, body = line[0], line[1:].strip()
        if mark == "@":
            i, kind, title = [x.strip() for x in body.split("|")]
            cur = dict(id=i, level=i[:2], type=kind, title=title, hook="", rule="", ask="", answer="", items=[], examples={})
            out.append(cur)
        elif mark == ">": cur["hook"] = body
        elif mark == "=": cur["rule"] = body
        elif mark == "?": cur["ask"] = body
        elif mark == "!": cur["answer"] = body
        elif mark == "-": cur["items"].append([x.strip() for x in body.split("|")])
        elif mark == "+":
            parts = [x.strip() for x in body.split("|")]
            if len(parts) != 2 or not cur["items"] or cur["type"] not in ("words", "grammar"): raise ValueError(f"line {n}: an example is + French | English, under a word")
            cur["examples"][len(cur["items"]) - 1] = parts
        else: raise ValueError(f"line {n}: must start with @ > ? ! = - + or #")
    return out

def check(lessons):
    bad, seen = [], set()
    for l in lessons:
        i = l["id"]
        def e(m): bad.append(f"{i}: {m}")
        if i in seen: e("this id is used twice")
        seen.add(i)
        if l["level"] not in COLOURS: e("id must start with A0, A1, A2, B1, B2, CA, FR or EX")
        if l["type"] not in TYPES: e(f"unknown type {l['type']}"); continue
        if not l["hook"]: e("no hook line")
        if not (1 if l["level"] == "QK" else 2) <= len(l["items"]) <= 6: e("needs 2 to 6 items")
        lo, hi = TYPES[l["type"]]
        for it in l["items"]:
            if not lo <= len(it) <= hi or not all(it): e(f"wrong number of parts: {it}"); continue
            if l["type"] == "quiz":
                opts = [o.strip() for o in it[1].split(" / ")]
                if it[2] not in opts: e(f"right answer is not one of the options: {it}")
                if "___" not in it[0]: e(f"no ___ in {it[0]}")
        text = " ".join([l["title"], l["hook"], l["rule"], l["ask"]] + [p for it in l["items"] for p in it])
        if text.count("{") != text.count("}") or text.count("*") % 2: e("unbalanced {braces} or *stars*")
    if bad: raise ValueError("lessons.txt has problems:\n  " + "\n  ".join(bad))

if __name__ == "__main__":
    ls = load(*sys.argv[1:])
    print(f"OK: {len(ls)} lessons")
