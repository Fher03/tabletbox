#!/usr/bin/python3
"""Instala las páginas propias: copia el puente y la extensión, y guarda páginas y atajos en los ajustes de PhoneBox.

Se puede repetir: conserva los demás atajos, páginas y ajustes, y deja una copia de la configuración."""
import json, os, shutil, subprocess, sys, time, urllib.request
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from construir import build
here, home = Path(__file__).resolve().parent, Path.home()
API = "http://127.0.0.1:8765/api/settings"
dest = home / ".local/opt/phonebox-inicio"; dest.mkdir(parents=True, exist_ok=True)
shutil.copy2(here / "puente.py", dest / "puente.py"); os.chmod(dest / "puente.py", 0o755)
own_themes = json.loads((here / "temas.json").read_text())  # se actualizan los de aquí y se conservan los que solo existan allá
if (dest / "temas.json").exists():
    ids = {t["id"] for t in own_themes["temas"]}
    own_themes["temas"] += [t for t in json.loads((dest / "temas.json").read_text())["temas"] if t.get("id") not in ids]
(dest / "temas.json").write_text(json.dumps(own_themes, ensure_ascii=False, indent=2))
shutil.copy2(here / "phonebox-cola.js", home / ".config/spicetify/Extensions/phonebox-cola.js")
unit = home / ".config/systemd/user/phonebox-puente.service"
unit.write_text("[Unit]\nDescription=Puente entre Spotify y PhoneBox\nAfter=phonebox.service graphical-session.target\n\n[Service]\n"
                "ExecStart=%h/.local/opt/phonebox-inicio/puente.py\nRestart=on-failure\nRestartSec=3\n\n[Install]\nWantedBy=default.target\n")
subprocess.run(["systemctl", "--user", "daemon-reload"], check=True)
subprocess.run(["systemctl", "--user", "enable", "phonebox-puente"], check=True)
subprocess.run(["systemctl", "--user", "restart", "phonebox-puente"], check=True)

with urllib.request.urlopen(API) as r:
    version, cfg = r.headers["X-Config-Version"], json.load(r)
backup = home / f".config/PhoneBox/config.json.antes-inicio-{time.strftime('%Y%m%d-%H%M%S')}"
shutil.copy2(home / ".config/PhoneBox/config.json", backup); os.chmod(backup, 0o600)
cmd = str(dest / "puente.py")
own = [("abrir", "Spotify: abrir o seguir", None), ("play", "Spotify: reproducir o pausar", None), ("next", "Spotify: siguiente", None), ("prev", "Spotify: anterior", None),
       ("shuffle", "Spotify: aleatorio", None), ("repeat", "Spotify: repetir", None), ("like", "Spotify: me gusta", None),
       ("seek", "Spotify: posición", 86400), ("volume", "Spotify: volumen", 100), ("queue", "Spotify: tocar de la cola", 29)]
desk = [("win-ventana", "Ventanas: ir a una", 999), ("win-mover", "Ventanas: mover", 999999), ("win-cambiar", "Ventanas: intercambiar dos", 999999),
        ("win-nuevo", "Ventanas: llevar a un escritorio nuevo", 999001), ("win-izquierda", "Ventanas: dejar a la izquierda de otra", 999999), ("win-derecha", "Ventanas: dejar a la derecha de otra", 999999),
        ("win-pantallas", "Ventanas: intercambiar pantallas", None), ("win-cerrar", "Ventanas: cerrar una", 999), ("at-vpn", "VPN NeuroRunner", None),
        ("at-cola", "Cola de agentes", None), ("at-grabar", "Grabar pantalla", None), ("at-filtro", "Filtro de privacidad", None),
        ("at-junta", "Modo junta", None), ("at-mic", "Silenciar micrófono", None), ("at-captura", "Captura al portapapeles", None),
        ("at-claude", "Claude te espera", 999), ("at-procesos", "Medir la memoria", None), ("aj-tema", "Cambiar tema", 99), ("aj-calma", "Animaciones", None)]
every = [("sp-" + c, l, top) for c, l, top in own] + desk
mine = {i for i, _, _ in every}
others = [s for s in cfg["shortcuts"] if s["id"] not in mine]
for p in cfg["pages"]:  # la cuadrícula de atajos sigue mostrando solo los de antes
    for w in p["widgets"]:
        if w["type"] == "shortcuts" and not (w.get("options") or {}).get("ids"):
            w["options"] = {**(w.get("options") or {}), "ids": [s["id"] for s in others]}
cfg["shortcuts"] = others + [{"id": i, "label": l, "icon": "🎵" if i[:2] == "sp" else "🎛️", "color": "#64748b", "cmd": cmd,
    "args": i.split("-", 1)[1] + (" {value}" if top else ""), **({"value": {"min": 0, "max": top, "step": 1}} if top else {})} for i, l, top in every]
new = [("home", "Inicio", "🏠", "inicio"), ("ventanas", "Ventanas", "🪟", "ventanas"), ("atajos", "Atajos", "🎛️", "atajos"),
       ("procesos", "Procesos", "📊", "procesos"), ("claude", "Claude", "✳️", "claude"), ("ajustes", "Ajustes", "⚙️", "ajustes")]
first = "ventanas" not in [p["id"] for p in cfg["pages"]]
old = {p["id"]: p for p in cfg["pages"]}
pages = []
for i, title, icon, name in new:
    options = {"html": build(name), "transparent": True, "swipe": True, **({"spectrum": True} if name == "inicio" else {})}
    pages.append({**old.get(i, {"enabled": True}), "id": i, "title": title, "icon": icon,
                  "widgets": [{"id": name, "type": "html", "x": 0, "y": 0, "w": 12, "h": 6, "options": options}]})
for i, p in old.items():
    if i not in [n[0] for n in new]:
        if first and i in ("ai", "procs", "deck", "music", "work", "system"):  # ya las cubren las páginas nuevas; se reactivan en Ajustes de PhoneBox
            p["enabled"] = False
        pages.append(p)
cfg["pages"] = pages
cfg["display"]["pageBar"] = "hidden"  # cada página trae su propia barra con el nombre
if cfg["weather"]["city"] == "Tallinn":  # el valor de fábrica
    cfg["weather"].update(city="Monterrey", lat=25.6866, lon=-100.3161)
from importlib.util import module_from_spec, spec_from_file_location
spec = spec_from_file_location("puente", here / "puente.py"); puente = module_from_spec(spec); spec.loader.exec_module(puente)
for s in cfg["shortcuts"]:  # el puente ignora lo que no conoce: mejor fallar aquí que en la tablet
    if s["id"] in mine and not puente.parse(s["args"].replace("{value}", "1").split()):
        sys.exit(f"atajo mal escrito: {s['id']} -> {s['args']}")
req = urllib.request.Request(API, json.dumps(cfg).encode(), {"Content-Type": "application/json", "X-Config-Version": version}, method="PUT")
with urllib.request.urlopen(req) as r:
    print("ajustes guardados:", r.status, "· copia:", backup)
