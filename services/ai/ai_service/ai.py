"""Timetable-only AI agent (NVIDIA NIM via the OpenAI client).

The model never writes timetables itself. It only turns a request into a short list of *actions*
(JSON) that the app executes with its own solver and validators - so answers stay short, correct and cheap.
Token savers: a compact system prompt, only the data relevant to the request is sent, thinking is switched off,
output is capped, and anything that is not about timetables is refused without further text.
"""
import json
import os
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MODEL = os.getenv("NVIDIA_MODEL", "nvidia/nemotron-3-ultra-550b-a55b")
BASE_URL = os.getenv("NVIDIA_BASE_URL", "https://integrate.api.nvidia.com/v1")
MAX_TOKENS = int(os.getenv("AI_MAX_TOKENS", "700"))
PLACEHOLDERS = {"", "$NVIDIA_API_KEY", "your_key_here", "nvapi-xxxx"}

SYSTEM = """You are the Timetable Studio assistant. Reply with ONE JSON object only, no prose, no markdown:
{"say":"<max 15 words>","actions":[...]}
Actions (use ids/codes from CONTEXT; days Mon..Sun; periods are 1-based):
{"t":"cfg","set":{"start":"HH:MM","n":int,"dur":int,"durs":[int],"days":["Mon"],"fill":bool,"note":str,"breaks":[{"name":str,"after":periodNo,"mins":int}]}}
{"t":"add_dept","code":str,"name":str} {"t":"add_class","dept":str,"year":1-4,"sec":str}
{"t":"add_fac","id":str,"name":str,"dept":str,"teaches":[codes]}
{"t":"add_sub","code":str,"name":str,"dept":str,"year":1-4,"type":"T|L","hours":int,"cr":int,"fac":[ids],"joint":bool}
{"t":"rename","kind":"dept|fac|class|sub","key":str,"name":str,"new_id":str} {"t":"delete","kind":"dept|fac|class|sub","key":str}
{"t":"teach","sub":code,"fac":[ids]} {"t":"gen"}
{"t":"move","class":id,"from":["Mon",1],"to":["Tue",3]} {"t":"set","class":id,"day":"Mon","period":1,"subject":code|"FREE","fac":[ids]}
{"t":"export","fmt":"pdf|xlsx","kind":"class|faculty","ids":[ids]} {"t":"show","kind":"fac|class","key":str}
"gen" rebuilds every timetable with the solver; use it after changing data. If the request is not about timetables answer {"say":"I only handle timetable requests.","actions":[]}. If something is unclear ask ONE short question in "say" with no actions."""

ALLOWED = {"cfg", "add_dept", "add_class", "add_fac", "add_sub", "rename", "delete", "teach", "gen", "move", "set", "export", "show"}
ROM = {"ii": 2, "iii": 3, "iv": 4}


def api_key():
    k = os.getenv("NVIDIA_API_KEY", "").strip().strip('"')
    if k in PLACEHOLDERS:  # also read .env directly, in case the server was started without --env-file
        env = ROOT / ".env"
        if env.exists():
            for line in env.read_text(encoding="utf-8", errors="ignore").splitlines():
                if line.startswith("NVIDIA_API_KEY="):
                    k = line.split("=", 1)[1].strip().strip('"')
    return "" if k in PLACEHOLDERS else k


def configured():
    return bool(api_key())


def context(prompt, st):
    """Only the data the request seems to be about (keeps the prompt - and the bill - small)."""
    p = prompt.lower()
    words = set(re.findall(r"[a-z0-9]+", p))
    deps = [d for d in st.get("DEPS", []) if d["code"].lower() in words or d["name"].lower() in p]
    years = {ROM[w] for w in words if w in ROM} | {int(x) for x in re.findall(r"(?:year|yr|y)\s*([1-4])\b", p)} \
        | {int(x) for x in re.findall(r"-([1-4])[a-z]?\b", p)}
    dcodes = {d["code"] for d in deps}
    subs = []
    for s in st.get("S", []):
        name_words = {w for w in re.findall(r"[a-z0-9]+", s["n"].lower()) if len(w) > 2}
        score = (5 if s["c"].lower() in words else 0) + (4 if s["n"].lower() in p else 0) + len(name_words & words)
        if s["dept"] in dcodes and (not years or s["year"] in years):
            score += 1
        if score >= 2 or (score and s["c"].lower() in words):
            subs.append((score, s))
    subs = [s for _, s in sorted(subs, key=lambda x: -x[0])[:14]]
    fac = []
    for f in st.get("F", []):
        nw = {w for w in re.findall(r"[a-z]+", f[1].lower()) if len(w) > 3}
        if f[0].lower() in words or nw & words:
            fac.append(f)
    cfg = st.get("cfg", {})
    return {"cfg": {k: cfg.get(k) for k in ("start", "n", "dur", "durs", "days", "fill", "breaks") if k in cfg},
            "depts": [[d["code"], d["name"]] for d in st.get("DEPS", [])],
            "classes": [s["id"] for s in st.get("SECS", [])],
            "fac": [[f[0], f[1], f[2]] for f in fac[:12]],
            "subs": [[s["c"], s["n"], s["dept"], s["year"], s["t"], s["w"], s["f"]] for s in subs]}


def chat(messages):
    """The only network call. Returns (text, total_tokens). Tests replace this function."""
    from openai import OpenAI
    client = OpenAI(base_url=BASE_URL, api_key=api_key(), timeout=60)
    r = client.chat.completions.create(model=MODEL, messages=messages, temperature=0.2, top_p=0.9, max_tokens=MAX_TOKENS,
                                       extra_body={"chat_template_kwargs": {"enable_thinking": False}}, stream=False)
    u = getattr(r, "usage", None)
    return r.choices[0].message.content or "", (u.total_tokens if u else 0)


def parse(text):
    text = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M).strip()
    try:
        return json.loads(text)
    except ValueError:
        m = re.search(r"\{.*\}", text, re.S)
        if not m:
            raise ValueError("The assistant did not return a valid plan")
        return json.loads(m.group(0))


def clean(actions):
    out = []
    for a in actions if isinstance(actions, list) else []:
        if isinstance(a, dict) and a.get("t") in ALLOWED:
            out.append({k: v for k, v in a.items() if isinstance(k, str) and len(k) < 20})
    return out[:25]


def plan(prompt, state):
    ctx = json.dumps(context(prompt, state), separators=(",", ":"), ensure_ascii=False)
    text, tokens = chat([{"role": "system", "content": SYSTEM}, {"role": "user", "content": f"CONTEXT {ctx}\nREQUEST {prompt}"}])
    data = parse(text)
    say = str(data.get("say", ""))[:200]
    return {"say": say, "actions": clean(data.get("actions", [])), "tokens": tokens}
