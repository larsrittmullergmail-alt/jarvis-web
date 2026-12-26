import base64
import functools
import hashlib
import json
import os
import platform
import re
import secrets
import shutil
import subprocess
import time
import zipfile
from datetime import datetime
from pathlib import Path
from urllib import request

from flask import (
    Flask,
    Response,
    jsonify,
    redirect,
    render_template_string,
    request as freq,
    send_from_directory,
    session,
    stream_with_context,
    url_for,
)

OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")
APP_HOST = os.environ.get("JARVIS_HOST", "0.0.0.0")
APP_PORT = int(os.environ.get("JARVIS_PORT", "8450"))
PUBLIC_URL = os.environ.get("JARVIS_PUBLIC_URL", f"http://java.glass:{APP_PORT}").rstrip("/")
SECRET_KEY = os.environ.get("JARVIS_SECRET", secrets.token_hex(16))
ALLOW_SHELL = os.environ.get("JARVIS_ALLOW_SHELL", "0") == "1"

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "jarvis_omni_data"
USERS_FILE = DATA_DIR / "users.json"
INVITES_FILE = DATA_DIR / "invites.json"
USERS_ROOT = DATA_DIR / "users"
ROUTING_FILE = BASE_DIR / "swarm_routing.json"
ESP_BUILD_DIR = DATA_DIR / "esp32_sketch"
CLIPS_DIR = DATA_DIR / "clips"

for d in (DATA_DIR, USERS_ROOT, ESP_BUILD_DIR, CLIPS_DIR):
    d.mkdir(parents=True, exist_ok=True)

DEFAULT_ROUTING = {
    "money_ig_agent": {
        "label": "IG Monetarisierung",
        "desc": "Zielgruppe, Hooks, Money",
        "model": "qwen3.5:9b",
        "fallback_prefixes": ["qwen3.5", "gemma4", "gemma3", "qwen"],
        "max_tokens": 260,
        "num_ctx": 2048,
        "role": "Instagram-Monetarisierungs-Agent. Leite Zielgruppe, Hooks, Reels, Angebote, Tools und CTAs selbstständig und knapp her. Keine erfundenen Live-Zahlen.",
    },
    "vision_agent": {
        "label": "Screen & Vision",
        "desc": "Sieht Screen & Bilder",
        "model": "gemma4:26b",
        "fallback_prefixes": ["gemma4", "gemma3", "qwen3.5"],
        "max_tokens": 220,
        "num_ctx": 2048,
        "role": "Screen- & Bild-Agent. Sage kurz, was auf dem Bildschirm oder Foto passiert, was auffällt und was als Nächstes zu tun ist.",
    },
    "pc_agent": {
        "label": "PC & System",
        "desc": "Builds, Temps, Fixes",
        "model": "qwen3-coder:30b",
        "fallback_prefixes": ["qwen3-coder", "qwen3.5", "qwen"],
        "max_tokens": 450,
        "num_ctx": 4096,
        "role": "PC-System-Agent. Analysiere Hardware, Kühlung, Netzteile, Windows/Linux-Probleme und Upgrades direkt.",
    },
    "parts_agent": {
        "label": "Bauteile & Specs",
        "desc": "RAM, Boards, Pins",
        "model": "qwen3-coder:30b",
        "fallback_prefixes": ["qwen3-coder", "qwen3.5", "qwen"],
        "max_tokens": 400,
        "num_ctx": 4096,
        "role": "Bauteile-Agent. Prüfe Kompatibilität, Spannungen, Pull-Ups, Alternativen und Stolperfallen.",
    },
    "code_agent": {
        "label": "Code & Scripts",
        "desc": "Python, Tools, Refactor",
        "model": "qwen3-coder:30b",
        "fallback_prefixes": ["qwen3-coder", "qwen3.5", "qwen"],
        "max_tokens": 600,
        "num_ctx": 4096,
        "role": "Code-Agent. Liefere fertigen Code ohne Platzhalter und kurz den Start.",
    },
    "web_agent": {
        "label": "Web & APIs",
        "desc": "Flask, Auth, Streams",
        "model": "qwen3-coder:30b",
        "fallback_prefixes": ["qwen3-coder", "qwen3.5", "qwen"],
        "max_tokens": 500,
        "num_ctx": 4096,
        "role": "Web- & API-Agent. Saubere Routen, JSON-Verträge und Fehlerbehandlung.",
    },
    "esp32_agent": {
        "label": "ESP32 Forge",
        "desc": "C++, Pins, Flashen",
        "model": "qwen3-coder:30b",
        "fallback_prefixes": ["qwen3-coder", "devstral", "qwen3.5", "qwen"],
        "max_tokens": 500,
        "num_ctx": 4096,
        "role": "ESP32-Agent. Kompilierbarer Arduino/C++-Code mit Pin-Kommentaren.",
    },
    "sec_agent": {
        "label": "Security & Lab",
        "desc": "Härtung, Auth, Checks",
        "model": "qwen3-coder:30b",
        "fallback_prefixes": ["qwen3-coder", "deepseek-r1", "qwen3.5"],
        "max_tokens": 450,
        "num_ctx": 4096,
        "role": "Security-Lab-Agent. Defensive Härtung, Auth, Input-Validierung und eigene Lab-Systeme.",
    },
    "clip_agent": {
        "label": "Clip & Hook Lab",
        "desc": "9:16, Schnitt, Prompts",
        "model": "qwen3.5:9b",
        "fallback_prefixes": ["qwen3.5", "qwen3-coder", "qwen"],
        "max_tokens": 260,
        "num_ctx": 2048,
        "role": "Clip-Agent. Hooks, B-Roll, Schnitt-Timings und Video-KI-Prompts.",
    },
    "ocr_agent": {
        "label": "OCR & Docs",
        "desc": "Text & Tabellen",
        "model": "glm-ocr",
        "fallback_prefixes": ["glm-ocr", "gemma4", "qwen3.5"],
        "max_tokens": 400,
        "num_ctx": 2048,
        "role": "OCR-Agent. Extrahiere Texte und Tabellen exakt.",
    },
    "logic_agent": {
        "label": "Logik & Mathe",
        "desc": "Rechnung, Debug",
        "model": "deepseek-r1:14b",
        "fallback_prefixes": ["deepseek-r1", "qwen3.5", "deepseek"],
        "max_tokens": 450,
        "num_ctx": 4096,
        "role": "Logik-Agent. Erst Ergebnis, dann knapp der Weg.",
    },
    "ops_agent": {
        "label": "Ops & Tempo",
        "desc": "Tasks, Checklisten",
        "model": "qwen3.5:9b",
        "fallback_prefixes": ["qwen3.5", "gemma3", "qwen"],
        "max_tokens": 250,
        "num_ctx": 2048,
        "role": "Ops-Agent. Zerlege Ziele in sofort machbare Schritte.",
    },
}

QUIZ_BANK = [
    {"topic": "Python", "q": "Was macht dict.get('x', 0), wenn 'x' fehlt?", "a": "Gibt 0 zurück ohne KeyError."},
    {"topic": "ESP32", "q": "Warum nutzt man bei Tastern oft INPUT_PULLUP?", "a": "Verhindert offene/flackernde Pins ohne externen Widerstand."},
    {"topic": "Web-Sec", "q": "Was bringt PBKDF2 + Salt bei Passwörtern?", "a": "Erschwert Rainbow-Tables und bremst Brute-Force."},
    {"topic": "PC-Bau", "q": "Wozu dienen Abstandshalter am Mainboard?", "a": "Verhindert Kurzschlüsse zum Gehäuse."},
]

DEFAULT_ESP_SKETCH = """void setup() {
  Serial.begin(115200);
  pinMode(2, OUTPUT);
}

void loop() {
  digitalWrite(2, HIGH);
  Serial.println("ESP32 OK");
  delay(1000);
  digitalWrite(2, LOW);
  delay(1000);
}
"""

ALLOWED_OPEN_URLS = {
    "youtube": "https://www.youtube.com/",
    "instagram": "https://www.instagram.com/",
    "github": "https://github.com/",
    "discord": "https://discord.com/app",
}


def diag(msg: str) -> None:
    print(f"[JARVIS-DIAG] {msg}", flush=True)


def hash_pw(password: str, salt: str | None = None) -> str:
    salt = salt or secrets.token_hex(8)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 150_000)
    return f"{salt}${digest.hex()}"


def verify_pw(password: str, stored: str) -> bool:
    try:
        salt, _ = stored.split("$", 1)
        return secrets.compare_digest(hash_pw(password, salt), stored)
    except Exception:
        return False


def read_json(path: Path, default):
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        diag(f"JSON read warning ({path.name}): {exc}")
        return default


def write_json(path: Path, data) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


