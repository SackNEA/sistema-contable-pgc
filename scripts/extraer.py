#!/usr/bin/env python3
"""
extraer.py - Pasa a la IA SOLO lo necesario, no los archivos enteros.

Ejecútalo desde la raíz del proyecto. Recorre `main.py`, todo `app/` y el HTML
de `frontend/`. Comandos:

  py scripts/extraer.py mapa
      Crea mapa_proyecto.md: lista de todas las funciones, rutas y bloques
      del HTML con sus lineas y su tamano aproximado en tokens.

  py scripts/extraer.py fn nombre1 nombre2 id:sec-asientos ...
      Crea fragmento.txt con el codigo COMPLETO de esas funciones
      (Python o JavaScript, las busca en los dos archivos). Si pones
      un nombre con id: delante (ej: id:sec-asientos) extrae ese
      bloque de HTML. Puedes mezclar todo en un solo comando.

Despues adjuntas a la IA mapa_proyecto.md y fragmento.txt en lugar de los
archivos enteros. Este script solo LEE tus archivos: no modifica nada.
"""
import ast
import difflib
import re
import sys
from datetime import datetime
from pathlib import Path

CARPETA = Path(__file__).resolve().parents[1]
DIR_APP = CARPETA / "app"
DIR_FRONTEND = CARPETA / "frontend"
PY = CARPETA / "main.py"
CHARS_POR_TOKEN = 2.9  # medido en este proyecto (codigo + espanol)


def tokens(texto: str) -> int:
    return int(len(texto) / CHARS_POR_TOKEN)


def archivos_py() -> list[Path]:
    """`main.py` (fachada) y todos los módulos de `app/`."""
    archivos = [PY] if PY.exists() else []
    if DIR_APP.exists():
        archivos += sorted(DIR_APP.rglob("*.py"))
    return archivos


def encontrar_html():
    for carpeta in (DIR_FRONTEND, CARPETA):
        for nombre in ("plan_general_contable.html", "plan general contable.html"):
            if (carpeta / nombre).exists():
                return carpeta / nombre
        htmls = sorted(carpeta.glob("*.html"))
        if htmls:
            return htmls[0]
    return None


def leer(ruta: Path) -> str:
    return ruta.read_text(encoding="utf-8", errors="replace")


# ---------------------------------------------------------------- Python ---
def py_bloques(ruta: Path):
    codigo = leer(ruta)
    lineas = codigo.splitlines()
    bloques = []
    for nodo in ast.parse(codigo).body:
        if not isinstance(nodo, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        ini = min([nodo.lineno] + [d.lineno for d in nodo.decorator_list])
        fin = nodo.end_lineno
        rutas = []
        for d in nodo.decorator_list:
            if (isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute)
                    and d.args and isinstance(d.args[0], ast.Constant)):
                rutas.append(f"{d.func.attr.upper()} {d.args[0].value}")
        texto = "\n".join(lineas[ini - 1:fin])
        bloques.append({"nombre": nodo.name, "ini": ini, "fin": fin,
                        "rutas": rutas, "texto": texto,
                        "clase": isinstance(nodo, ast.ClassDef)})
    return bloques


# ------------------------------------------------------------ JavaScript ---
RE_FN_JS = re.compile(r"^(\s*)(?:async\s+)?function\s+([A-Za-z_$][\w$]*)\s*\(")


def js_bloques(ruta: Path):
    lineas = leer(ruta).splitlines()
    bloques = []
    for i, linea in enumerate(lineas):
        m = RE_FN_JS.match(linea)
        if not m:
            continue
        sangria, nombre = m.group(1), m.group(2)
        cierre = re.compile(r"^" + re.escape(sangria) + r"\}[;)\s]*$")
        fin = None
        for j in range(i, len(lineas)):
            if j > i and cierre.match(lineas[j]):
                fin = j
                break
        if fin is None:
            continue
        texto = "\n".join(lineas[i:fin + 1])
        bloques.append({"nombre": nombre, "ini": i + 1, "fin": fin + 1,
                        "nivel": len(sangria), "texto": texto})
    return bloques


# ------------------------------------------------------------------ HTML ---
def html_por_id(ruta: Path, ident: str):
    texto = leer(ruta)
    m = re.search(r"<(\w+)\b[^>]*\bid=[\"']" + re.escape(ident) + r"[\"'][^>]*>", texto)
    if not m:
        return None
    etiqueta = m.group(1).lower()
    if m.group(0).rstrip().endswith("/>") or etiqueta in ("input", "img", "br", "hr", "meta", "link"):
        fin = m.end()
    else:
        profundidad = 0
        fin = None
        for t in re.finditer(r"<(/?)" + etiqueta + r"\b[^>]*?(/?)>", texto[m.start():], re.I):
            if t.group(2) == "/":
                continue
            profundidad += -1 if t.group(1) else 1
            if profundidad == 0:
                fin = m.start() + t.end()
                break
        if fin is None:
            return None
    ini_l = texto.count("\n", 0, m.start()) + 1
    fin_l = texto.count("\n", 0, fin) + 1
    return {"nombre": ident, "ini": ini_l, "fin": fin_l, "texto": texto[m.start():fin]}


