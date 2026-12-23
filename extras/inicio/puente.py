#!/usr/bin/python3 -I
"""Puente entre la computadora y PhoneBox: Spotify (extensión de Spicetify), ventanas de Hyprland y atajos.

  puente.py            servicio: recibe el estado por WebSocket y lo publica en PhoneBox (/api/push/…)
  puente.py seek 42    orden: la usan los atajos de PhoneBox; viaja por un socket privado del usuario

Sin la extensión conectada, usa playerctl: hay canción y controles, pero no cola.
"""
import asyncio, base64, hashlib, json, os, socket, struct, subprocess, sys, time, urllib.request

PORT = 8799
ORIGIN = "https://xpui.app.spotify.com"  # ninguna otra página web puede conectarse
SOCK = os.path.join(os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}"), "phonebox-puente.sock")
PUSH = "http://127.0.0.1:8765/api/push/%s?ttl=90"
LAUNCH = os.path.expanduser("~/.local/bin/spicetify-launch")
SPOTIFY_APPS = os.path.expanduser("~/.local/share/flatpak/app/com.spotify.Client/current/active/files/extra/share/spotify/Apps")
SPOTIFY = {"play", "next", "prev", "shuffle", "repeat", "like", "seek", "volume", "queue"}
SIMPLE = {"abrir", "play", "next", "prev", "shuffle", "repeat", "like",
          "pantallas", "vpn", "cola", "grabar", "filtro", "junta", "mic", "captura", "procesos", "calma"}
# ventana: id · nuevo: id*1000 + pantalla · mover: id*1000 + escritorio · cambiar, izquierda, derecha: id*1000 + id · claude: id de la sesión
VALUED = {"seek": 86400, "volume": 100, "queue": 29, "ventana": 999, "mover": 999999, "cambiar": 999999, "izquierda": 999999, "derecha": 999999, "claude": 999, "nuevo": 999001, "cerrar": 999, "tema": 99}
MAX_FRAME = 512 * 1024
RENEW = 40  # segundos; menos de la mitad del ttl de PUSH


def parse(words):
    """Orden válida -> (cmd, valor); cualquier otra cosa -> None."""
    if len(words) == 1 and words[0] in SIMPLE:
        return words[0], 0
    if len(words) == 2 and words[0] in VALUED and words[1].isdigit() and int(words[1]) <= VALUED[words[0]]:
        return words[0], int(words[1])
    return None