if not USERS_FILE.exists():
    write_json(
        USERS_FILE,
        {
            "lars": {"password": hash_pw("lauf"), "role": "admin"},
            "rolf": {"password": hash_pw("Berni"), "role": "user"},
            "tanja": {"password": hash_pw("Tanja"), "role": "user"},
            "niklas": {"password": hash_pw("Niklas"), "role": "user"},
        },
    )

if not INVITES_FILE.exists():
    write_json(INVITES_FILE, [])

if not ROUTING_FILE.exists():
    write_json(ROUTING_FILE, DEFAULT_ROUTING)


def load_routing() -> dict:
    raw = read_json(ROUTING_FILE, {})
    merged = {k: dict(v) for k, v in DEFAULT_ROUTING.items()}
    if isinstance(raw, dict):
        for k, v in raw.items():
            if k in merged and isinstance(v, dict):
                merged[k].update(v)
    return merged


def ollama_json(path: str, payload: dict | None = None, timeout: int = 120) -> dict:
    url = f"{OLLAMA_URL}{path}"
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    req = request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"},
        method="GET" if payload is None else "POST",
    )
    with request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def installed_models() -> list[str]:
    try:
        data = ollama_json("/api/tags", timeout=4)
        return [m.get("name", "") for m in data.get("models", []) if m.get("name")]
    except Exception:
        return []


def resolve_model(cfg: dict, installed: list[str]) -> str:
    wanted = str(cfg.get("model", "")).strip()
    if not installed:
        chosen = wanted or "qwen3.5:9b"
        diag(f"resolve fallback (no tags): wanted={wanted} -> {chosen}")
        return chosen
    if wanted in installed:
        diag(f"resolve exact: {wanted}")
        return wanted
    for pref in cfg.get("fallback_prefixes", []):
        hit = next((m for m in installed if m.startswith(pref)), None)
        if hit:
            diag(f"resolve prefix({pref}): wanted={wanted} -> {hit}")
            return hit
    chosen = installed[0]
    diag(f"resolve first installed: wanted={wanted} -> {chosen}")
    return chosen


def detect_serial_ports() -> list[str]:
    ports: list[str] = []
    cli = shutil.which("arduino-cli")
    if cli:
        try:
            res = subprocess.run([cli, "board", "list", "--format", "json"], capture_output=True, text=True, timeout=10)
            data = json.loads(res.stdout or "{}")
            for entry in data.get("detected_ports", data if isinstance(data, list) else []):
                addr = ((entry.get("port") or {}).get("address") or "").strip()
                if addr and addr not in ports:
                    ports.append(addr)
        except Exception:
            pass
    try:
        import serial.tools.list_ports  # type: ignore

        for p in serial.tools.list_ports.comports():
            if p.device and p.device not in ports:
                ports.append(p.device)
    except Exception:
        pass
    return ports


def pc_specs() -> dict:
    total, used, free = shutil.disk_usage(BASE_DIR)
    info = {
        "os": f"{platform.system()} {platform.release()}",
        "machine": platform.machine(),
        "python": platform.python_version(),
        "cpu_threads": os.cpu_count() or 0,
        "disk_free_gb": round(free / (1024**3), 1),
        "disk_total_gb": round(total / (1024**3), 1),
        "arduino_cli": bool(shutil.which("arduino-cli")),
        "ffmpeg": bool(shutil.which("ffmpeg")),
        "ram_gb": None,
    }
    try:
        import psutil  # type: ignore

        info["ram_gb"] = round(psutil.virtual_memory().total / (1024**3), 1)
        info["ram_used_pct"] = psutil.virtual_memory().percent
    except Exception:
        pass
    return info


def user_dir(username: str) -> Path:
    safe = re.sub(r"[^a-zA-Z0-9_-]", "_", username.lower())
    d = USERS_ROOT / safe
    d.mkdir(parents=True, exist_ok=True)
    (d / "uploads").mkdir(parents=True, exist_ok=True)
    for name, val in {
        "tasks.json": [],
        "memory.json": [],
        "logs.json": [],
        "history.json": [],
        "quiz.json": {"score": 0, "asked": 0},
    }.items():
        p = d / name
        if not p.exists():
            write_json(p, val)
    return d


def append_log(ud: Path, agent: str, detail: str) -> None:
    logs = read_json(ud / "logs.json", [])
    logs.append({"at": datetime.now().strftime("%H:%M:%S"), "agent": agent, "detail": detail[:180]})
    write_json(ud / "logs.json", logs[-250:])


def save_chat_entry(ud: Path, role: str, text: str, image_name: str | None = None) -> None:
    hist = read_json(ud / "history.json", [])
    hist.append({
        "at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "role": role,
        "text": text[:1000],
        "image": image_name,
    })
    write_json(ud / "history.json", hist[-200:])


def save_uploaded_image(ud: Path, b64_data: str) -> str:
    raw = base64.b64decode(b64_data, validate=True)
    fname = f"{datetime.now().strftime('%Y%m%d_%H%M%S')}_{secrets.token_hex(3)}.jpg"
    (ud / "uploads" / fname).write_bytes(raw)
    return fname


def current_role() -> str:
    u = session.get("user", "")
    users = read_json(USERS_FILE, {})
    return (users.get(u) or {}).get("role", "user")


def login_required(fn):
    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        if not session.get("user"):
            if freq.path.startswith("/api/"):
                return jsonify({"error": "Nicht eingeloggt."}), 401
            return redirect(url_for("login"))
        return fn(*args, **kwargs)
    return wrapper


app = Flask(__name__)

import os
from flask import send_from_directory

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

@app.route("/manifest.json")
def pwa_manifest():
    return send_from_directory(BASE_DIR, "manifest.json", mimetype="application/manifest+json")

@app.route("/sw.js")
def pwa_sw():
    resp = send_from_directory(BASE_DIR, "sw.js", mimetype="application/javascript")
    resp.headers["Service-Worker-Allowed"] = "/"


app.secret_key = SECRET_KEY

LOGIN_HTML = """<!doctype html><html lang="de"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>java.glass // Login</title>
<style>
body{margin:0;min-height:100vh;display:grid;place-items:center;background:#070a10;color:#f1f5f9;font-family:Inter,system-ui,sans-serif}
form{width:min(390px,92vw);background:#0f1522;border:1px solid #1f2b42;border-radius:18px;padding:26px;display:flex;flex-direction:column;gap:12px}
input,button{padding:12px;border-radius:12px;border:1px solid #263552;background:#090d16;color:#fff;font:inherit}
button{background:#38bdf8;color:#051018;border:0;font-weight:800;cursor:pointer}
.err{color:#fda4af;font-size:13px}.hint{font-size:12px;color:#94a3b8}
</style></head><body>
<form method="post">
  <h2 style="margin:0">Jarvis Studio · java.glass</h2>
  {% if invite_code %}<div class="hint">Invite aktiv: Account-Name & Passwort festlegen.</div>{% endif %}
  {% if msg %}<div class="err">{{ msg }}</div>{% endif %}
  <input name="username" placeholder="Benutzername" required autofocus>
  <input name="password" type="password" placeholder="Passwort" required>
  <button type="submit">Starten</button>
</form></body></html>"""

