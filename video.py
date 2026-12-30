"""Turns one lesson into a finished 1080x1920 video."""
import json, os, pathlib, subprocess
from playwright.sync_api import sync_playwright
import sound
from lessons import COLOURS, fill
FPS, TRAVEL = 30, 0.7

def timeline(lesson, nxt, cfg, voice, look=""):
    """Every stop on the line, and the second at which each thing is said and shown."""
    speech, fx, stops, t = [], [], [], 0.0
    def say(a, gap=.3):
        nonlocal t
        s = t; speech.append((s, a)); t += len(a) / sound.SR; e = t; t += gap
        return [round(s, 3), round(e, 3)]
    def stop(kind, **d):
        s = dict(kind=kind, start=round(t, 3), cue={}, **d); stops.append(s)
        return s
    fr = lambda x, slow=False: voice.one(x, "fr", slow)
    calm = lambda x: voice.mixed(x, calm=True)      # the lesson itself is unhurried; the opening stays quick
    P = cfg.get("pauses", 1.0)

    s = stop("hook", text=lesson["hook"], rule=lesson["rule"])
    fx.append((0, "open")); t = .25
    s["cue"]["hook"] = say(voice.mixed(lesson["hook"]), .35)
    if lesson["rule"]: s["cue"]["rule"] = say(voice.mixed(lesson["rule"]), .45)

    kind, items = lesson["type"], lesson["items"]
    for n, it in enumerate(items):
        begin = t
        if kind in ("words", "grammar"):
            s = stop("words", fr=it[0], en=it[1], hint=it[2] if len(it) > 2 else ""); c = s["cue"]
            t += TRAVEL; c["fr"] = say(fr(it[0]), .55 * P)
            c["en"] = say(calm(it[1]), .6 * P)
            if n not in lesson["examples"] or (len(items) < 6 and len(it[0]) < 23):     # long lessons skip this, the example repeats the words
                slow = fr(it[0], True); c["again"] = say(slow, (.35 + min(1.4, len(slow) / sound.SR * .7)) * P)   # room to repeat it
            if n in lesson["examples"]:
                s["ex"] = lesson["examples"][n]
                c["ex"] = say(fr(s["ex"][0]), .5 * P); c["exen"] = say(calm(s["ex"][1]), .75 * P)
        elif kind == "facts":
            s = stop("words", fr=it[0].replace("{", "").replace("}", ""), en=it[1], hint=""); c = s["cue"]
            t += TRAVEL; c["again"] = say(calm(it[0]), .4 * P); c["en"] = say(calm(it[1]), .9 * P)
        elif kind == "listen":
            s = stop("listen", fr=it[0], en=it[1]); c = s["cue"]
            t += TRAVEL; c["fr"] = say(fr(it[0]), 1.0 * P); c["slow"] = say(fr(it[0], True), 1.3 * P)
            c["show"] = [round(t, 3)] * 2; fx.append((t, "right")); t += .4
            c["en"] = say(calm(it[1]), .55 * P); c["again"] = say(fr(it[0]), .8 * P)
        elif kind == "mistake":
            s = stop("mistake", wrong=it[0], fr=it[1], why=it[2]); c = s["cue"]
            t += TRAVEL + min(2.4, .9 + len(it[0]) * .04)
            c["cross"] = [round(t, 3)] * 2; fx.append((t, "wrong")); t += 1.35
            c["again"] = say(fr(it[1]), .6 * P); fx.append((c["again"][0] - .15, "right"))
            c["why"] = say(calm(it[2]), .6 * P); c["last"] = say(fr(it[1], True), .9 * P)
        else:
            opts = [o.strip() for o in it[1].split(" / ")]
            s = stop("quiz", q=it[0], opts=opts, right=opts.index(it[2]), fr=fill(it[0], it[2]), en=it[3]); c = s["cue"]
            t += TRAVEL; c["en"] = say(calm(it[3]), .3 * P)
            c["think"] = [round(t, 3), round(t + 3, 3)]; fx += [(t + k, "tick") for k in range(3)]; t += 3
            fx.append((t, "right")); t += .6; c["again"] = say(fr(s["fr"]), .5 * P)
            if len(items) > 1: c["last"] = say(fr(s["fr"], True), .8 * P)
        fx.append((begin + TRAVEL - .15, "arrive"))
    quick = len(items) == 1        # the 15-second videos: no repeats, short goodbye
    if quick: nxt = None
    if lesson["ask"]:
        s = stop("ask", text=lesson["ask"]); fx.append((t + TRAVEL - .15, "arrive")); t += TRAVEL
        s["cue"]["ask"] = say(calm(lesson["ask"]), .35); s["cue"]["below"] = say(voice.one("Tell us in the comments.", "en"), .9 * P)
    s = stop("end", next=nxt["title"] if nxt else "", nlevel=nxt["level"] if nxt else "", follow=cfg["follow_line"], handle=cfg["handle"], site=cfg["website"])
    fx.append((t + TRAVEL - .15, "arrive")); t += TRAVEL
    if not quick: s["cue"]["next"] = say(voice.mixed("Next stop: " + nxt["title"] + "." if nxt else "You've reached the end of the line."), .2)
    s["cue"]["follow"] = say(voice.one(cfg["follow_line"], "en"), .25)
    if cfg["website"] and not quick: s["cue"]["site"] = say(voice.one(cfg["website_line"], "en"), 1.0)
    else: t += .7
    for a, b in zip(stops, stops[1:] + [None]): a["end"] = b["start"] if b else round(t, 3)
    colour = list(COLOURS.values())[(int(lesson["id"].split("-")[1]) * 3 + 5) % len(COLOURS)] if lesson["level"] == "QK" else COLOURS[lesson["level"]]
    data = dict(look=look, quick=quick, level=lesson["level"], title=lesson["title"], colour=colour, channel=cfg["brand"], brand=cfg["website"], one=cfg["voice"]["engine"] == "supertonic",
                nextColour=COLOURS[nxt["level"]] if nxt else "", stops=stops, duration=round(t, 3), travel=TRAVEL)
    return data, speech, fx