def ids_grandes(ruta: Path, minimo_lineas: int = 12):
    texto = leer(ruta)
    vistos, salida = set(), []
    for m in re.finditer(r"<(\w+)\b[^>]*\bid=[\"']([^\"']+)[\"']", texto):
        if m.group(1).lower() in ("script", "style", "input", "button", "label", "option", "span"):
            continue
        ident = m.group(2)
        if ident in vistos:
            continue
        vistos.add(ident)
        bloque = html_por_id(ruta, ident)
        if bloque and bloque["fin"] - bloque["ini"] + 1 >= minimo_lineas:
            salida.append(bloque)
    return salida


# --------------------------------------------------------------- comandos ---
def comando_mapa(html):
    out = [f"# Mapa del proyecto (generado {datetime.now():%Y-%m-%d %H:%M})", "",
           "Usalo para saber que existe y donde. Pide los fragmentos por nombre.", ""]
    for ruta_py in archivos_py():
        texto = leer(ruta_py)
        total = len(texto.splitlines())
        relativa = ruta_py.relative_to(CARPETA).as_posix()
        out += [f"## {relativa} ({total} lineas, ~{tokens(texto):,} tokens)", ""]
        for b in py_bloques(ruta_py):
            ruta = f" -- {', '.join(b['rutas'])}" if b["rutas"] else ""
            tipo = "clase" if b["clase"] else "def"
            out.append(f"- {tipo} `{b['nombre']}` (l.{b['ini']}-{b['fin']}, ~{tokens(b['texto']):,} tk){ruta}")
        out.append("")
    if html:
        total = len(leer(html).splitlines())
        out += [f"## {html.name} ({total} lineas, ~{tokens(leer(html)):,} tokens)", "",
                "### Bloques de HTML con id (secciones, pestanas, ventanas)", ""]
        for b in ids_grandes(html):
            out.append(f"- id `{b['nombre']}` (l.{b['ini']}-{b['fin']}, ~{tokens(b['texto']):,} tk)")
        out += ["", "### Funciones JavaScript (la sangria indica si estan dentro de otra)", ""]
        for b in js_bloques(html):
            out.append(f"{'  ' * min(b['nivel'] // 2, 4)}- `{b['nombre']}` (l.{b['ini']}-{b['fin']}, ~{tokens(b['texto']):,} tk)")
    destino = CARPETA / "mapa_proyecto.md"
    contenido = "\n".join(out) + "\n"
    destino.write_text(contenido, encoding="utf-8")
    print(f"Creado {destino.name} (~{tokens(contenido):,} tokens).")


def comando_fn(nombres, html):
    todos = []
    for ruta_py in archivos_py():
        relativa = ruta_py.relative_to(CARPETA).as_posix()
        todos += [(relativa, "py", b) for b in py_bloques(ruta_py)]
    if html:
        todos += [(html.name, "js", b) for b in js_bloques(html)]
    piezas, usados = [], 0
    for nombre in nombres:
        if nombre.startswith("id:") or nombre.startswith("#"):
            ident = nombre[3:] if nombre.startswith("id:") else nombre[1:]
            b = html_por_id(html, ident) if html else None
            if not b:
                print(f"  NO encontrado: id={ident}")
                continue
            piezas.append(f"===== ARCHIVO: {html.name} | id={ident} | lineas {b['ini']}-{b['fin']} =====\n{b['texto']}\n")
            usados += tokens(b["texto"])
            print(f"  OK id={ident} (~{tokens(b['texto']):,} tk)")
            continue
        halladas = [t for t in todos if t[2]["nombre"] == nombre]
        if not halladas:
            parecidas = difflib.get_close_matches(nombre, [t[2]["nombre"] for t in todos], n=3)
            print(f"  NO encontrada: {nombre}" + (f"  (quizas: {', '.join(parecidas)})" if parecidas else ""))
            continue
        for archivo, _, b in halladas:
            piezas.append(f"===== ARCHIVO: {archivo} | {b['nombre']} | lineas {b['ini']}-{b['fin']} =====\n{b['texto']}\n")
            usados += tokens(b["texto"])
            print(f"  OK {b['nombre']} ({archivo}, ~{tokens(b['texto']):,} tk)")
    guardar(piezas, usados)


def comando_id(ids, html):
    if not html:
        print("No encuentro el archivo .html en frontend/ ni en la raíz.")
        return
    piezas, usados = [], 0
    for ident in ids:
        b = html_por_id(html, ident)
        if not b:
            print(f"  NO encontrado: id={ident}")
            continue
        piezas.append(f"===== ARCHIVO: {html.name} | id={ident} | lineas {b['ini']}-{b['fin']} =====\n{b['texto']}\n")
        usados += tokens(b["texto"])
        print(f"  OK id={ident} (~{tokens(b['texto']):,} tk)")
    guardar(piezas, usados)


def guardar(piezas, usados):
    if not piezas:
        print("No se ha creado fragmento.txt (no hubo nada que extraer).")
        return
    destino = CARPETA / "fragmento.txt"
    destino.write_text("\n".join(piezas), encoding="utf-8")
    print(f"Creado {destino.name}: ~{usados:,} tokens.")


def main():
    if len(sys.argv) < 2 or sys.argv[1] not in ("mapa", "fn", "id"):
        print(__doc__)
        return
    html = encontrar_html()
    orden, args = sys.argv[1], sys.argv[2:]
    if orden == "mapa":
        comando_mapa(html)
    elif not args:
        print("Falta decir que extraer. Ejemplo: py scripts/extraer.py fn renderizarMayor")
    elif orden == "fn":
        comando_fn(args, html)
    else:
        comando_id(args, html)


if __name__ == "__main__":
    main()