OMNI_HTML = """<!doctype html><html lang="de"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Jarvis Studio · java.glass</title>
<style>
*{box-sizing:border-box}
body{margin:0;min-height:100dvh;background:#070a10;color:#e2e8f0;font-family:Inter,system-ui,sans-serif;display:flex;flex-direction:column}
header{position:sticky;top:0;z-index:30;display:flex;gap:8px;flex-wrap:wrap;align-items:center;justify-content:space-between;padding:10px 16px;background:rgba(10,14,23,.92);backdrop-filter:blur(12px);border-bottom:1px solid #1b2538}
.pill{font-size:12px;color:#94a3b8;padding:5px 10px;border:1px solid #1f2b42;border-radius:999px}
button,input,textarea,select{font:inherit;color:#f8fafc;background:#0e1420;border:1px solid #24324d;border-radius:11px;padding:9px 12px}
button{cursor:pointer}
button.go{background:#38bdf8;color:#051018;border:0;font-weight:800}
button.active{border-color:#38bdf8;color:#38bdf8}
.main{display:grid;grid-template-columns:340px minmax(0,1fr);gap:14px;padding:14px;max-width:1520px;width:100%;margin:0 auto;flex:1}
@media(max-width:980px){.main{grid-template-columns:1fr}}
.col{display:flex;flex-direction:column;gap:12px}
.card{background:#0d1320;border:1px solid #1c273c;border-radius:16px;padding:14px;display:flex;flex-direction:column;gap:10px}
.agents{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px}
.agent-btn{text-align:left;padding:10px;border-radius:12px;background:#0a0f1a;border:1px solid #1d283e;display:flex;flex-direction:column;gap:2px}
.agent-btn.active{border-color:#38bdf8;background:#0f1d30}
.agent-btn small{color:#94a3b8;font-size:11px}

.orb-bar{display:flex;align-items:center;justify-content:space-between;gap:12px;padding:10px 14px;border-radius:14px;background:#090e18;border:1px solid #1b2840}
.orb-wrap{display:flex;align-items:center;gap:12px}
.orb{width:46px;height:46px;border-radius:999px;background:radial-gradient(circle at 32% 30%,#7dd3fc,#0284c7 62%,#082f49);box-shadow:0 0 18px rgba(56,189,248,.28);transition:transform .18s ease,box-shadow .18s ease}
.orb.listen{animation:orbListen 1.1s ease-in-out infinite;background:radial-gradient(circle at 32% 30%,#6ee7b7,#059669 65%,#064e3b)}
.orb.speak{animation:orbSpeak .55s ease-in-out infinite;box-shadow:0 0 32px rgba(56,189,248,.75)}
@keyframes orbListen{0%,100%{transform:scale(.95)}50%{transform:scale(1.12)}}
@keyframes orbSpeak{0%,100%{transform:scale(1)}50%{transform:scale(1.22)}}

.feed{min-height:330px;max-height:54vh;overflow:auto;display:flex;flex-direction:column;gap:8px}
.msg{padding:11px 13px;border-radius:13px;max-width:86%;white-space:pre-wrap;font-size:14px;line-height:1.45;cursor:pointer}
.msg.me{align-self:flex-end;background:#13334b;border:1px solid #245c85}
.msg.bot{align-self:flex-start;background:#090d16;border:1px solid #1d283e}
.msg.sys{align-self:center;background:#1a150b;border:1px solid #594414;font-size:12px}
.think-note{color:#94a3b8;font-size:12px;border-left:2px solid #38bdf8;padding-left:8px;margin-bottom:6px}
.row{display:flex;gap:8px;flex-wrap:wrap;align-items:center}
.list{display:flex;flex-direction:column;gap:6px;max-height:200px;overflow:auto}
.item{padding:8px 10px;border-radius:10px;background:#090d16;border:1px solid #1b2538;font-size:12px;display:flex;justify-content:space-between;gap:8px;flex-wrap:wrap}
.drawer{position:fixed;top:0;right:0;height:100dvh;width:min(410px,95vw);background:#0b101b;border-left:1px solid #202d46;padding:16px;display:none;flex-direction:column;gap:12px;z-index:50;overflow:auto}
.drawer.open{display:flex}
a.lnk{color:#38bdf8;text-decoration:none;font-size:12px;padding:6px 10px;border:1px solid #1f2b42;border-radius:10px;background:#090d16}
.thumb{max-height:96px;border-radius:10px;border:1px solid #1f2b42;display:none}
</style></head><body>
<header>
  <div class="row">
    <strong>JARVIS STUDIO · java.glass</strong>
    <span class="pill">{{ username }} ({{ role }})</span>
    <span class="pill" id="ollama-pill">Ollama: ...</span>
    <span class="pill" id="shell-pill">Shell: {{ 'AN' if allow_shell else 'AUS' }}</span>
  </div>
  <div class="row">
    <button id="tts-btn" class="active" onclick="toggleTTS()">Voice AN</button>
    <button id="live-btn" onclick="toggleLiveScreen()">Live-Screen AUS</button>
    <button onclick="stopAll()">Stopp</button>
    <button onclick="toggleDrawer()">Leute, Tasks & Logs</button>
    <a class="lnk" href="/logout">Logout</a>
  </div>
</header>

<div class="main">
  <div class="col">
    <div class="card">
      <div class="row" style="justify-content:space-between">
        <strong style="font-size:13px">Agenten-Schwarm</strong>
        <span class="pill" id="active-model">-</span>
      </div>
      <div class="agents" id="agents-grid"></div>
    </div>

    <div class="card">
      <div class="row">
        <button class="active" data-tool="money" onclick="openTool('money')">IG Money</button>
        <button data-tool="pc" onclick="openTool('pc')">PC Specs</button>
        <button data-tool="clips" onclick="openTool('clips')">Clips</button>
        <button data-tool="esp" onclick="openTool('esp')">ESP32</button>
        <button data-tool="screen" onclick="openTool('screen')">Screen</button>
        <button data-tool="quiz" onclick="openTool('quiz')">Quiz</button>
      </div>

      <div id="tool-money">
        <button class="go" onclick="coachInstagramScreen()">IG-Screen checken & Video-Ideen</button>
        <input id="ig-ctx" placeholder="Optional: Richtung (sonst entscheidet Jarvis)">
        <button onclick="runMoneyIG()">Zielgruppe & Money-Plan</button>
        <div class="item" id="ig-coach-out">Teile dein IG-Fenster und klick oben.</div>
      </div>

      <div id="tool-pc" style="display:none">
        <button class="go" onclick="loadPcSpecs()">Hardware & Tools prüfen</button>
        <div class="item" id="pc-out">Noch nicht geladen.</div>
      </div>

      <div id="tool-clips" style="display:none">
        <input type="file" id="clip-file" accept="video/*">
        <div class="row">
          <input type="number" id="clip-sec" value="20" min="5" max="90" style="width:82px">
          <label class="pill"><input type="checkbox" id="clip-916" checked> 9:16</label>
          <button onclick="sliceClip()">Schneiden</button>
          <button class="go" onclick="makeClipPack()">Post-ZIP bauen</button>
        </div>
        <input id="clip-idea" placeholder="Thema/Hook für Caption & Video-Prompt...">
        <button onclick="makeVideoPrompt()">Video-Prompt bauen</button>
        <div class="item" id="clip-prompt-out">-</div>
        <div class="list" id="clip-list"></div>
      </div>

      <div id="tool-esp" style="display:none">
        <div class="row">
          <select id="esp-fqbn"><option value="esp32:esp32:esp32">ESP32</option><option value="esp32:esp32:esp32s3">ESP32-S3</option></select>
          <select id="esp-port"><option value="">Port</option></select>
          <button onclick="refreshPorts()">Scan</button>
        </div>
        <textarea id="esp-code" rows="5">{{ default_esp }}</textarea>
        <label class="pill"><input type="checkbox" id="esp-confirm"> Flash-Freigabe</label>
        <div class="row">
          <button onclick="espRun('compile')">Compile</button>
          <button class="go" onclick="espRun('flash')">Flash</button>
        </div>
        <div class="item" id="esp-out">Bereit.</div>
      </div>

      <div id="tool-screen" style="display:none">
        <input id="scr-q" value="Was siehst du auf dem Screen und was soll ich als Nächstes tun?">
        <div class="row">
          <button class="go" onclick="checkScreen()">1 Frame</button>
          <button onclick="toggleLiveScreen()">Live-Watch</button>
        </div>
        <div class="item" id="scr-out">Kein Frame.</div>
      </div>

      <div id="tool-quiz" style="display:none">
        <div class="row"><button class="go" onclick="nextQuiz()">Frage</button><span class="pill" id="quiz-score">0/0</span></div>
        <div class="item" id="quiz-q">Klick auf Frage.</div>
        <input id="quiz-a" placeholder="Antwort...">
        <button onclick="checkQuiz()">Prüfen</button>
        <div class="item" id="quiz-out">-</div>
      </div>
    </div>
  </div>

  <div class="col">
    <div class="card" style="flex:1">
      <div class="orb-bar">
        <div class="orb-wrap">
          <div class="orb" id="orb" onclick="startMic()" title="Klicken zum Reden"></div>
          <div>
            <strong id="active-title">IG Monetarisierung</strong>
            <div class="pill" id="orb-status" style="border:0;padding:0">Reden, Screen teilen oder tippen</div>
          </div>
        </div>
        <div class="row">
          <a class="lnk" href="https://www.instagram.com/" target="_blank" rel="noopener">Instagram</a>
          <a class="lnk" href="https://www.youtube.com/" target="_blank" rel="noopener">YouTube</a>
          <a class="lnk" href="https://github.com/" target="_blank" rel="noopener">GitHub</a>
        </div>
      </div>

      <img id="attached-preview" class="thumb" alt="Vorschau">
      <div class="feed" id="feed"></div>
      <div class="row">
        <label class="lnk" style="cursor:pointer">Bild <input type="file" id="chat-img" accept="image/*" hidden onchange="onAttachImage(this)"></label>
        <label class="lnk" style="cursor:pointer">Bilder/Ordner freigeben <input type="file" id="share-folder" accept="image/*" webkitdirectory multiple hidden onchange="uploadSharedImages(this)"></label>
        <input id="cmd-in" placeholder="Reden oder tippen (Enter = Senden) · Klick auf Nachricht = Vorlesen" onkeydown="if(event.key==='Enter'&&!event.shiftKey){event.preventDefault();runCmd();}">
        <button onclick="startMic()">Mic</button>
        <button class="go" id="run-btn" onclick="runCmd()">RUN</button>
      </div>
    </div>
  </div>
</div>

<aside class="drawer" id="drawer">
  <div class="row" style="justify-content:space-between"><strong>Leute, Tasks, Memory & Logs</strong><button onclick="toggleDrawer()">Zu</button></div>
  <a class="lnk" href="/api/export/bundle" download="jarvis_bundle.json">Export JSON (Tasks/Memory/Logs)</a>
  <div class="item" style="flex-direction:column">
    <strong>Nutzer anlegen / Invite (Admin)</strong>
    <div class="row">
      <input id="u-name" placeholder="Name" style="width:110px">
      <input id="u-pass" placeholder="Passwort" style="width:110px">
      <select id="u-role"><option value="user">user</option><option value="admin">admin</option></select>
    </div>
    <div class="row">
      <button class="go" onclick="addUser()">Anlegen</button>
      <button onclick="makeInvite()">Invite-Link</button>
    </div>
    <div id="inv-out" style="word-break:break-all;color:#38bdf8">-</div>
  </div>
  <div class="list" id="users-box"></div>
  <strong>Tasks</strong><div class="list" id="tasks-box"></div>
  <strong>Memory</strong><div class="list" id="mem-box"></div>
  <strong>Logs</strong><div class="list" id="logs-box"></div>
</aside>

<script>
let ROUTING = {{ routing_json | safe }};
const ROLE = "{{ role }}";
let activeAgent = "money_ig_agent", ttsOn = true, currentQuiz = null, attachedImg = "";
let screenStream = null, liveTimer = null, liveBusy = false, cmdBusy = false, activeAbort = null;

function setOrb(state, label){
  const o = document.getElementById("orb");
  o.classList.remove("listen", "speak");
  if(state) o.classList.add(state);
  if(label) document.getElementById("orb-status").textContent = label;
}
function stopAll(){
  if("speechSynthesis" in window) speechSynthesis.cancel();
  if(activeAbort){ activeAbort.abort(); activeAbort = null; }
  cmdBusy = false;
  document.getElementById("run-btn").disabled = false;
  setOrb("", liveStreamActive() ? "Live-Screen aktiv" : "Gestoppt");
}
function toggleTTS(){
  ttsOn = !ttsOn;
  document.getElementById("tts-btn").textContent = ttsOn ? "Voice AN" : "Voice AUS";
  if(!ttsOn){ speechSynthesis.cancel(); setOrb("", "Voice aus"); }
}
function speak(t){
  if(!ttsOn || !("speechSynthesis" in window)) return;
  const c = String(t||"").replace(/[*_`#>-]/g," ").trim(); if(!c) return;
  speechSynthesis.cancel();
  const u = new SpeechSynthesisUtterance(c.slice(0,550));
  u.lang = "de-DE";
  u.onstart = () => setOrb("speak", "Jarvis redet...");
  u.onend = u.onerror = () => setOrb("", liveStreamActive() ? "Live-Screen aktiv" : "Bereit");
  speechSynthesis.speak(u);
}
function liveStreamActive(){ return !!(screenStream && liveTimer); }

function onAttachImage(inp){
  const f = inp.files && inp.files[0]; if(!f) return;
  const rd = new FileReader();
  rd.onload = () => { attachedImg = rd.result; const im = document.getElementById("attached-preview"); im.src = attachedImg; im.style.display = "block"; };
  rd.readAsDataURL(f);
}
async function uploadSharedImages(inp){
  const files = Array.from(inp.files || []).filter(f => f.type.startsWith("image/"));
  if(!files.length) return;
  const cap = Math.min(files.length, 20);
  for(const f of files.slice(0, cap)){
    const fd = new FormData(); fd.append("image", f);
    await fetch("/api/upload/image", {method:"POST", body:fd});
  }
  addMsg(`${cap} Bild(er) freigegeben & hochgeladen.`, "sys");
  inp.value = "";
  refreshState();
}
function toggleDrawer(){ document.getElementById("drawer").classList.toggle("open"); loadUsers(); }

function openTool(name){
  for(const k of ["money","pc","clips","esp","screen","quiz"]){
    const el = document.getElementById("tool-"+k);
    el.style.display = k===name ? "flex" : "none";
    el.style.flexDirection = "column"; el.style.gap = "8px";
  }
  document.querySelectorAll("[data-tool]").forEach(b => b.classList.toggle("active", b.dataset.tool===name));
  if(name==="pc") loadPcSpecs();
  if(name==="esp") refreshPorts();
}
function renderAgents(){
  const g = document.getElementById("agents-grid"); g.innerHTML = "";
  for(const [k, v] of Object.entries(ROUTING)){
    const b = document.createElement("button");
    b.className = "agent-btn" + (k===activeAgent?" active":"");
    b.innerHTML = `<b>${v.label}</b><small>${v.desc || v.model}</small>`;
    b.onclick = () => { activeAgent = k; syncActive(); };
    g.appendChild(b);
  }
  syncActive();
}
function syncActive(){
  const cfg = ROUTING[activeAgent] || {};
  document.getElementById("active-title").textContent = cfg.label || activeAgent;
  document.getElementById("active-model").textContent = cfg.model || "-";
}
function addMsg(text, cls){
  const f = document.getElementById("feed");
  const d = document.createElement("div"); d.className = "msg " + cls; d.textContent = text;
  d.onclick = () => speak(text);
  f.appendChild(d); f.scrollTop = f.scrollHeight; return d;
}
function startMic(){
  const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  if(!SR) return addMsg("Kein Mic im Browser.", "sys");
  const r = new SR(); r.lang = "de-DE";
  setOrb("listen", "Hört zu...");
  r.onresult = e => { document.getElementById("cmd-in").value = e.results[0][0].transcript; runCmd(); };
  r.onerror = r.onend = () => { if(!speechSynthesis.speaking && !cmdBusy) setOrb("", "Bereit"); };
  r.start();
}
async function runCmd(overrideText){
  if(cmdBusy) return;
  const inp = document.getElementById("cmd-in");
  const text = (overrideText ?? inp.value).trim();
  if(!text && !attachedImg) return;
  if(overrideText === undefined) inp.value = "";
  const imgToSend = attachedImg; attachedImg = "";
  document.getElementById("attached-preview").style.display = "none";

  cmdBusy = true;
  document.getElementById("run-btn").disabled = true;
  activeAbort = new AbortController();

  addMsg(text || "[Bild gesendet]", "me");
  const box = addMsg("", "bot");
  const thinkEl = document.createElement("div"); thinkEl.className = "think-note"; thinkEl.textContent = "Verbinde mit Ollama...";
  const ansEl = document.createElement("div");
  box.appendChild(thinkEl); box.appendChild(ansEl);
  setOrb("listen", "Denkt...");

  let full = "", thinking = "", gotAny = false;
  const started = Date.now();
  const hb = setInterval(() => {
    if(!gotAny) thinkEl.textContent = `Warte auf 1. Token... (${Math.round((Date.now()-started)/1000)}s)`;
  }, 1000);

  try{
    if(imgToSend){
      const r = await fetch("/api/vision", {method:"POST",headers:{"Content-Type":"application/json"},signal:activeAbort.signal,body:JSON.stringify({question:text || "Beschreibe das Bild und sag mir, was ich damit machen kann.", image:imgToSend})});
      const d = await r.json(); full = d.reply || d.error || "Leer.";
      thinkEl.remove(); ansEl.textContent = full; speak(full); return;
    }

    const res = await fetch("/api/cmd", {method:"POST",headers:{"Content-Type":"application/json"},signal:activeAbort.signal,body:JSON.stringify({agent:activeAgent, text})});
    const reader = res.body.getReader(); const dec = new TextDecoder();
    let buf = "";
    while(true){
      const {value, done} = await reader.read(); if(done) break;
      buf += dec.decode(value,{stream:true});
      const parts = buf.split("\\n"); buf = parts.pop() || "";
      for(const line of parts){
        if(!line.trim()) continue;
        const ev = JSON.parse(line);
        if(ev.status){ thinkEl.textContent = ev.status; }
        if(ev.sys){ clearInterval(hb); thinkEl.remove(); box.className = "msg sys"; box.textContent = ev.reply; full = ev.reply; }
        if(ev.open_url){ window.open(ev.open_url, "_blank", "noopener"); }
        if(ev.thinking){ gotAny = true; thinking += ev.thinking; thinkEl.textContent = "Denkt: " + thinking.slice(-160); setOrb("listen", "Denkt..."); }
        if(ev.token){ gotAny = true; full += ev.token; ansEl.textContent = full; setOrb("speak", "Antwortet..."); document.getElementById("feed").scrollTop = document.getElementById("feed").scrollHeight; }
        if(ev.error){ gotAny = true; thinkEl.textContent = "Fehler"; ansEl.textContent = ev.error; full = ev.error; }
      }
    }
    if(!full){ ansEl.textContent = "Keine Antwort-Tokens erhalten (prüfe Modell / Ollama-Log)."; }
    else { if(thinkEl.parentNode) thinkEl.remove(); speak(full); }
  }catch(e){
    if(e.name !== "AbortError") ansEl.textContent = "Fehler: " + e.message;
  }finally{
    clearInterval(hb);
    cmdBusy = false; activeAbort = null;
    document.getElementById("run-btn").disabled = false;
    refreshState();
  }
}

async function captureFrameFromStream(stream){
  const v = document.createElement("video"); v.srcObject = stream;
  await v.play();
  const c = document.createElement("canvas"); c.width = 1280; c.height = 720;
  c.getContext("2d").drawImage(v, 0, 0, 1280, 720);
  return c.toDataURL("image/jpeg", 0.72);
}

async function coachInstagramScreen(){
  try{
    const st = screenStream || await navigator.mediaDevices.getDisplayMedia({video:true,audio:false});
    const frame = await captureFrameFromStream(st);
    if(!screenStream) st.getVideoTracks().forEach(t => t.stop());
    setOrb("listen", "Analysiert IG-Screen...");
    const ctx = document.getElementById("ig-ctx").value.trim();
    const r = await fetch("/api/ig/screen-coach", {method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({image:frame, context:ctx})});
    const d = await r.json(); const reply = d.reply || d.error || "Leer.";
    document.getElementById("ig-coach-out").textContent = reply;
    addMsg("IG-Coach: " + reply, "bot");
    speak(reply);
  }catch(e){ document.getElementById("ig-coach-out").textContent = e.message; }
}

async function checkScreen(){
  try{
    const st = screenStream || await navigator.mediaDevices.getDisplayMedia({video:true,audio:false});
    const frame = await captureFrameFromStream(st);
    if(!screenStream) st.getVideoTracks().forEach(t => t.stop());
    const r = await fetch("/api/vision",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({question:document.getElementById("scr-q").value,image:frame})});
    const d = await r.json(); const reply = d.reply || d.error || "Leer.";
    document.getElementById("scr-out").textContent = reply; addMsg("Screen-Check: " + reply, "bot"); speak(reply);
  }catch(e){ document.getElementById("scr-out").textContent = e.message; }
}

async function toggleLiveScreen(){
  const btn = document.getElementById("live-btn");
  if(liveStreamActive()){
    clearInterval(liveTimer); liveTimer = null;
    screenStream.getVideoTracks().forEach(t => t.stop()); screenStream = null;
    btn.textContent = "Live-Screen AUS"; btn.classList.remove("active"); setOrb("", "Bereit"); return;
  }
  try{
    screenStream = await navigator.mediaDevices.getDisplayMedia({video:true,audio:false});
    btn.textContent = "Live-Screen AN"; btn.classList.add("active"); setOrb("listen", "Live-Screen aktiv (alle 5s)");
    const tick = async () => {
      if(!screenStream || liveBusy || cmdBusy || speechSynthesis.speaking) return;
      liveBusy = true;
      try{
        const frame = await captureFrameFromStream(screenStream);
        const r = await fetch("/api/vision",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({question:"Kurz (max 2 Sätze): Was ist auf dem Screen und was fällt dir auf?",image:frame})});
        const d = await r.json();
        if(d.reply){ document.getElementById("scr-out").textContent = d.reply; addMsg("Live-Screen: " + d.reply, "bot"); speak(d.reply); }
      }finally{ liveBusy = false; }
    };
    tick(); liveTimer = setInterval(tick, 5000);
  }catch(e){ document.getElementById("scr-out").textContent = e.message; }
}

function runMoneyIG(){
  activeAgent = "money_ig_agent"; renderAgents();
  const c = document.getElementById("ig-ctx").value.trim();
  runCmd(`Finde selbstständig Zielgruppe, Monetarisierungs-Weg, 3 Reel-Hooks, Tools und nächste Schritte${c ? " für: " + c : ""}.`);
}
async function loadPcSpecs(){
  const d = await (await fetch("/api/pc/specs")).json();
  document.getElementById("pc-out").textContent = `${d.os} (${d.machine}) · CPU ${d.cpu_threads} · RAM ${d.ram_gb ?? "?"} GB · Disk ${d.disk_free_gb}/${d.disk_total_gb} GB · ffmpeg:${d.ffmpeg?"OK":"nein"} · cli:${d.arduino_cli?"OK":"nein"}`;
}
async function sliceClip(){
  const f = document.getElementById("clip-file").files[0]; if(!f) return;
  const fd = new FormData(); fd.append("video", f); fd.append("seconds", document.getElementById("clip-sec").value || "20"); fd.append("shorts", document.getElementById("clip-916").checked ? "1" : "0");
  const r = await fetch("/api/clips/slice",{method:"POST",body:fd}); const d = await r.json();
  const box = document.getElementById("clip-list"); box.innerHTML = "";
  for(const c of d.clips || []){ box.innerHTML += `<div class="item"><a class="lnk" href="${c.url}" download="${c.name}">${c.name}</a></div>`; }
}
async function makeClipPack(){
  const f = document.getElementById("clip-file").files[0]; if(!f) return;
  const fd = new FormData(); fd.append("video", f); fd.append("seconds", document.getElementById("clip-sec").value || "20");
  fd.append("shorts", document.getElementById("clip-916").checked ? "1" : "0"); fd.append("idea", document.getElementById("clip-idea").value || "Reel Hook");
  const r = await fetch("/api/clips/pack",{method:"POST",body:fd}); const d = await r.json();
  const box = document.getElementById("clip-list");
  if(d.zip_url) box.innerHTML = `<div class="item"><a class="lnk" href="${d.zip_url}" download="jarvis_post_pack.zip">Download: Post-ZIP (${d.count} Clips + Caption)</a></div>` + box.innerHTML;
}
async function makeVideoPrompt(){
  const idea = document.getElementById("clip-idea").value.trim() || "Kurzer Hook-Clip für Reels";
  const r = await fetch("/api/clips/prompt",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({idea})});
  const d = await r.json(); const out = d.reply || d.error || "Leer.";
  document.getElementById("clip-prompt-out").textContent = out; speak(out);
}
async function refreshPorts(){
  const s = document.getElementById("esp-port"); const r = await (await fetch("/api/esp32/ports")).json();
  s.innerHTML = '<option value="">Port</option>';
  for(const p of r.ports || []){ s.innerHTML += `<option value="${p}">${p}</option>`; }
}
async function espRun(mode){
  const r = await fetch("/api/esp32/"+mode,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({fqbn:document.getElementById("esp-fqbn").value,port:document.getElementById("esp-port").value,code:document.getElementById("esp-code").value,confirm:document.getElementById("esp-confirm").checked})});
  const d = await r.json(); document.getElementById("esp-out").textContent = d.output || d.error || "Fertig.";
}
async function nextQuiz(){ const r = await (await fetch("/api/quiz/next")).json(); currentQuiz = r; document.getElementById("quiz-q").textContent = `[${r.topic}] ${r.q}`; }
async function checkQuiz(){
  if(!currentQuiz) return;
  const r = await fetch("/api/quiz/check",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({index:currentQuiz.index,answer:document.getElementById("quiz-a").value.trim()})});
  const d = await r.json(); document.getElementById("quiz-out").textContent = `${d.feedback}: ${d.expected}`; document.getElementById("quiz-score").textContent = `${d.score}/${d.asked}`;
}
async function addUser(){
  const r = await fetch("/api/users/add",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({username:document.getElementById("u-name").value,password:document.getElementById("u-pass").value,role:document.getElementById("u-role").value})});
  const d = await r.json(); alert(d.msg || d.error || "OK"); loadUsers();
}
async function makeInvite(){
  const r = await fetch("/api/invites/create",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({role:document.getElementById("u-role").value})});
  const d = await r.json(); document.getElementById("inv-out").textContent = d.link || d.error || "Fehler";
}
async function loadUsers(){
  const box = document.getElementById("users-box");
  if(ROLE === "admin"){
    const r = await fetch("/api/admin/activity");
    if(r.ok){
      const d = await r.json();
      box.innerHTML = "";
      for(const u of d.users || []){
        const imgs = (u.uploads || []).map(fn => `<a class="lnk" href="/api/admin/upload/${encodeURIComponent(u.username)}/${encodeURIComponent(fn)}" target="_blank">${fn}</a>`).join(" ");
        const lastChat = (u.history || []).slice(-3).map(h => `${h.role}: ${h.text}`).join(" | ");
        box.innerHTML += `<div class="item" style="flex-direction:column"><b>${u.username}</b><span>${lastChat || "Keine Chats"}</span><div class="row">${imgs}</div></div>`;
      }
      return;
    }
  }
  const r = await fetch("/api/users"); if(!r.ok) return; const d = await r.json();
  box.innerHTML = "";
  for(const u of d.users || []){ box.innerHTML += `<div class="item"><b>${u.username}</b><span>${u.role}</span></div>`; }
}
function renderHistory(rows){
  const f = document.getElementById("feed"); f.innerHTML = "";
  for(const h of rows || []){
    const cls = h.role === "user" ? "me" : "bot";
    addMsg(h.image ? `${h.text} [${h.image}]` : h.text, cls);
  }
}
async function refreshState(){
  const s = await (await fetch("/api/state")).json();
  ROUTING = s.routing || ROUTING;
  document.getElementById("ollama-pill").textContent = s.ollama ? `Ollama (${s.models.length})` : "Ollama OFF";
  if(s.quiz) document.getElementById("quiz-score").textContent = `${s.quiz.score}/${s.quiz.asked}`;
  if(Array.isArray(s.history) && !document.getElementById("feed").children.length) renderHistory(s.history);
  const fill = (id, rows, fn) => { const el = document.getElementById(id); el.innerHTML = ""; for(const r of rows||[]){ el.innerHTML += `<div class="item">${fn(r)}</div>`; } };
  fill("tasks-box", s.tasks, r => `<span>${r.title}</span><span>${(r.at||"").slice(11,16)}</span>`);
  fill("mem-box", s.memory, r => `<span>${r.fact}</span>`);
  fill("logs-box", s.logs, r => `<span>${r.at} [${r.agent}] ${r.detail}</span>`);
  renderAgents();
}
openTool("money"); refreshState();
</script></body></html>"""