def open_stage(p, data):
    b = p.chromium.launch(executable_path=os.environ.get("CHROME_PATH") or None, args=["--no-sandbox", "--force-color-profile=srgb"])
    page = b.new_page(viewport={"width": 1080, "height": 1920})
    page.goto(pathlib.Path("looks.html" if data.get("look") else "stage.html").resolve().as_uri())
    page.evaluate("d => window.build(d)", data)
    return b, page

def stills(data, times, prefix):
    with sync_playwright() as p:
        b, page = open_stage(p, data)
        for i, t in enumerate(times):
            page.evaluate("t => window.seek(t)", t)
            page.screenshot(path=f"{prefix}{i}.jpg", type="jpeg", quality=90)
        b.close()

def render(lesson, nxt, cfg, voice, out, seed=0, look=""):
    data, speech, fx = timeline(lesson, nxt, cfg, voice, look)
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    wav, tmp = out[:-4] + ".wav", out[:-4] + ".part.mp4"
    sound.mix(wav, data["duration"], speech, fx, cfg["music_volume"], seed)
    ff = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "image2pipe", "-c:v", "mjpeg", "-framerate", str(FPS), "-i", "-",
        "-i", wav, "-map", "0:v", "-map", "1:a", "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
        "-af", "loudnorm=I=-15:TP=-1.5:LRA=9", "-ar", "48000", "-c:a", "aac", "-b:a", "160k", "-t", str(data["duration"]),
        "-movflags", "+faststart", tmp], stdin=subprocess.PIPE)
    with sync_playwright() as p:
        b, page = open_stage(p, data)
        for f in range(int(data["duration"] * FPS)):
            page.evaluate("t => window.seek(t)", f / FPS)
            ff.stdin.write(page.screenshot(type="jpeg", quality=92))
        b.close()
    ff.stdin.close()
    if ff.wait(): raise RuntimeError("ffmpeg failed")
    os.rename(tmp, out); os.remove(wav)
    return data["duration"]