async def run(*args, wait=20):
    """Ejecuta un programa sin shell; devuelve su salida, o None si falla o tarda demasiado."""
    try:
        p = await asyncio.create_subprocess_exec(*args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    except OSError:
        return None
    try:
        out, _ = await asyncio.wait_for(p.communicate(), wait)
    except asyncio.TimeoutError:
        p.kill()
        await p.wait()
        return None
    return out.decode("utf-8", "replace") if p.returncode == 0 else None


class Bridge:
    def __init__(self):
        self.client, self.state, self.data, self.dirty = None, None, {}, set()
        self.wake = asyncio.Event()
        self.opening = 0  # hasta cuándo se espera a que Spotify termine de abrir

    def publish(self, state):
        self.state = state
        self.put("spotify", state)

    def put(self, key, value):
        if self.data.get(key) != value:
            self.data[key] = value
            self.dirty.add(key)
            self.wake.set()

    async def pusher(self):
        sent = {}  # cuándo se publicó cada dato
        while True:
            try:
                await asyncio.wait_for(self.wake.wait(), RENEW / 4)
            except asyncio.TimeoutError:
                pass
            self.wake.clear()
            # cada dato se renueva por su propia edad: aunque otros cambien sin parar, ninguno caduca
            now = time.monotonic()
            for key in self.dirty | {k for k in self.data if now - sent.get(k, -RENEW) >= RENEW}:
                self.dirty.discard(key)
                try:
                    await asyncio.to_thread(self.post, key, json.dumps(self.data[key], ensure_ascii=False).encode())
                    sent[key] = time.monotonic()
                except OSError as e:
                    print("PhoneBox no responde:", e, flush=True)
                    self.dirty.add(key)
                    self.wake.set()
                    await asyncio.sleep(3)
                    break

    @staticmethod
    def post(key, body):
        req = urllib.request.Request(PUSH % key, body, {"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=4) as r:
            r.read()

    # ---- extensión de Spicetify
    async def websocket(self, reader, writer):
        try:
            head = (await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 5)).decode("latin-1")
            h = {k.strip().lower(): v.strip() for k, _, v in (l.partition(":") for l in head.split("\r\n")[1:])}
            if h.get("origin") != ORIGIN or "sec-websocket-key" not in h:
                writer.write(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
                await writer.drain()
                return
            accept = base64.b64encode(hashlib.sha1((h["sec-websocket-key"] + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()).decode()
            writer.write(f"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: {accept}\r\n\r\n".encode())
            await writer.drain()
            self.client, self.opening = writer, 0
            print("Spotify conectado", flush=True)
            text = b""
            while True:
                b0, b1 = await reader.readexactly(2)
                size = b1 & 127
                if size == 126:
                    size, = struct.unpack(">H", await reader.readexactly(2))
                elif size == 127:
                    size, = struct.unpack(">Q", await reader.readexactly(8))
                if size + len(text) > MAX_FRAME or not b1 & 128:
                    return
                mask = await reader.readexactly(4)
                data = bytes(c ^ mask[i & 3] for i, c in enumerate(await reader.readexactly(size)))
                op = b0 & 15
                if op == 8:
                    return
                if op == 9:
                    self.frame(writer, data, 10)
                if op in (0, 1):
                    text += data
                    if b0 & 128:
                        try:
                            msg = json.loads(text)
                            if isinstance(msg, dict):
                                self.publish(msg)
                        except ValueError:
                            pass
                        text = b""
        except (asyncio.IncompleteReadError, asyncio.LimitOverrunError, asyncio.TimeoutError, ConnectionError):
            pass
        finally:
            if self.client is writer:
                self.client = None
                print("Spotify desconectado", flush=True)
            writer.close()

    @staticmethod
    def frame(writer, data, op=1):
        n = len(data)
        writer.write(bytes([128 | op]) + (bytes([n]) if n < 126 else b"\x7e" + struct.pack(">H", n)) + data)

    # ---- órdenes de la tablet
    async def command(self, reader, writer):
        try:
            order = parse((await asyncio.wait_for(reader.readline(), 2)).decode("ascii", "replace").split())
            if order and order[0] == "abrir":  # nunca pausa: si ya está abierto, solo vuelve a mostrarlo o sigue la música
                state = self.state or {}
                if state.get("open"):
                    self.dirty.add("spotify")
                    self.wake.set()
                if state.get("playing"):
                    return
                order = "play", 0
            if order and order[0] not in SPOTIFY:
                writer.close()
                await self.desk.do(*order)
            elif order and self.client:
                self.frame(self.client, json.dumps({"cmd": order[0], "value": order[1]}).encode())
                await self.client.drain()
            elif order:
                await self.without_extension(*order)
        except (asyncio.TimeoutError, ConnectionError):
            pass
        finally:
            writer.close()

    async def without_extension(self, cmd, value):
        if not (self.state or {}).get("open"):
            if cmd == "play" and time.monotonic() > self.opening:  # un segundo toque no lo abre dos veces
                await self.open_spotify()
            return
        args = {"play": ["play-pause"], "next": ["next"], "prev": ["previous"], "seek": ["position", str(value)],
                "volume": ["volume", str(value / 100)], "shuffle": ["shuffle", "Toggle"]}.get(cmd)
        if args:
            await run("playerctl", "-p", "spotify", *args)
            await asyncio.sleep(.3)
            await self.mpris()

    async def open_spotify(self):
        """Lo abre Hyprland, como desde el menú de apps. Con systemd-run no sirve: Flatpak cambia de grupo de procesos,
        el servicio queda vacío y systemd cierra Spotify al instante."""
        # reaplicar Spicetify tarda 15 s; solo hace falta cuando una actualización de Spotify lo quitó
        ready = os.path.exists(SPOTIFY_APPS + "/xpui/extensions/phonebox-cola.js") and not os.path.exists(SPOTIFY_APPS + "/xpui.spa")
        self.opening = time.monotonic() + (25 if ready else 60)
        self.publish({"open": False, "opening": True})
        out = await run("hyprctl", "dispatch", "exec", "flatpak run com.spotify.Client" if ready else LAUNCH, wait=4)
        if (out or "").strip() != "ok":
            print("No se pudo abrir Spotify:", (out or "sin respuesta").strip()[:120], flush=True)
            self.opening = 0

    async def mpris(self):
        sep = "\x1f"
        fields = ["status", "title", "artist", "album", "mpris:artUrl", "mpris:length", "position", "volume", "shuffle"]
        out = await run("playerctl", "-p", "spotify", "metadata", "--format", sep.join("{{%s}}" % f for f in fields))
        if self.client:
            return
        v = (out or "").rstrip("\n").split(sep)
        if len(v) != len(fields):
            new = {"open": False, **({"opening": True} if time.monotonic() < self.opening else {})}
        else:
            num = lambda s: float(s) if s.replace(".", "", 1).isdigit() else 0
            self.opening = 0
            new = {"open": True, "live": False, "playing": v[0] == "Playing", "title": v[1], "artist": v[2], "album": v[3],
                   "cover": v[4], "durMs": int(num(v[5]) / 1000), "posMs": int(num(v[6]) / 1000), "at": int(time.time() * 1000),
                   "volume": round(num(v[7]) * 100), "shuffle": v[8] == "true", "repeat": 0, "liked": False, "queue": []}
        if new != self.state:
            self.publish(new)

    async def fallback(self):
        while True:
            if not self.client:
                await self.mpris()
            await asyncio.sleep(3)


class Desk:
    """Ventanas de Hyprland y estado de los atajos."""
    APPS = {"google-chrome": "Chrome", "orca-ide": "Orca", "spotify": "Spotify", "beepertexts": "Beeper", "kitty": "Terminal",
            "code": "Code", "obsidian": "Obsidian", "com.system76.cosmicfiles": "Archivos", "firefox": "Firefox"}
    ORCA = os.path.expanduser("~/.config/orca/linux-orca-cli-shim/orca")
    ISLAND = os.path.expanduser("~/.config/hypr/quickshell")
    ISLAND_CFG = os.path.expanduser("~/.config/island-shell/settings.json")
    VEIL_OFF = os.path.expanduser("~/.veil/openrouter/DESACTIVADO")
    RUN = os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
    MEETING = os.path.join(RUN, "phonebox-junta.json")
    VPN = "neurorunner"
    HERE = os.path.dirname(os.path.abspath(__file__))
    PREFS = os.path.join(HERE, "ajustes.json")
    PROGRAMS = {"chrome": "Chrome", "orca-ide": "Orca", "orca.AppImage": "Orca", "spotify": "Spotify", "beepertexts": "Beeper", "kitty": "Terminal",
                "quickshell": "Barra Island", "PhoneBoxAgent": "PhoneBox",
                "handy": "Handy", "Hyprland": "Hyprland", "syncthing": "Syncthing", "code": "Code", "node": "Node", "java": "Java"}

    def __init__(self, bridge):
        self.b, self.ids, self.last_id, self.wins, self.mons = bridge, {}, 0, {}, []
        self.sessions, self.session_ids, self.busy, self.msg, self.veil_ok = {}, {}, set(), None, True
        self.st, self.check = {}, asyncio.Event()
        self.lock, self.was_full, self.homes = asyncio.Lock(), {}, {}
        self.mem_until, self.mem_wake, self.themes, self.prefs = 0, asyncio.Event(), [], {}
        try:
            with open(self.PREFS) as f:
                self.prefs = json.load(f)
        except (OSError, ValueError):
            pass

    # ---- ventanas
    async def hypr(self, *args):
        return await run("hyprctl", *args, wait=4)

    async def dispatch(self, *args):
        out = await self.hypr("dispatch", *args)
        if (out or "").strip() != "ok":
            print("Hyprland rechazó", args[0], (out or "").strip()[:120], flush=True)

    async def read_windows(self):
        try:
            clients = json.loads(await self.hypr("-j", "clients") or "null")
            mons = json.loads(await self.hypr("-j", "monitors") or "null")
        except ValueError:
            return
        if clients is None or not mons:
            return
        # el monitor más ancho va primero; la laptop, después
        mons.sort(key=lambda m: (m["name"].startswith("eDP"), -m["width"]))
        self.mons, order = mons, {m["id"]: i for i, m in enumerate(mons)}
        shown, wins = [], {}
        first = min((c["focusHistoryID"] for c in clients if c["workspace"]["id"] > 0), default=0)
        for c in clients:
            if not c["mapped"] or c["workspace"]["id"] < 1 or c["monitor"] not in order:
                continue
            i = self.ids.get(c["address"])
            if not i:
                self.last_id = self.last_id % 999 + 1
                i = self.ids[c["address"]] = self.last_id
            app = self.APPS.get(c["class"].lower()) or (c["class"].rsplit(".", 1)[-1] or "Ventana").replace("-", " ").capitalize()
            wins[i] = {"addr": c["address"], "ws": c["workspace"]["id"]}
            title = c["title"]
            for tail in (" - Google Chrome", " - Visual Studio Code"):
                title = title.removesuffix(tail)
            shown.append({"id": i, "a": app, "t": "" if title.lower() == app.lower() else title[:80], "ws": c["workspace"]["id"],
                          "m": order[c["monitor"]], "x": c["at"][0] * 10000 + c["at"][1], "foc": c["focusHistoryID"] == first})
        self.ids = {a: i for a, i in self.ids.items() if i in wins}
        self.wins = wins
        self.homes.update({w["ws"]: mons[w["m"]]["name"] for w in shown})
        shown.sort(key=lambda w: (w["ws"], w.pop("x")))
        names = ["Laptop" if m["name"].startswith("eDP") else "Monitor" for m in mons]
        self.b.put("ventanas", {"mon": [{"n": n, "ws": m["activeWorkspace"]["id"]} for n, m in zip(names, mons)], "w": shown})

    async def session_env(self):
        """El servicio arranca antes que Hyprland: toma el entorno de la sesión cuando ya existe, y otra vez si se reinicia."""
        for line in (await run("systemctl", "--user", "show-environment", wait=4) or "").splitlines():
            key, _, value = line.partition("=")
            if key in ("HYPRLAND_INSTANCE_SIGNATURE", "WAYLAND_DISPLAY", "DISPLAY", "XDG_CURRENT_DESKTOP"):
                os.environ[key] = value

    async def windows(self):
        """Escucha los eventos de Hyprland: la vista cambia en cuanto cambia el escritorio."""
        wanted = ("openwindow", "closewindow", "movewindow", "activewindow", "windowtitle", "workspace", "focusedmon", "moveworkspace", "monitor", "fullscreen")
        while True:
            await self.session_env()
            path = os.path.join(self.RUN, "hypr", os.environ.get("HYPRLAND_INSTANCE_SIGNATURE", ""), ".socket2.sock")
            try:
                reader, writer = await asyncio.open_unix_connection(path)
                await self.read_windows()
                while line := await reader.readline():
                    if not line.startswith(tuple(w.encode() for w in wanted)):
                        continue
                    try:  # una ráfaga de eventos cuenta como uno
                        until = time.monotonic() + .07
                        while (left := until - time.monotonic()) > 0:
                            await asyncio.wait_for(reader.readline(), left)
                    except asyncio.TimeoutError:
                        pass
                    await self.read_windows()
                writer.close()
            except (OSError, ValueError):
                pass
            await asyncio.sleep(3)

    async def batch(self, *cmds):
        """Varias órdenes de una vez, sin estados a medias en pantalla."""
        out = await self.hypr("--batch", " ; ".join("dispatch " + c for c in cmds)) if cmds else "ok"
        bad = [l for l in (out or "sin respuesta").split("\n") if l.strip() not in ("", "ok")]
        if bad:
            print("Hyprland rechazó:", " | ".join(bad)[:200], flush=True)

    async def clients(self):
        return {c["address"]: c for c in json.loads(await self.hypr("-j", "clients") or "[]") if c["mapped"]}

    async def go(self, addr):
        """Enfoca la ventana y lleva el cursor a ella; si no, el siguiente movimiento del mouse devuelve el foco."""
        await self.batch("focuswindow address:" + addr)
        c = (await self.clients()).get(addr)
        if c:
            await self.batch(f"movecursor {c['at'][0] + c['size'][0] // 2} {c['at'][1] + c['size'][1] // 2}")

    async def place(self, moves):
        """Mueve ventanas ({dirección: escritorio}) y las deja a la vista.

        Una ventana a pantalla completa taparía a la que llega: si van a convivir, sale de ese modo, y lo recupera
        cuando vuelve a quedarse sola."""
        cl = await self.clients()
        moves = {a: ws for a, ws in moves.items() if a in cl}
        if not moves:
            return
        at = {a: moves.get(a, c["workspace"]["id"]) for a, c in cl.items() if not c["floating"]}
        alone = lambda a: sum(ws == at[a] for ws in at.values()) == 1
        touched = set(moves.values()) | {cl[a]["workspace"]["id"] for a in moves}
        shrink = [a for a in at if at[a] in touched and cl[a]["fullscreen"] and not alone(a)]
        self.was_full = {a: v for a, v in self.was_full.items() if a in cl}
        for a in shrink:
            self.was_full[a] = (cl[a]["fullscreen"], cl[a]["fullscreenClient"])
        # fullscreenstate actúa sobre la ventana enfocada y repetirlo lo invierte: solo se usa cuando cambia algo
        cmds = [c for a in shrink for c in ("focuswindow address:" + a, "fullscreenstate 0 0")]
        cmds += [f"movetoworkspacesilent {ws},address:{a}" for a, ws in moves.items()]
        for a in [a for a in self.was_full if a in at and at[a] in touched and alone(a)]:
            full = self.was_full.pop(a)
            if not cl[a]["fullscreen"]:
                cmds += ["focuswindow address:" + a, f"fullscreenstate {full[0]} {full[1]}"]
        # enfocar cambia el escritorio visible de cada pantalla: se devuelve el que había
        # (solo en las que cambiaron: pedir el escritorio que ya está a la vista salta al anterior)
        visible = {m["activeWorkspace"]["id"]: m for m in self.mons}
        homes = dict(self.homes)
        # al enfocar una ventana antes de moverla se muestra el escritorio donde está; después, aquel al que llegó
        shown = {cl[c.split(":")[1]]["workspace"]["id"] if c.startswith("focuswindow") and "fullscreenstate 0 0" in cmds[i + 1:i + 2]
                 else at[c.split(":")[1]] for i, c in enumerate(cmds) if c.startswith("focuswindow")}
        for m in self.mons:
            if any(ws not in visible and homes.get(ws) == m["name"] for ws in shown):
                cmds += [f"focusmonitor {m['name']}", f"workspace {m['activeWorkspace']['id']}"]
        # un escritorio que se vacía desaparece y renace en la pantalla activa: se regresa a la suya
        names = [m["name"] for m in self.mons]
        cmds += [f"moveworkspacetomonitor {ws} {homes[ws]}" for ws in set(moves.values()) if ws not in visible and homes.get(ws) in names]
        await self.batch(*cmds)
        # el foco va a la que quedó a la vista
        seen = [a for a, ws in moves.items() if ws in visible]
        if seen:
            await self.go(seen[0])

    # ---- atajos
    def say(self, text, bad=False):
        self.msg = {"t": text, "bad": bad, "at": int(time.time() * 1000)}
        self.show()

    def show(self, **new):
        self.st.update(new)
        self.b.put("atajos", {**self.st, "busy": sorted(self.busy), "msg": self.msg})

    @staticmethod
    async def active(unit):
        return await run("systemctl", "--user", "is-active", "--quiet", unit, wait=4) is not None

    async def status(self):
        n = 0
        while True:
            try:
                await self.read_status(n)
            except Exception as e:  # un dato raro de otra app no debe parar la vista
                print("estado:", type(e).__name__, e, flush=True)
            n += 1
            self.check.clear()
            try:
                await asyncio.wait_for(self.check.wait(), 4)
            except asyncio.TimeoutError:
                pass

    async def read_status(self, n=0):
        if n % 5 == 0:
            self.veil_ok = '"ner": true' in (await run("curl", "-s", "-m", "4", "--noproxy", "*", "http://127.0.0.1:8787/veil/health") or "")
        mic, rec, meeting = await asyncio.gather(
            run("wpctl", "get-volume", "@DEFAULT_AUDIO_SOURCE@", wait=4),
            self.active("phonebox-grabacion"), self.active("phonebox-junta"))
        since = 0
        if rec:
            out = await run("systemctl", "--user", "show", "phonebox-grabacion", "-p", "ActiveEnterTimestamp", "--value", "--timestamp=unix", wait=4)
            since = int((out or "").strip().lstrip("@") or 0) * 1000
        self.show(vpn=os.path.exists("/sys/class/net/" + self.VPN), mic="MUTED" in (mic or ""), grabar=since, junta=meeting,
                  filtro="off" if os.path.exists(self.VEIL_OFF) else "on" if self.veil_ok else "error", claude=await self.read_sessions() if n % 2 == 0 else self.st.get("claude"))

    async def read_sessions(self):
        try:
            trees = json.loads(await run(self.ORCA, "worktree", "ps", "--json", wait=8) or "{}")["result"]["worktrees"]
        except (ValueError, KeyError):
            return None
        out, live = [], {}
        for w in trees:
            states = [a.get("state") for a in w.get("agents") or []]
            state = ("espera" if any(s in ("waiting", "blocked") for s in states) else "trabaja" if "working" in states
                     else "termino" if w.get("unread") and "done" in states else None)
            if not state:
                continue
            key = (w.get("identity") or {}).get("key")
            if key not in self.session_ids:
                self.session_ids[key] = len(self.session_ids) % 999 + 1
            i = self.session_ids[key]
            live[i] = key
            out.append({"id": i, "n": str(w.get("displayName") or "")[:40], "r": str(w.get("repo") or "")[:40], "s": state})
        self.sessions = live
        return sorted(out, key=lambda s: (["espera", "termino", "trabaja"].index(s["s"]), s["n"]))

    async def read_queue(self):
        out = await run(os.path.expanduser("~/.local/bin/pi-task"), "--estado", wait=25)
        if out is None:
            return self.show(cola=None)
        q, sec = {"EN-CURSO": 0, "ESPERANDO": 0, "PENDIENTES": 0, "FALLIDAS": 0, "items": []}, ""
        for line in out.splitlines():
            head = line.split(" (")[0]
            if line[:1].strip():
                sec = head
                if head in q and head != "items":
                    q[head] = int("".join(c for c in line.partition("(")[2].partition(")")[0] if c.isdigit()) or 0)
            elif sec in ("EN-CURSO", "ESPERANDO", "PENDIENTES", "HECHAS", "FALLIDAS") and line.strip() and len(q["items"]) < 12:
                w = line.split()
                q["items"].append({"n": w[0][:48], "r": w[1][:32] if len(w) > 1 else "", "s": sec,
                                   "ci": "verde" if "CI verde" in line else "rojo" if "CI rojo" in line else ""})
        self.show(cola={"curso": q["EN-CURSO"], "espera": q["ESPERANDO"], "pend": q["PENDIENTES"], "fallo": q["FALLIDAS"], "items": q["items"]})

    async def queue_loop(self):
        while True:
            await self.read_queue()
            await asyncio.sleep(180)

    # ---- memoria: solo se mide mientras alguien mira la página
    def read_memory(self):
        info = {}
        with open("/proc/meminfo") as f:
            for line in f:
                k, v = line.split(":")
                info[k] = int(v.split()[0]) // 1024
        apps = {}
        for pid in filter(str.isdigit, os.listdir("/proc")):
            try:
                exe = os.readlink(f"/proc/{pid}/exe").removesuffix(" (deleted)")
                with open(f"/proc/{pid}/smaps_rollup") as f:
                    mb = next(int(l.split()[1]) for l in f if l.startswith("Pss:")) / 1024
            except (OSError, StopIteration):
                continue  # procesos de otros usuarios: van en «Sistema y otros»
            base = os.path.basename(exe)
            name = "Claude Code" if "/claude/" in exe else "Python" if base.startswith("python") else self.PROGRAMS.get(base)
            if base.startswith("WebKit"):  # el motor web se cuenta con la app que lo abrió
                name = self.owner(pid)
            a = apps.setdefault(name or base[:28], [0, 0])
            a[0] += mb
            a[1] += 1
        used = info["MemTotal"] - info["MemAvailable"]
        top = sorted(apps.items(), key=lambda a: -a[1][0])[:8]
        top = [{"n": n, "mb": round(mb), "c": c} for n, (mb, c) in top]
        return {"total": info["MemTotal"], "used": used, "swap": info["SwapTotal"] - info["SwapFree"], "swapT": info["SwapTotal"], "apps": top,
                "otros": max(0, used - sum(a["mb"] for a in top))}

    @staticmethod
    def owner(pid):
        for _ in range(4):
            with open(f"/proc/{pid}/status") as f:
                pid = next(l for l in f if l.startswith("PPid:")).split()[1]
            if pid in ("0", "1"):
                break
            with open(f"/proc/{pid}/comm") as f:
                name = f.read().strip()
            for word, app in (("skills", "Skills Manager"), ("handy", "Handy")):
                if word in name:
                    return app
        return "WebKit"

    async def memory_loop(self):
        while True:
            try:
                m = await asyncio.to_thread(self.read_memory)
                wins = (self.b.data.get("ventanas") or {}).get("w", [])
                for a in m["apps"]:
                    a["w"] = [w["id"] for w in wins if w["a"] == a["n"]]
                self.b.put("memoria", m)
            except (OSError, ValueError, KeyError) as e:
                print("memoria:", e, flush=True)
            watching = time.monotonic() < self.mem_until
            self.mem_wake.clear()
            try:
                await asyncio.wait_for(self.mem_wake.wait(), 6 if watching else 120)
            except asyncio.TimeoutError:
                pass

    # ---- uso de Claude Code por cuenta, tal como lo lee Orca
    async def accounts_loop(self):
        while True:
            try:
                await self.read_accounts()
            except Exception as e:
                print("cuentas:", type(e).__name__, e, flush=True)
            await asyncio.sleep(60)

    async def read_accounts(self):
        r = json.loads(await run(self.ORCA, "account", "list", "--json", wait=15) or "{}").get("result")
        if not r:
            return
        limits, now = r.get("rateLimits") or {}, r["claude"].get("activeAccountId")
        use = {a["accountId"]: a.get("rateLimits") for a in limits.get("inactiveClaudeAccounts") or []}
        use[now or "claude-system-default"] = limits.get("claude")
        rows = [(a["id"], a["email"]) for a in r["claude"].get("accounts") or []]
        mail = r["claude"].get("systemDefaultEmail")
        if mail and mail not in [m for _, m in rows]:  # la sesión propia de la laptop, si no está en Orca
            rows.append(("claude-system-default", mail))
        out = []
        for i, email in rows:
            u = use.get(i) or {}
            lim = [{"k": k, "p": round(u[f]["usedPercent"]), "min": u[f]["windowMinutes"], "at": u[f].get("resetsAt")}
                   for f, k in (("session", "sesion"), ("weekly", "semana"), ("fableWeekly", "fable")) if u.get(f)]
            out.append({"mail": email, "plan": (u.get("planType") or "").replace("_", " "), "on": i == (now or "claude-system-default"),
                        "lim": lim, "at": u.get("updatedAt"), "err": u.get("status") not in (None, "ok")})
        self.b.put("cuentas", sorted(out, key=lambda a: not a["on"]))

    # ---- ajustes: temas.json se vuelve a leer solo cuando cambia
    async def themes_loop(self):
        path, seen, pages = os.path.join(self.HERE, "temas.json"), None, None
        while True:
            try:
                stamp = os.stat(os.path.expanduser("~/.config/PhoneBox/config.json")).st_mtime_ns
                if stamp != pages:
                    pages = stamp
                    self.read_pages()
                stamp = os.stat(path).st_mtime_ns
                if stamp != seen:
                    seen = stamp
                    with open(path) as f:
                        self.themes = [t for t in json.load(f)["temas"] if t.get("id")][:40]
                    self.show_prefs()
            except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
                print("temas o páginas no se pudieron leer:", e, flush=True)
            await asyncio.sleep(3)

    def read_pages(self):
        """Páginas activas, en su orden: así el selector de la tablet siempre coincide con los ajustes de PhoneBox."""
        with open(os.path.expanduser("~/.config/PhoneBox/config.json")) as f:
            self.b.put("paginas", [{"id": p["id"], "n": p.get("title") or p["id"]} for p in json.load(f)["pages"] if p.get("enabled", True)])

    def show_prefs(self, **new):
        if new:
            self.prefs.update(new)
            with open(self.PREFS + ".tmp", "w") as f:
                json.dump(self.prefs, f)
            os.replace(self.PREFS + ".tmp", self.PREFS)
        ids = [t["id"] for t in self.themes]
        tema = self.prefs.get("tema")
        self.b.put("ajustes", {"tema": tema if tema in ids else (ids or [""])[0], "calma": bool(self.prefs.get("calma")), "temas": self.themes})

    async def do(self, cmd, value):
        if cmd == "procesos":
            self.mem_until = time.monotonic() + 45
            return self.mem_wake.set()
        if cmd == "tema":
            return self.show_prefs(tema=self.themes[value]["id"]) if value < len(self.themes) else None
        if cmd == "calma":
            return self.show_prefs(calma=not self.prefs.get("calma"))
        if cmd == "cerrar":  # cierre normal, como el botón de la ventana: la app puede pedir guardar
            return await self.dispatch("closewindow", "address:" + self.wins[value]["addr"]) if value in self.wins else None
        if cmd in ("ventana", "mover", "cambiar", "izquierda", "derecha", "nuevo", "pantallas"):
            a, b = divmod(value, 1000)
            async with self.lock:  # dos toques seguidos se hacen en orden
                await self.read_windows()
                win = {i: w["addr"] for i, w in self.wins.items()}
                if cmd == "ventana" and value in win:
                    await self.go(win[value])
                elif cmd == "mover" and a in win and b:
                    await self.place({win[a]: b})
                elif cmd == "cambiar" and a in win and b in win and a != b:
                    x, y = self.wins[a]["ws"], self.wins[b]["ws"]
                    if x == y:  # mismo escritorio: cambian de lugar entre sí
                        await self.batch("focuswindow address:" + win[a], "swapwindow address:" + win[b])
                        await self.go(win[a])
                    else:
                        await self.place({win[a]: y, win[b]: x})
                elif cmd == "nuevo" and a in win and b < len(self.mons):  # b: la pantalla donde nace el escritorio
                    used = {w["ws"] for w in self.wins.values()} | {m["activeWorkspace"]["id"] for m in self.mons}
                    ws = next(i for i in range(1, 999) if i not in used)
                    self.homes[ws] = self.mons[b]["name"]
                    await self.place({win[a]: ws})
                elif cmd in ("izquierda", "derecha") and a in win and b in win and a != b:
                    if self.wins[a]["ws"] != self.wins[b]["ws"]:
                        await self.place({win[a]: self.wins[b]["ws"]})
                    cl = await self.clients()  # Hyprland decide de qué lado cae: si no es el pedido, se intercambian
                    if win[a] in cl and win[b] in cl and (cl[win[a]]["at"] < cl[win[b]]["at"]) != (cmd == "izquierda"):
                        await self.batch("focuswindow address:" + win[a], "swapwindow address:" + win[b])
                        await self.go(win[a])
                elif cmd == "pantallas" and len(self.mons) > 1:
                    await self.batch(f"swapactiveworkspaces {self.mons[0]['name']} {self.mons[1]['name']}")
            return await self.read_windows()
        if cmd in self.busy:
            return
        self.busy.add(cmd)
        self.show()
        try:
            await getattr(self, "do_" + cmd)(value)
        finally:
            self.busy.discard(cmd)
            await self.read_status()
            self.check.set()

    async def do_vpn(self, _):
        on = self.st.get("vpn")
        ok = await run("nmcli", "con", "down" if on else "up", self.VPN) is not None
        self.say(("VPN desconectada" if on else "VPN conectada") if ok else "No se pudo cambiar la VPN", not ok)

    async def do_mic(self, _):
        await run("wpctl", "set-mute", "@DEFAULT_AUDIO_SOURCE@", "toggle", wait=4)

    async def do_cola(self, _):
        await self.read_queue()

    async def do_filtro(self, _):
        on = self.st.get("filtro") != "off"
        ok = await run(os.path.expanduser("~/.local/bin/filtro-privacidad"), "off" if on else "on", wait=60) is not None
        self.veil_ok = ok
        self.say(("Filtro apagado: Claude recibe los datos sin filtrar" if on else "Filtro activo") if ok else "El filtro no respondió; revisa el servicio", on or not ok)

    async def do_grabar(self, _):
        if await self.active("phonebox-grabacion"):
            await run("systemctl", "--user", "stop", "phonebox-grabacion")
            return self.say("Grabación guardada en Vídeos/Grabaciones")
        folder = os.path.join((await run("xdg-user-dir", "VIDEOS") or os.path.expanduser("~/Vídeos")).strip(), "Grabaciones")
        os.makedirs(folder, exist_ok=True)
        await self.read_windows()
        if not self.mons:
            return self.say("Hyprland no respondió", True)
        screen = next((m["name"] for m in self.mons if m["focused"]), self.mons[0]["name"])
        path = os.path.join(folder, time.strftime("%Y-%m-%d %H.%M.%S.mp4"))
        await run("systemd-run", "--user", "--collect", "--quiet", "--unit=phonebox-grabacion", "-p", "KillSignal=SIGINT", "-p", "TimeoutStopSec=15",
                  "gpu-screen-recorder", "-w", screen, "-f", "30", "-a", "default_output", "-o", path)
        await asyncio.sleep(1.2)
        ok = await self.active("phonebox-grabacion")
        self.say("Grabando la pantalla" if ok else "No se pudo grabar la pantalla", not ok)

    async def focus_mode(self, on):
        return await run("quickshell", "-p", self.ISLAND, "ipc", "call", "island", "focus", "true" if on else "false", wait=5) is not None

    async def do_junta(self, _):
        if await self.active("phonebox-junta"):
            try:
                with open(self.MEETING) as f:
                    before = json.load(f)
            except (OSError, ValueError):
                before = {}
            await run("systemctl", "--user", "stop", "phonebox-junta")
            if not before.get("focus"):
                await self.focus_mode(False)
            if before.get("music"):
                await run("playerctl", "-p", "spotify", "play", wait=4)
            return self.say("Modo junta terminado")
        try:
            with open(self.ISLAND_CFG) as f:
                focus = bool(json.load(f).get("focus"))
        except (OSError, ValueError):
            focus = False
        music = (await run("playerctl", "-p", "spotify", "status", wait=4) or "").strip() == "Playing"
        with open(self.MEETING, "w") as f:
            json.dump({"focus": focus, "music": music}, f)
        if music:
            await run("playerctl", "-p", "spotify", "pause", wait=4)
        quiet = await self.focus_mode(True)
        await run("systemd-run", "--user", "--collect", "--quiet", "--unit=phonebox-junta", "systemd-inhibit", "--what=idle:sleep",
                  "--who=PhoneBox", "--why=Modo junta", "sleep", "infinity")
        self.say("Modo junta activo" if quiet else "Modo junta activo, pero las notificaciones siguen sonando", not quiet)

    async def do_captura(self, _):
        area = (await run("slurp", wait=60) or "").strip()
        if not area:
            return self.say("Captura cancelada")
        grim = await asyncio.create_subprocess_exec("grim", "-g", area, "-", stdout=subprocess.PIPE)
        png, _ = await grim.communicate()
        if grim.returncode or not png:
            return self.say("No se pudo capturar", True)
        copy = await asyncio.create_subprocess_exec("wl-copy", "--type", "image/png", stdin=subprocess.PIPE,
                                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        await copy.communicate(png)
        self.say("Captura lista para pegar" if copy.returncode == 0 else "No se pudo copiar la captura", copy.returncode != 0)

    async def do_claude(self, value):
        key = self.sessions.get(value)
        if not key:
            return
        ok = await run(self.ORCA, "worktree", "activate", "--worktree", "identity:" + key, "--json", wait=10) is not None
        orca = next((w for w in (self.b.data.get("ventanas") or {}).get("w", []) if w["a"] == "Orca"), None)
        if orca:
            await self.go(self.wins[orca["id"]]["addr"])
        if not ok:
            self.say("Orca no respondió", True)


async def serve():
    b = Bridge()
    b.desk = Desk(b)
    try:
        os.unlink(SOCK)
    except FileNotFoundError:
        pass
    ws = await asyncio.start_server(b.websocket, "127.0.0.1", PORT)
    old = os.umask(0o177)
    orders = await asyncio.start_unix_server(b.command, SOCK)
    os.umask(old)
    async with ws, orders:
        await asyncio.gather(b.pusher(), b.fallback(), b.desk.windows(), b.desk.status(), b.desk.queue_loop(), b.desk.memory_loop(), b.desk.accounts_loop(), b.desk.themes_loop())


if __name__ == "__main__":
    if len(sys.argv) == 1:
        asyncio.run(serve())
    elif parse(sys.argv[1:]):
        with socket.socket(socket.AF_UNIX) as s:
            s.settimeout(2)
            s.connect(SOCK)
            s.sendall((" ".join(sys.argv[1:]) + "\n").encode())
    else:
        sys.exit("orden no válida")