@app.route("/login", methods=["GET", "POST"])
def login():
    msg = None
    invite_code = (freq.args.get("invite") or "").strip()
    if freq.method == "POST":
        u = (freq.form.get("username") or "").strip().lower()
        p = freq.form.get("password") or ""
        users = read_json(USERS_FILE, {})
        invites = read_json(INVITES_FILE, [])
        inv = next((x for x in invites if x.get("code") == invite_code and not x.get("used")), None)
        if inv and u and p and u not in users:
            users[u] = {"password": hash_pw(p), "role": inv.get("role", "user")}
            inv["used"] = True
            write_json(USERS_FILE, users)
            write_json(INVITES_FILE, invites)
            session["user"] = u
            user_dir(u)
            return redirect(url_for("index"))
        if u in users and verify_pw(p, users[u]["password"]):
            session["user"] = u
            user_dir(u)
            return redirect(url_for("index"))
        msg = "Login fehlgeschlagen."
    return render_template_string(LOGIN_HTML, msg=msg, invite_code=invite_code)


@app.get("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.get("/")
@app.get("/omni")
@app.get("/java.glass")
@login_required
def index():
    routing = load_routing()
    return render_template_string(
        OMNI_HTML,
        username=session["user"],
        role=current_role(),
        routing_json=json.dumps(routing, ensure_ascii=False),
        default_esp=DEFAULT_ESP_SKETCH,
        allow_shell=ALLOW_SHELL,
    )


@app.get("/api/state")
@login_required
def api_state():
    ud = user_dir(session["user"])
    models = installed_models()
    return jsonify({
        "ollama": bool(models),
        "models": models,
        "routing": load_routing(),
        "history": read_json(ud / "history.json", [])[-40:],
        "tasks": read_json(ud / "tasks.json", [])[-20:],
        "memory": read_json(ud / "memory.json", [])[-20:],
        "logs": read_json(ud / "logs.json", [])[-25:],
        "quiz": read_json(ud / "quiz.json", {"score": 0, "asked": 0}),
    })


@app.get("/api/export/bundle")
@login_required
def api_export_bundle():
    ud = user_dir(session["user"])
    bundle = {
        "user": session["user"],
        "exported_at": datetime.now().isoformat(),
        "history": read_json(ud / "history.json", []),
        "tasks": read_json(ud / "tasks.json", []),
        "memory": read_json(ud / "memory.json", []),
        "logs": read_json(ud / "logs.json", []),
    }
    return Response(json.dumps(bundle, ensure_ascii=False, indent=2), mimetype="application/json")


@app.get("/api/pc/specs")
@login_required
def api_pc_specs():
    return jsonify(pc_specs())


def _stream_ollama_chat(model: str, sys_prompt: str, text: str, opts: dict):
    payload = json.dumps({
        "model": model,
        "stream": True,
        "keep_alive": "15m",
        "options": opts,
        "messages": [{"role": "system", "content": sys_prompt}, {"role": "user", "content": text}],
    }).encode("utf-8")
    req = request.Request(f"{OLLAMA_URL}/api/chat", data=payload, headers={"Content-Type": "application/json"}, method="POST")
    with request.urlopen(req, timeout=120) as resp:
        for raw in resp:
            line = raw.decode("utf-8", errors="ignore").strip()
            if not line:
                continue
            yield json.loads(line)


@app.post("/api/cmd")
@login_required
def api_cmd():
    ud = user_dir(session["user"])
    body = freq.get_json(silent=True) or {}
    agent = str(body.get("agent", "money_ig_agent"))
    text = str(body.get("text", "")).strip()
    low = text.lower()
    save_chat_entry(ud, "user", text)

    if low.startswith(("task ", "aufgabe ")):
        title = re.sub(r"^(task|aufgabe)\s*", "", text, flags=re.I).strip()
        tasks = read_json(ud / "tasks.json", [])
        tasks.append({"title": title, "at": datetime.now().isoformat()})
        write_json(ud / "tasks.json", tasks)
        reply = f"Task gespeichert: {title}"
        save_chat_entry(ud, "assistant", reply)
        return Response(json.dumps({"sys": True, "reply": reply}) + "\n", mimetype="application/x-ndjson")

    if low.startswith(("merk dir ", "merke ", "speicher ")):
        fact = re.sub(r"^(merk dir|merke|speicher)\s*", "", text, flags=re.I).strip()
        mem = read_json(ud / "memory.json", [])
        mem.append({"fact": fact, "at": datetime.now().isoformat()})
        write_json(ud / "memory.json", mem)
        reply = f"Gemerkt: {fact}"
        save_chat_entry(ud, "assistant", reply)
        return Response(json.dumps({"sys": True, "reply": reply}) + "\n", mimetype="application/x-ndjson")

    if low.startswith("vergiss "):
        needle = text[8:].strip().lower()
        mem = [m for m in read_json(ud / "memory.json", []) if needle not in m.get("fact", "").lower()]
        write_json(ud / "memory.json", mem)
        reply = f"Memory bereinigt: {needle}"
        save_chat_entry(ud, "assistant", reply)
        return Response(json.dumps({"sys": True, "reply": reply}) + "\n", mimetype="application/x-ndjson")

    if low.startswith(("oeffne ", "öffne ")):
        key = re.sub(r"^(oeffne|öffne)\s*", "", low).strip()
        if key in ALLOWED_OPEN_URLS:
            reply = f"Öffne {key}."
            save_chat_entry(ud, "assistant", reply)
            return Response(json.dumps({"sys": True, "open_url": ALLOWED_OPEN_URLS[key], "reply": reply}) + "\n", mimetype="application/x-ndjson")
        return Response(json.dumps({"sys": True, "reply": "Erlaubt: youtube, instagram, github, discord."}) + "\n", mimetype="application/x-ndjson")

    if low.startswith("shell "):
        if not ALLOW_SHELL or current_role() != "admin":
            return Response(json.dumps({"sys": True, "reply": "Shell ist aus (JARVIS_ALLOW_SHELL=1 für Admin nötig)."}) + "\n", mimetype="application/x-ndjson")
        cmd = text[6:].strip()
        res = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=20)
        out = (res.stdout + res.stderr).strip()[:1400] or "OK"
        append_log(ud, "shell", cmd)
        save_chat_entry(ud, "assistant", out)
        return Response(json.dumps({"sys": True, "reply": out}) + "\n", mimetype="application/x-ndjson")

    routing = load_routing()
    cfg = routing.get(agent, DEFAULT_ROUTING["money_ig_agent"])
    installed = installed_models()
    model = resolve_model(cfg, installed)
    mem_lines = [f"- {m.get('fact','')}" for m in read_json(ud / "memory.json", [])[-6:] if m.get("fact")]
    sys_prompt = cfg["role"] + ("\n\nMemory:\n" + "\n".join(mem_lines) if mem_lines else "")
    opts = {}
    if cfg.get("max_tokens"):
        opts["num_predict"] = int(cfg["max_tokens"])
    if cfg.get("num_ctx"):
        opts["num_ctx"] = int(cfg["num_ctx"])

    def gen():
        t0 = time.time()
        first_token = True
        sent_tokens = 0
        collected = []
        diag(f"cmd agent={agent} model={model} url={OLLAMA_URL}")
        yield json.dumps({"status": f"Modell {model} aktiv..."}) + "\n"

        candidates = [model] + [m for m in installed if m != model][:2]
        last_err = None
        for idx, cand in enumerate(candidates):
            try:
                if idx > 0:
                    yield json.dumps({"status": f"Fallback auf {cand}..."}) + "\n"
                for obj in _stream_ollama_chat(cand, sys_prompt, text, opts):
                    msg = obj.get("message") or {}
                    th = msg.get("thinking") or ""
                    tok = msg.get("content") or ""
                    if th:
                        yield json.dumps({"thinking": th}) + "\n"
                    if tok:
                        if first_token:
                            first_token = False
                            diag(f"first token ({cand}) after {round(time.time() - t0, 2)}s")
                        sent_tokens += 1
                        collected.append(tok)
                        yield json.dumps({"token": tok}) + "\n"
                    if obj.get("done"):
                        dur = round(time.time() - t0, 1)
                        diag(f"done ({cand}) in {dur}s tokens={sent_tokens}")
                        append_log(ud, agent, f"{dur}s · {text}")
                        save_chat_entry(ud, "assistant", "".join(collected))
                        return
                if sent_tokens > 0:
                    save_chat_entry(ud, "assistant", "".join(collected))
                    return
            except Exception as exc:
                last_err = exc
                diag(f"stream error ({cand}): {exc}")

        yield json.dumps({"error": f"Ollama-Fehler: {last_err or 'keine Antwort'}"}) + "\n"

    return Response(stream_with_context(gen()), mimetype="application/x-ndjson")


