"""Hands finished videos to Buffer, which publishes them to YouTube, Instagram and TikTok."""
import os, re, subprocess, requests
from lessons import plain, fill, GOALS
API = os.environ.get("BUFFER_API_URL", "https://api.buffer.com")

TAGS = {"CA": "#tcfcanada #tefcanada #expressentry #canadapr", "FR": "#livinginfrance #movingtofrance #titredesejour", "EX": "#tcf #tef #delfb2"}

class Limit(Exception):
    """Buffer is not taking more posts for now: its daily limit, or a pause on the free plan."""

class Unsure(Exception):
    """The connection broke after sending, so the post may or may not exist."""

def call(query, variables=None, sending=False):
    try:
        r = requests.post(API, json={"query": query, "variables": variables or {}}, timeout=150,
                          headers={"Authorization": "Bearer " + os.environ["BUFFER_API_KEY"].strip()})
    except requests.RequestException as e:
        if sending and not isinstance(e, requests.ConnectTimeout): raise Unsure(str(e))
        raise RuntimeError(f"could not reach Buffer: {e}")
    if r.status_code in (401, 403): raise RuntimeError("Buffer refused the key. Make a new one and update the BUFFER_API_KEY secret.")
    try: d = r.json()
    except ValueError:
        if sending and r.status_code >= 500: raise Unsure(f"HTTP {r.status_code}")
        raise RuntimeError(f"Buffer answered HTTP {r.status_code}: {r.text[:200]}")
    if d.get("errors") or not d.get("data"): raise RuntimeError(f"Buffer: {d.get('errors') or r.text[:200]}")
    return d["data"]

def channels():
    found = {}
    for org in call("{ account { organizations { id name } } }")["account"]["organizations"]:
        q = "query C($o: OrganizationId!) { channels(input: {organizationId: $o}) { id name service } }"
        for c in call(q, {"o": org["id"]})["channels"]:
            found.setdefault(c["service"].lower(), c)
    return found

def words_list(l):
    k = l["type"]
    ex = l["examples"]
    if k == "facts": return [f"• {plain(i[0])}: {plain(i[1])}" for i in l["items"]]
    return [f"• {plain(i[0])} = {plain(i[1])}" + (f"\n   {ex[n][0]}" if n in ex else "") if k in ("words", "grammar", "listen") else
            f"✗ {plain(i[0])}\n✓ {plain(i[1])}" if k == "mistake" else
            f"• {fill(i[0], i[2])} = {i[3]}" for n, i in enumerate(l["items"])]

def text(l, cfg, platform):
    hook, lv = plain(l["hook"]), l["level"]
    spoil = l["type"] in ("quiz", "listen")
    body = ("Tell me your score in the comments!" if l["type"] == "quiz" else "How many did you catch? Tell me in the comments!") if spoil else "\n".join(words_list(l))
    if l["ask"]: body = f"💬 {plain(l['ask'])}" + ("" if spoil else "\n\n" + body)
    if lv == "QK": body = f"💬 {plain(l['ask'])}"
    end = ("One quick question a day" if lv == "QK" else GOALS[lv] if lv in GOALS else f"Level {lv}, lesson {int(l['id'].split('-')[1])}") + f". Follow {cfg['handle']} for the whole series, from A0 to B2."
    if l["type"] == "facts" and re.search(r"NCLC|T[CE]F|card|citizenship|exam|emergency", str(l["items"]) + l["hook"], re.I): end += "\nGeneral information, not legal advice. Check the official website for today's rules."
    if cfg["website"]: end += f"\nGo deeper: {cfg['website']}" + ("" if platform == "youtube" else " (link in bio)")
    if cfg["voice"]["engine"] == "supertonic": end += "\nVoice: computer-made with Supertonic." if platform == "youtube" else ""
    if cfg["voice"]["engine"] == "kokoro": end += "\nVoice: Kokoro TTS (French voice trained on the SIWIS dataset, CC BY)." if platform == "youtube" else ""
    return f"{hook}\n\n{body}\n\n{end}\n\n{cfg['hashtags']} {TAGS.get(lv, '#frenchquiz' if lv == 'QK' else '#' + lv.lower() + 'french')}" + (" #shorts" if platform == "youtube" else "")

def title(l):
    tail = " | " + ("Quick French quiz" if l["level"] == "QK" else GOALS.get(l["level"], "French " + l["level"]))
    h = plain(l["hook"])
    if len(h) + len(tail) > 95: h = plain(l["title"])
    return h + tail

def existing(path):
    url = f"https://github.com/{os.environ['GITHUB_REPOSITORY']}/releases/download/videos/{os.path.basename(path)}"
    return url if os.environ.get("BUFFER_API_URL") or requests.head(url, allow_redirects=True, timeout=60).status_code == 200 else None

def upload(path):
    """Puts the video in the repository's Releases, which gives it the public link Buffer needs."""
    repo, name = os.environ["GITHUB_REPOSITORY"], os.path.basename(path)
    if subprocess.run(["gh", "release", "view", "videos", "-R", repo], capture_output=True).returncode:
        subprocess.run(["gh", "release", "create", "videos", "-R", repo, "--title", "Finished videos", "--notes", "Made automatically."], check=True)
    subprocess.run(["gh", "release", "upload", "videos", path, "--clobber", "-R", repo], check=True)
    url = f"https://github.com/{repo}/releases/download/videos/{name}"
    if not os.environ.get("BUFFER_API_URL") and requests.head(url, allow_redirects=True, timeout=60).status_code != 200:
        raise RuntimeError("The video link is not public. The repository must be Public (Settings > General > Danger Zone).")
    return url

def schedule(l, cfg, platform, channel, url, due):
    ai = bool(cfg["label_as_ai"])
    meta = {"youtube": {"youtube": {"title": title(l), "categoryId": "27", "privacy": "public", "madeForKids": False, "isAiGenerated": ai}},
            "instagram": {"instagram": {"type": "reel", "shouldShareToFeed": True, "isAiGenerated": ai}},
            "tiktok": {"tiktok": {"isAiGenerated": ai}}}.get(platform)
    if platform == "facebook": meta = {"facebook": {"type": "reel"}}
    inp = {"channelId": channel["id"], "text": text(l, cfg, platform), "schedulingType": "automatic", "mode": "customScheduled",
           "dueAt": due.strftime("%Y-%m-%dT%H:%M:%S.000Z"), "assets": [{"video": {"url": url}}]}
    if meta: inp["metadata"] = meta
    q = """mutation P($i: CreatePostInput!) { createPost(input: $i) { __typename
           ... on PostActionSuccess { post { id } } ... on MutationError { message } } }"""
    r = call(q, {"i": inp}, sending=True)["createPost"]
    if not r.get("post"): raise (Limit if re.search(r"maximum number of posts|posting limit|paused|not available on the free plan", str(r.get("message")), re.I) else RuntimeError)(f"Buffer said no: {r.get('message', r)}")
    return r["post"]["id"]
