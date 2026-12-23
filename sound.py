"""Voices, music and sound effects. Everything is made here, so there is nothing to license per video."""
import os, re, subprocess, urllib.request, wave, zlib
import numpy as np
SR = 44100
MODEL_URL = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"

def trim(a, pad=0.04):
    loud = np.flatnonzero(np.abs(a) > 0.01)
    if not len(loud): return a
    p = int(pad * SR)
    return a[max(0, loud[0] - p): loud[-1] + p]

def stretch(a, times):
    """Slower without changing the voice's pitch."""
    if abs(times - 1) < .03: return a
    r = subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "f32le", "-ar", str(SR), "-ac", "1", "-i", "-", "-af", f"atempo={max(.5, 1 / times):.4f}",
                        "-f", "f32le", "-"], input=a.astype("<f4").tobytes(), capture_output=True, check=True)
    return np.frombuffer(r.stdout, "<f4").copy()

class Voice:
    def __init__(self, cfg, silent=False):
        self.cfg, self.silent, self.cache = cfg, silent, {}
        if silent: return
        if cfg["engine"] == "supertonic":
            from supertonic import TTS
            self.tts = TTS(auto_download=True); self.person = self.tts.get_voice_style(voice_name=cfg["person"])
            return
        os.makedirs("models", exist_ok=True)
        for f in ("kokoro-v1.0.onnx", "voices-v1.0.bin"):
            if not os.path.exists(f"models/{f}"):
                print("downloading", f, flush=True)
                urllib.request.urlretrieve(MODEL_URL + f, f"models/{f}.part")
                os.rename(f"models/{f}.part", f"models/{f}")
        from kokoro_onnx import Kokoro
        self.k = Kokoro("models/kokoro-v1.0.onnx", "models/voices-v1.0.bin")

    def one(self, text, lang, slow=False, calm=False):
        text = re.sub(r"[*{}“”]", "", text).replace("…", "...").strip()
        c = self.cfg
        speed = c["french_speed"] if lang == "fr" else c["meaning_speed"] if calm else c["english_speed"]
        if slow:                              # the engine barely slows short words down, so stretch its normal reading
            return stretch(self.one(text, lang), c["slow_times"])
        if self.silent:                       # timing preview without a voice
            return np.zeros(int(SR * (0.35 + len(text) * 0.062 / speed)), np.float32)
        key = (text, lang, speed)
        if key not in self.cache:
            say = text if text[-1] in ".!?" else text + "."
            if c["engine"] == "supertonic":
                np.random.seed(zlib.crc32(say.encode()))          # the same words always sound the same
                a, _ = self.tts.synthesize(say, voice_style=self.person, lang=lang, speed=speed, total_steps=12)
            else:
                a, sr = self.k.create(say, voice=c["kokoro_french" if lang == "fr" else "kokoro_english"], speed=speed,
                                      lang="fr-fr" if lang == "fr" else "en-us")
                a = np.asarray(a, np.float32).ravel()
                a = np.interp(np.arange(int(len(a) * SR / sr)) * sr / SR, np.arange(len(a)), a)
            a = trim(np.asarray(a, np.float32).ravel())
            if len(a) < SR * 0.12: raise RuntimeError(f"the voice produced nothing for: {text}")
            if lang == "fr" and len(a) < SR * .9: a = stretch(a, 1.15)      # single words go by too fast
            self.cache[key] = a * (0.12 / max(1e-4, float(np.sqrt(np.mean(a ** 2)))))
        return self.cache[key]

    def mixed(self, text, calm=False):
        """English text; anything in {braces} is read by the French voice."""
        parts = []
        for i, p in enumerate(re.split(r"[{}]", text)):
            if not re.search(r"\w", p): continue
            parts += [self.one(p.strip(" ,.;:") if i % 2 == 0 and i else p, "fr" if i % 2 else "en", calm=calm), np.zeros(int(.05 * SR), np.float32)]
        return np.concatenate(parts)

def note(f, dur, vol, decay=5.0):
    t = np.arange(int(dur * SR)) / SR
    a = np.sin(2*np.pi*f*t) + .35*np.sin(4*np.pi*f*t)*np.exp(-6*t) + .12*np.sin(8*np.pi*f*t)*np.exp(-14*t)
    return (vol * a * np.exp(-decay * t) * np.minimum(1, t / .004)).astype(np.float32)

def hz(m): return 440 * 2 ** ((m - 69) / 12)

def effect(name):
    if name == "arrive":  seq, v = [(0, 76), (.09, 83)], .10
    elif name == "right": seq, v = [(0, 72), (.08, 76), (.16, 79), (.24, 84)], .13
    elif name == "wrong": seq, v = [(0, 51), (.12, 48)], .22
    elif name == "tick":  seq, v = [(0, 91)], .05
    else:                 seq, v = [(0, 67), (.13, 74), (.26, 79), (.42, 76)], .14   # opening chime
    out = np.zeros(int(1.4 * SR), np.float32)
    for at, m in seq:
        n = note(hz(m), .9, v, 18 if name == "tick" else 6); i = int(at * SR); out[i:i+len(n)] += n
    return out

CHORDS = [[(48,64,67,71),(45,60,64,67),(41,57,60,64),(43,59,62,67)], [(45,60,64,71),(41,57,64,67),(48,64,67,74),(43,59,62,69)],
          [(50,65,69,72),(43,59,65,69),(48,64,67,71),(45,60,64,67)], [(41,57,60,64),(43,59,62,65),(40,55,59,62),(45,60,64,67)]]
STEPS = [[0,1,2,3,2,1,2,3], [0,2,1,3,0,2,3,1], [0,3,2,1,3,2,1,2]]

def music(seconds, seed):
    r = np.random.default_rng(seed)
    ch, st, beat = CHORDS[seed % 4], STEPS[seed % 3], 60 / float(r.integers(88, 108)) / 2
    out = np.zeros(int((seconds + 3) * SR), np.float32); k = 0
    while k * beat < seconds:
        c = ch[(k // 8) % 4]; i = int(k * beat * SR)
        if k % 8 in (0, 5): n = note(hz(c[0]), 1.6, .5, 2.2); out[i:i+len(n)] += n[:len(out)-i]
        if r.random() > .12: n = note(hz(c[st[k % 8]] + 12), .9, .28 * (1 if k % 2 == 0 else .7), 5); out[i:i+len(n)] += n[:len(out)-i]
        k += 1
    return out[:int(seconds * SR)]

def mix(path, seconds, speech, fx, volume, seed):
    n = int(seconds * SR); voice = np.zeros(n, np.float32); sfx = np.zeros(n, np.float32)
    def put(buf, at, a):
        i = int(at * SR); a = a[:max(0, n - i)]; buf[i:i+len(a)] += a
    for at, a in speech: put(voice, at, a)
    for at, name in fx: put(sfx, at, effect(name))
    total = voice + sfx
    if volume:
        talk = np.convolve((np.abs(voice) > .01).astype(np.float32), np.ones(8820, np.float32) / 8820, "same")
        m = music(seconds, seed) * volume * (1 - .55 * np.clip(talk * 3, 0, 1))
        f = int(SR * .8); m[-f:] *= np.linspace(1, 0, f); total = total + m
    total = np.tanh(total * 1.1)
    with wave.open(path, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes((np.clip(total, -1, 1) * 32000).astype("<i2").tobytes())