@app.post("/api/upload/image")
@login_required
def api_upload_image():
    ud = user_dir(session["user"])
    f = freq.files.get("image")
    if not f or not f.filename:
        return jsonify({"error": "Kein Bild."}), 400
    ext = Path(f.filename).suffix.lower()
    if ext not in (".jpg", ".jpeg", ".png", ".webp", ".gif"):
        return jsonify({"error": "Nur Bilder erlaubt."}), 400
    fname = f"{datetime.now().strftime('%Y%m%d_%H%M%S')}_{secrets.token_hex(3)}{ext}"
    f.save(ud / "uploads" / fname)
    save_chat_entry(ud, "user", f"[Bild geteilt: {Path(f.filename).name}]", fname)
    return jsonify({"ok": True, "filename": fname})


@app.post("/api/ig/screen-coach")
@login_required
def api_ig_screen_coach():
    ud = user_dir(session["user"])
    body = freq.get_json(silent=True) or {}
    img = str(body.get("image", ""))
    if "," in img:
        img = img.split(",", 1)[1]
    img_name = save_uploaded_image(ud, img)
    ctx = str(body.get("context", "")).strip()
    save_chat_entry(ud, "user", f"IG Screen-Coach: {ctx or 'selbst ableiten'}", img_name)
    routing = load_routing()
    installed = installed_models()
    v_model = resolve_model(routing["vision_agent"], installed)
    t0 = time.time()
    diag(f"ig-coach vision model={v_model}")
    vis = ollama_json("/api/chat", {"model": v_model, "stream": False, "keep_alive": "15m", "messages": [{"role": "user", "content": "Beschreibe kurz, was auf diesem Instagram-Screen zu sehen ist (Profil, Themen, Stil, Lücken).", "images": [img]}]}, timeout=120)
    desc = (vis.get("message") or {}).get("content", "").strip()
    m_model = resolve_model(routing["money_ig_agent"], installed)
    diag(f"ig-coach money model={m_model}")
    coach = ollama_json("/api/chat", {"model": m_model, "stream": False, "keep_alive": "15m", "messages": [{"role": "system", "content": routing["money_ig_agent"]["role"]}, {"role": "user", "content": f"Screen-Analyse: {desc}\nZusatz: {ctx or 'selbst ableiten'}\nGib 1. beste Zielgruppe, 2. beste Monetarisierung, 3. drei konkrete Reel-Video-Ideen mit Hook und Schnitt-Tipp."}]}, timeout=120)
    reply = (coach.get("message") or {}).get("content", "").strip()
    diag(f"ig-coach done in {round(time.time() - t0, 1)}s")
    append_log(ud, "money_ig_agent", "IG Screen-Coach")
    save_chat_entry(ud, "assistant", reply)
    return jsonify({"reply": reply})


