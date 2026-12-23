"""
python run.py preview           make the next videos, post nothing
python run.py preview A0-01     make chosen videos, post nothing
python run.py post              make the next videos and schedule them everywhere
python run.py voices            the same lines read by all five men, to choose one
python run.py check             test the Buffer connection
"""
import json, os, sys, subprocess
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
import yaml
import lessons, post, sound, video

STATE = "state.json"
def load_state():
    return json.load(open(STATE)) if os.path.exists(STATE) else {"done": {}, "tries": {}, "used_times": []}
def save_state(s):
    json.dump(s, open(STATE + ".new", "w"), indent=1, ensure_ascii=False); os.replace(STATE + ".new", STATE)

def next_times(cfg, used, n, now=None):
    now = now or datetime.now(timezone.utc); tz = ZoneInfo(cfg["timezone"]); out = []; day = now.astimezone(tz).date()
    while len(out) < n:
        for hm in sorted(cfg["post_times"]):
            h, m = map(int, hm.split(":"))
            t = datetime(day.year, day.month, day.day, h, m, tzinfo=tz).astimezone(timezone.utc)
            if t > now + timedelta(minutes=20) and t.isoformat() not in used and len(out) < n: out.append(t)
        day += timedelta(days=1)
    return out

def main():
    mode, picked = (sys.argv[1:2] or ["preview"])[0], sys.argv[2:]
    cfg = yaml.safe_load(open("config.yml", encoding="utf8")); all_ = lessons.load(); state = load_state()
    n = len(cfg["post_times"])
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
    todo = [l for l in all_ if state["tries"].get(l["id"], 0) < 3 and any(p not in state["done"].get(l["id"], {}) for p in wanted)]
    if picked:
        batch = [l for l in all_ if l["id"] in picked]
        if len(batch) != len(set(picked)): sys.exit("unknown lesson id in: " + " ".join(picked))
    else: batch = todo[:n]
    if not batch: print("::warning::No lessons left. Add more to lessons.txt."); return 0
    live = {}
    if mode == "post":
        ch = post.channels(); live = {p: ch[p] for p in wanted if p in ch}
        if not live: sys.exit("None of your platforms are connected in Buffer: " + ", ".join(wanted))
        for p in wanted:
            if p not in live: print(f"::warning::{p} is not connected in Buffer, skipping it")
    voice, failed = sound.Voice(cfg["voice"], silent=os.environ.get("SILENT") == "1"), 0
    times = next_times(cfg, state["used_times"], len(batch))
    for l, due in zip(batch, times):
        i = all_.index(l); out = f"out/{l['id']}.mp4"
        try:
            secs = video.render(l, all_[i + 1] if i + 1 < len(all_) else None, cfg, voice, out, seed=i)
            print(f"made {l['id']} {l['title']} ({secs:.0f}s)", flush=True)
            url = post.upload(out) if mode == "post" else None
        except Exception as e:
            print(f"::error::{l['id']}: {e}"); failed += 1
            if mode == "post": state["tries"][l["id"]] = state["tries"].get(l["id"], 0) + 1; save_state(state)
            continue
        for p in wanted:
            open(f"out/{l['id']}-{p}.txt", "w", encoding="utf8").write((post.title(l) + "\n\n" if p == "youtube" else "") + post.text(l, cfg, p))
        if mode != "post": continue
        done, bad = state["done"].setdefault(l["id"], {}), 0
        for p in wanted:
            if p in done: continue
            if p not in live: done[p] = "skipped: not connected"; continue
            try: done[p] = post.schedule(l, cfg, p, live[p], url, due); print(f"  {p}: scheduled for {due:%d %b %H:%M} UTC")
            except post.Unsure as e: done[p] = "check by hand"; bad += 1; print(f"::error::{l['id']} {p}: connection lost, check Buffer before posting again ({e})")
            except Exception as e: bad += 1; print(f"::error::{l['id']} {p}: {e}")
            save_state(state)
        if bad: state["tries"][l["id"]] = state["tries"].get(l["id"], 0) + 1; failed += 1
        state["used_times"] = (state["used_times"] + [due.isoformat()])[-60:]; save_state(state)
    left = len(todo) - len(batch)
    if mode == "post" and left <= 5 * n:
        print(f"::warning::Only {left} lessons left")
        if not state.get("warned") and os.environ.get("GITHUB_REPOSITORY"):
            subprocess.run(["gh", "issue", "create", "-R", os.environ["GITHUB_REPOSITORY"], "--title", f"Only {left} French lessons left",
                            "--body", "Add more lessons to lessons.txt to keep the daily videos going."]); state["warned"] = True; save_state(state)
    return 1 if failed else 0

if __name__ == "__main__": sys.exit(main())
