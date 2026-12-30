"""
python run.py preview           make the next videos, post nothing
python run.py preview A0-01     make chosen videos, post nothing
python run.py post              make the next videos and schedule them everywhere
python run.py voices            the same lines read by all five men, to choose one
python run.py check             test the Buffer connection
"""
import hashlib, json, os, sys, subprocess
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
import yaml
import lessons, post, sound, video

STATE = "state.json"
def load_state():
    return json.load(open(STATE)) if os.path.exists(STATE) else {"done": {}, "tries": {}, "used_times": {}, "made": {}}
def save_state(s):
    json.dump(s, open(STATE + ".new", "w"), indent=1, ensure_ascii=False); os.replace(STATE + ".new", STATE)

def fingerprint(lesson, nxt, cfg, look=""):
    """Changes when the lesson, the design or the voice changes, so an old video is never reused by mistake."""
    h = hashlib.sha256(json.dumps([look, lesson, nxt and [nxt["title"], nxt["level"]], {k: v for k, v in cfg.items() if k not in ("post_times", "platforms", "hashtags", "timezone", "label_as_ai")}], sort_keys=True).encode())
    for f in ("looks.html" if look else "stage.html", "video.py", "sound.py"): h.update(open(f, "rb").read())
    return h.hexdigest()[:16]

def next_times(cfg, p, used, n, now=None):
    now = now or datetime.now(timezone.utc); tz = ZoneInfo(cfg["timezone"]); out = []; day = now.astimezone(tz).date()
    while len(out) < n:
        for hm in sorted(cfg["post_times"][p]):
            h, m = map(int, hm.split(":"))
            t = datetime(day.year, day.month, day.day, h, m, tzinfo=tz).astimezone(timezone.utc)
            if t > now + timedelta(minutes=20) and t.isoformat() not in used and len(out) < n: out.append(t)
        day += timedelta(days=1)
    return out