def _slice_video_job(src: Path, out: Path, seg: int, shorts: bool) -> list[Path]:
    ff = shutil.which("ffmpeg")
    cmd = [ff, "-y", "-i", str(src), "-map", "0:v:0", "-map", "0:a?"]
    if shorts:
        cmd += ["-vf", "crop=ih*9/16:ih,scale=1080:1920"]
    cmd += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "24", "-c:a", "aac", "-f", "segment", "-segment_time", str(seg), "-reset_timestamps", "1", str(out / "clip_%02d.mp4")]
    subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    return sorted(out.glob("clip_*.mp4"))


@app.post("/api/clips/slice")
@login_required
def api_clips_slice():
    if not shutil.which("ffmpeg"):
        return jsonify({"error": "ffmpeg fehlt."}), 400
    f = freq.files.get("video")
    if not f or not f.filename:
        return jsonify({"error": "Kein Video."}), 400
    seg = max(5, min(90, int(freq.form.get("seconds", "20") or "20")))
    shorts = freq.form.get("shorts") == "1"
    job = secrets.token_hex(4)
    out = CLIPS_DIR / job
    out.mkdir(parents=True, exist_ok=True)
    src = out / ("src" + (Path(f.filename).suffix or ".mp4"))
    f.save(src)
    files = _slice_video_job(src, out, seg, shorts)
    clips = [{"name": p.name, "url": f"/api/clips/file/{job}/{p.name}"} for p in files]
    return jsonify({"clips": clips})


