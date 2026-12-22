#!/usr/bin/python3 -I
"""Une cada página con su base. `construir.py demo carpeta` agrega datos de muestra para verla en un navegador."""
import base64, re, sys
from pathlib import Path
here = Path(__file__).resolve().parent
PAGES = ["inicio", "ventanas", "atajos", "procesos", "claude", "ajustes"]


def themes_css():
    """Cada archivo de temas/ solo actúa cuando ese tema está puesto."""
    load = lambda m: "data:font/woff2;base64," + base64.b64encode((here / f"temas/{m[1]}.woff2").read_bytes()).decode()
    return "".join(re.sub(r"__FUENTE:([\w-]+)__", load, f.read_text()) for f in sorted((here / "temas").glob("*.css")))


def build(name, demo=False):
    read = lambda f: (here / f).read_text()
    font = base64.b64encode((here / "sora.woff2").read_bytes()).decode()
    demo_js = read("demo.js").replace("__TEMAS__", read("temas.json")) if demo else ""
    html = read(f"{name}.src.html").replace("/*BASE*/", read("base.css").replace("__FONT__", font))
    html = html.replace("</style>", themes_css() + "</style>", 1)
    return html.replace("/*BASEJS*/", demo_js + read("base.js").replace("__ME__", "home" if name == "inicio" else name))


if __name__ == "__main__":
    for n in PAGES:
        if (here / f"{n}.src.html").exists():
            (Path(sys.argv[2]) / f"{n}.html").write_text(
                '<!doctype html><html lang="es"><meta charset="utf-8"><title>PhoneBox</title>' + build(n, True) + "</html>")