def main():
    mode, picked = (sys.argv[1:2] or ["preview"])[0], sys.argv[2:]
    cfg = yaml.safe_load(open("config.yml", encoding="utf8")); all_ = lessons.posting_order(lessons.load()); state = load_state()
    quick = lessons.load("quick.txt"); all_ += quick; look = {}
    for x in [x for x in picked if ":" in x]: look[x.split(":")[0]] = x.split(":")[1].replace("metro", "")     # preview A0-23:poster shows one look
    picked = [x.split(":")[0] for x in picked]
    if mode == "check":
        for s, c in post.channels().items(): print(f"connected: {s:10} {c['name']}")
        return 0
    if mode == "voices":
        os.makedirs("out", exist_ok=True)
        for who in ("M1", "M2", "M3", "M4", "M5"):
            v = sound.Voice({**cfg["voice"], "engine": "supertonic", "person": who}, silent=os.environ.get("SILENT") == "1")
            lines = [v.one("Hello! Welcome to One Stop French.", "en")] + [v.one(x, "fr") for x in ("Bonjour !", "un, deux, trois", "Je m'appelle Maya, et j'ai vingt ans.", "Bien qu'il soit tard, je reste.")]
            lines += [v.one("Au revoir", "fr", True), v.one(cfg["follow_line"], "en")]
            speech, t = [], .2
            for a in lines: speech.append((t, a)); t += len(a) / sound.SR + .6
            sound.mix("out/voice.wav", t, speech, [], 0, 0)
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", "out/voice.wav", "-b:a", "160k", f"out/voice-{who}.mp3"], check=True); print("made voice", who)
        os.remove("out/voice.wav"); return 0
    if mode not in ("preview", "post"): sys.exit(__doc__)
    wanted = cfg["platforms"]
    left = {p: [l for l in all_ if p not in state["done"].get(l["id"], {}) and state["tries"].get(f"{l['id']} {p}", 0) < 3] for p in wanted}
    short = {p: [l for l in left[p] if lessons.is_quick(l)] if p in cfg.get("quick_questions", {}) else [] for p in wanted}
    left = {p: [l for l in left[p] if not lessons.is_quick(l)] for p in wanted}
    if picked:
        chosen = [l for l in all_ if l["id"] in picked]
        if len(chosen) != len(set(picked)): sys.exit("unknown lesson id in: " + " ".join(picked))
    live = {p: None for p in wanted}
    if mode == "post":
        ch = post.channels(); live = {p: ch[p] for p in wanted if p in ch}
        if not live: sys.exit("None of your platforms are connected in Buffer: " + ", ".join(wanted))
        for p in wanted:
            if p not in live: print(f"::warning::{p} is not connected in Buffer, skipping it")
    plan = {}                                       # lesson id -> [(platform, time)]
    soon = datetime.now(timezone.utc) + timedelta(hours=30)     # only fill empty times in the next 30 hours, so a second run on the same day never posts double
    for p in live:
        n = len(chosen) if picked else len(cfg["post_times"][p]); full, qs = iter(left[p]), iter(short[p])
        for k, due in enumerate(next_times(cfg, p, state["used_times"].get(p, []), n)):
            if mode == "post" and not picked and due > soon: break
            at = due.astimezone(ZoneInfo(cfg["timezone"])).strftime("%H:%M") == cfg.get("quick_questions", {}).get(p)
            l = chosen[k] if picked else (next(qs, None) if at else None) or next(full, None)
            if l: plan.setdefault(l["id"], []).append((p, due))
    if not plan:
        print("Every posting time in the next 30 hours is already filled." if any(left[p] for p in live) else "::warning::No lessons left. Add more to lessons.txt."); return 0
    memory = state.setdefault("looks", {})             # looks are handed out in the order people see the videos
    for l in sorted([l for l in all_ if l["id"] in plan and l["id"] not in state["made"]], key=lambda l: min(d for _, d in plan[l["id"]])):
        if l["id"] in look: memory["last"] = look[l["id"]]
        else: look[l["id"]] = lessons.pick_look(l, memory)
    voice, failed = None, 0
    for i, l in enumerate(all_):
        if l["id"] not in plan: continue
        nxt = None if lessons.is_quick(l) else lessons.following(all_[:-len(quick)], l); out = f"out/{l['id']}.mp4"; mark = fingerprint(l, nxt, cfg, look.get(l["id"], ""))
        try:
            url = post.existing(out) if mode == "post" and l["id"] in state["made"] else None      # a finished video is never made again, whatever changes later
            if url: print(f"using the finished video of {l['id']}")
            else:
                voice = voice or sound.Voice(cfg["voice"], silent=os.environ.get("SILENT") == "1")
                secs = video.render(l, nxt, cfg, voice, out, seed=i, look=look.get(l["id"], "")); print(f"made {l['id']} {l['title']} ({secs:.0f}s)", flush=True)
                if mode == "post": url = post.upload(out); state["made"][l["id"]] = mark; state.setdefault("look_of", {})[l["id"]] = look.get(l["id"], "") or "metro"; save_state(state)
        except Exception as e:
            print(f"::error::{l['id']}: {e}"); failed += 1
            if mode == "post":
                for p, _ in plan[l["id"]]: state["tries"][f"{l['id']} {p}"] = state["tries"].get(f"{l['id']} {p}", 0) + 1
                save_state(state)
            continue
        os.makedirs("out", exist_ok=True)
        for p in wanted:
            open(f"out/{l['id']}-{p}.txt", "w", encoding="utf8").write((post.title(l) + "\n\n" if p == "youtube" else "") + post.text(l, cfg, p))
        if mode != "post": continue
        for p, due in plan[l["id"]]:
            done = state["done"].setdefault(l["id"], {})
            try: done[p] = post.schedule(l, cfg, p, live[p], url, due); print(f"  {p}: scheduled for {due.astimezone(ZoneInfo(cfg['timezone'])):%d %b %H:%M}")
            except post.Unsure as e: done[p] = "check by hand"; failed += 1; print(f"::error::{l['id']} {p}: connection lost, check Buffer before posting again ({e})")
            except post.Limit as e:                      # Buffer's daily limit or a pause: not the lesson's fault, so the next run tries it again
                print(f"::warning::{l['id']} {p}: Buffer is not taking more posts right now, trying again at the next run ({e})")
                last = max(state["used_times"].get(p, []), default="")
                if last < (datetime.now(timezone.utc) - timedelta(days=2)).isoformat() and p not in state.setdefault("paused", []) and os.environ.get("GITHUB_REPOSITORY"):
                    subprocess.run(["gh", "issue", "create", "-R", os.environ["GITHUB_REPOSITORY"], "--title", f"No new {p} video for 2 days", "--body", f"Buffer keeps refusing: {e}"])
                    state["paused"].append(p)            # one message, not one a day
            except Exception as e:
                failed += 1; k = f"{l['id']} {p}"; state["tries"][k] = state["tries"].get(k, 0) + 1; print(f"::error::{l['id']} {p}: {e}")
            if p in done and p in state.get("paused", []): state["paused"].remove(p)
            if p in done: state["used_times"][p] = (state["used_times"].get(p, []) + [due.isoformat()])[-60:]
            save_state(state)
    if mode == "post":
        for p in live:
            if 0 < len(short[p]) <= 6 and not state.get("warned quick") and os.environ.get("GITHUB_REPOSITORY"):
                subprocess.run(["gh", "issue", "create", "-R", os.environ["GITHUB_REPOSITORY"], "--title", "Quick questions run out in 5 days",
                                "--body", "Add more to quick.txt. Without them, a normal lesson goes out at that time."]); state["warned quick"] = True; save_state(state)
        days = {p: (len(left[p]) - len(cfg["post_times"][p])) // (len(cfg["post_times"][p]) - bool(short[p])) for p in live}; p = min(days, key=days.get)
        if days[p] <= 5:
            print(f"::warning::Lessons for {p} run out in {max(0, days[p])} days")
            if not state.get("warned") and os.environ.get("GITHUB_REPOSITORY"):
                subprocess.run(["gh", "issue", "create", "-R", os.environ["GITHUB_REPOSITORY"], "--title", f"French lessons for {p} run out in {max(0, days[p])} days",
                                "--body", "Add more lessons to lessons.txt to keep the daily videos going."]); state["warned"] = True; save_state(state)
    return 1 if failed else 0

if __name__ == "__main__": sys.exit(main())