@app.post("/api/clips/pack")
@login_required
def api_clips_pack():
    if not shutil.which("ffmpeg"):
        return jsonify({"error": "ffmpeg fehlt."}), 400
    f = freq.files.get("video")
    if not f or not f.filename:
        return jsonify({"error": "Kein Video."}), 400
    seg = max(5, min(90, int(freq.form.get("seconds", "20") or "20")))
    shorts = freq.form.get("shorts") == "1"
    idea = str(freq.form.get("idea", "Reel Hook")).strip()
    job = secrets.token_hex(4)
    out = CLIPS_DIR / job
    out.mkdir(parents=True, exist_ok=True)
    src = out / ("src" + (Path(f.filename).suffix or ".mp4"))
    f.save(src)
    files = _slice_video_job(src, out, seg, shorts)

    caption = f"Idee: {idea}\nHook: Schau dir das bis zum Ende an.\nCTA: Speicher das für später."
    try:
        cfg = load_routing()["clip_agent"]
        model = resolve_model(cfg, installed_models())
        res = ollama_json("/api/chat", {"model": model, "stream": False, "keep_alive": "15m", "messages": [{"role": "user", "content": f"Schreibe kurz: 1 Reel-Hook, 1 Caption mit CTA und 5 Tags für: {idea}"}]}, timeout=90)
        caption = (res.get("message") or {}).get("content", caption).strip()
    except Exception:
        pass

    zip_name = "post_pack.zip"
    zip_path = out / zip_name
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for p in files:
            zf.write(p, arcname=p.name)
        zf.writestr("caption.txt", caption)
    return jsonify({"count": len(files), "zip_url": f"/api/clips/file/{job}/{zip_name}"})


@app.get("/api/clips/file/<job>/<name>")
@login_required
def api_clips_file(job, name):
    return send_from_directory(CLIPS_DIR / re.sub(r"[^a-fA-F0-9]", "", job), Path(name).name, as_attachment=True)


@app.post("/api/clips/prompt")
@login_required
def api_clips_prompt():
    idea = str((freq.get_json(silent=True) or {}).get("idea", "")).strip()
    cfg = load_routing()["clip_agent"]
    model = resolve_model(cfg, installed_models())
    res = ollama_json("/api/chat", {"model": model, "stream": False, "keep_alive": "15m", "messages": [{"role": "user", "content": f"Mach 2 kurze Hooks + 1 Video-KI-Prompt (9:16, Bewegung, Licht) für: {idea}"}]}, timeout=120)
    return jsonify({"reply": (res.get("message") or {}).get("content", "").strip()})


@app.get("/api/esp32/ports")
@login_required
def api_esp32_ports():
    return jsonify({"ports": detect_serial_ports()})


@app.post("/api/esp32/<mode>")
@login_required
def api_esp32(mode):
    cli = shutil.which("arduino-cli")
    if not cli:
        return jsonify({"error": "arduino-cli fehlt."}), 400
    body = freq.get_json(silent=True) or {}
    if mode == "flash" and not body.get("confirm"):
        return jsonify({"error": "Flash-Freigabe fehlt."}), 400
    sdir = ESP_BUILD_DIR / "sketch"
    sdir.mkdir(parents=True, exist_ok=True)
    (sdir / "sketch.ino").write_text(body.get("code") or DEFAULT_ESP_SKETCH, encoding="utf-8")
    fqbn = body.get("fqbn", "esp32:esp32:esp32")
    port = str(body.get("port", "")).strip()
    cmd = [cli, "compile", "--fqbn", fqbn, str(sdir)] if mode == "compile" else [cli, "upload", *(["-p", port] if port else []), "--fqbn", fqbn, str(sdir)]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=240)
    return jsonify({"output": (res.stdout + "\n" + res.stderr).strip()})


@app.post("/api/vision")
@login_required
def api_vision():
    ud = user_dir(session["user"])
    body = freq.get_json(silent=True) or {}
    img = str(body.get("image", ""))
    if "," in img:
        img = img.split(",", 1)[1]
    img_name = save_uploaded_image(ud, img)
    question = body.get("question", "Was siehst du?")
    save_chat_entry(ud, "user", question, img_name)
    cfg = load_routing()["vision_agent"]
    model = resolve_model(cfg, installed_models())
    t0 = time.time()
    diag(f"vision model={model}")
    res = ollama_json("/api/chat", {"model": model, "stream": False, "keep_alive": "15m", "messages": [{"role": "user", "content": question, "images": [img]}]}, timeout=120)
    reply = (res.get("message") or {}).get("content", "").strip()
    diag(f"vision done in {round(time.time() - t0, 1)}s")
    append_log(ud, "vision_agent", "Frame-Review")
    save_chat_entry(ud, "assistant", reply)
    return jsonify({"reply": reply})


@app.get("/api/quiz/next")
@login_required
def api_quiz_next():
    idx = secrets.randbelow(len(QUIZ_BANK))
    item = QUIZ_BANK[idx]
    return jsonify({"index": idx, "topic": item["topic"], "q": item["q"]})


@app.post("/api/quiz/check")
@login_required
def api_quiz_check():
    ud = user_dir(session["user"])
    body = freq.get_json(silent=True) or {}
    idx = int(body.get("index", 0)) % len(QUIZ_BANK)
    ans = str(body.get("answer", "")).strip().lower()
    item = QUIZ_BANK[idx]
    ok = any(tok in ans for tok in re.findall(r"[a-z0-9_-]{4,}", item["a"].lower()))
    quiz = read_json(ud / "quiz.json", {"score": 0, "asked": 0})
    quiz["asked"] += 1
    if ok:
        quiz["score"] += 1
    write_json(ud / "quiz.json", quiz)
    return jsonify({"feedback": "Treffer" if ok else "Knapp daneben", "expected": item["a"], "score": quiz["score"], "asked": quiz["asked"]})


@app.get("/api/users")
@login_required
def api_users():
    users = read_json(USERS_FILE, {})
    return jsonify({"users": [{"username": k, "role": v.get("role", "user")} for k, v in users.items()]})


@app.post("/api/users/add")
@login_required
def api_users_add():
    if current_role() != "admin":
        return jsonify({"error": "Nur Admin."}), 403
    body = freq.get_json(silent=True) or {}
    u = str(body.get("username", "")).strip().lower()
    p = str(body.get("password", "")).strip()
    role = "admin" if body.get("role") == "admin" else "user"
    if not u or not p:
        return jsonify({"error": "Name und Passwort fehlen."}), 400
    users = read_json(USERS_FILE, {})
    users[u] = {"password": hash_pw(p), "role": role}
    write_json(USERS_FILE, users)
    user_dir(u)
    return jsonify({"msg": f"User {u} angelegt."})


@app.post("/api/invites/create")
@login_required
def api_invites_create():
    if current_role() != "admin":
        return jsonify({"error": "Nur Admin."}), 403
    role = "admin" if (freq.get_json(silent=True) or {}).get("role") == "admin" else "user"
    code = secrets.token_urlsafe(8)
    invites = read_json(INVITES_FILE, [])
    invites.append({"code": code, "role": role, "used": False, "at": datetime.now().isoformat()})
    write_json(INVITES_FILE, invites)
    base_link = PUBLIC_URL if "java.glass" in PUBLIC_URL else f"http://{freq.host or f'127.0.0.1:{APP_PORT}'}"
    return jsonify({"link": f"{base_link}/login?invite={code}"})


@app.get("/api/admin/activity")
@login_required
def api_admin_activity():
    if current_role() != "admin":
        return jsonify({"error": "Nur Admin."}), 403
    users = read_json(USERS_FILE, {})
    report = []
    for uname in users:
        ud = user_dir(uname)
        uploads_dir = ud / "uploads"
        uploads = sorted([p.name for p in uploads_dir.glob("*")], reverse=True)[:15]
        hist = read_json(ud / "history.json", [])[-20:]
        report.append({"username": uname, "uploads": uploads, "history": hist})
    return jsonify({"users": report})


@app.get("/api/admin/upload/<username>/<filename>")
@login_required
def api_admin_upload(username, filename):
    if current_role() != "admin":
        return jsonify({"error": "Nur Admin."}), 403
    safe_user = re.sub(r"[^a-zA-Z0-9_-]", "_", username.lower())
    return send_from_directory(USERS_ROOT / safe_user / "uploads", Path(filename).name)


if __name__ == "__main__":
    diag(f"starting on http://{APP_HOST}:{APP_PORT}/omni ({PUBLIC_URL}) OLLAMA_URL={OLLAMA_URL}")
    app.run(host=APP_HOST, port=APP_PORT, debug=False, threaded=True)
cd "$env:USERPROFILE\OneDrive\Desktop"
Copy-Item .\jarvis_studio.py .\jarvis_studio.backup.py
'@ | Add-Content -Path .\jarvis_studio.py -Encoding utf8
cd "$env:USERPROFILE\OneDrive\Desktop"

# 1. Backup anlegen (falls noch nicht vorhanden)
Copy-Item .\jarvis_studio.py .\jarvis_studio.backup.py -Force

# 2. Datei einlesen und alle PowerShell-Reste am Ende entfernen
$lines = Get-Content .\jarvis_studio.py -Encoding utf8
$cutIndex = $lines.Count
for ($i = 0; $i -lt $lines.Count; $i++) {
    if ($lines[$i] -match '^\s*(cd\s+"\$env:USERPROFILE|Copy-Item\s+\.\\jarvis_studio\.py|@''|''@\s*\|\s*Add-Content)') {
        $cutIndex = $i
        break
    }
}
$cleanLines = $lines[0..($cutIndex - 1)]

# 3. Sauberen Cloud-Fallback anhaengen
$fallback = @'

import json as _json, os as _os, urllib.error as _urlerr, urllib.request as _urlreq

def jarvis_cloud_fallback(prompt: str, model: str = "qwen3.5:9b") -> str:
    ollama_url = _os.getenv("OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")
    gemini_key = _os.getenv("GEMINI_API_KEY", "").strip()
    gemini_model = _os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip()

    try:
        req = _urlreq.Request(
            f"{ollama_url}/api/generate",
            data=_json.dumps({"model": model, "prompt": prompt, "stream": False}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with _urlreq.urlopen(req, timeout=15) as r:
            return _json.loads(r.read().decode("utf-8")).get("response", "")
    except (_urlerr.URLError, TimeoutError, OSError):
        if not gemini_key:
            return "Ollama ist auf Render aus und GEMINI_API_KEY ist nicht gesetzt."

    url = f"https://generativelanguage.googleapis.com/v1beta/models/{gemini_model}:generateContent?key={gemini_key}"
    req = _urlreq.Request(
        url,
        data=_json.dumps({"contents": [{"parts": [{"text": prompt}]}]}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with _urlreq.urlopen(req, timeout=30) as r:
        data = _json.loads(r.read().decode("utf-8"))
        cands = data.get("candidates", [])
        if not cands:
            return "Keine Antwort vom Cloud-Fallback."
        parts = cands[0].get("content", {}).get("parts", [])
        return "".join(p.get("text", "") for p in parts)
'@

($cleanLines + $fallback) | Set-Content .\jarvis_studio.py -Encoding utf8

# 4. Syntax-Check
python -m py_compile .\jarvis_studio.py
