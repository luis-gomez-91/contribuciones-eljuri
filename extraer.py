#!/usr/bin/env python3
"""Lee los clones de .repos/ y los PRs de GitHub, y escribe data.js para index.html.

Reglas (iguales para todas las personas):
- Solo la rama principal de cada repo, sin commits de fusión.
- Cada persona suma todos sus correos de git (PERSONAS).
- Solo cuentan archivos de código escrito: NO_ES_CODIGO deja fuera lockfiles, binarios,
  imágenes, SDKs y librerías copiadas, modelos de datos, código generado, respaldos,
  colecciones de Postman, migraciones automáticas y carpetas de skills de IA.
- Un commit que aparece en varios repos (historial copiado) cuenta una sola vez,
  en el repo con menos commits: el de origen, como un starter.
- Un commit que deja exactamente los mismos archivos que uno anterior de otro repo
  (un proyecto copiado a un repo nuevo) no cuenta.
- Por commit, min(altas, bajas) son líneas modificadas; el resto de altas, nuevas;
  el resto de bajas, borradas.
- Apps copiadas de VTEX: en una carpeta cuyo manifest.json es de vendor "vtex", los
  archivos nuevos se comparan con la versión original publicada en github.com/vtex-apps
  (la del manifest) y solo cuenta lo que cambia. REUSO añade otras bases conocidas
  (código reutilizado de otro repo propio).
- Código vivo: de quién es cada línea de código que existe hoy en la rama principal
  (git blame), con los mismos archivos; las líneas iguales al original cuentan como "otros".
"""
import collections
import datetime
import json
import os
import re
import subprocess
import sys

ORG = "eljuri"
EXCLUIDOS = {
    "academia-moodle-web", "directa-crm-frontend", "directa-crm-backend",
    "durancity-html-web", "durancity-evo-patches", "yallafest-html-web",
    "helirent-html-web", "ecoparq-monorepo", "pos-backend", "pos-frontend",
}
# Personas a medir y sus correos de git: en personas.json (no se sube al repo).
# Copia personas.example.json a personas.json y rellénalo.
PERSONAS = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "personas.json")))
NO_ES_CODIGO = re.compile("|".join([
    r"(^|/)(package-lock\.json|npm-shrinkwrap\.json|yarn\.lock|pnpm-lock\.yaml|poetry\.lock|uv\.lock|Pipfile\.lock|composer\.lock|Gemfile\.lock|Podfile\.lock)$",
    r"\.(svg|png|jpe?g|gif|ico|webp|bmp|pdf|woff2?|ttf|otf|eot|mp4|mp3|zip|gz|so|dylib|dll|a|jar|wasm|tflite|bin|onnx|pt)$",
    r"\.(min\.js|min\.css|map|csv|dot)$",
    r"(^|/)(node_modules|dist|build|vendor|\.next|\.expo|Pods|sapnwrfc|sapjco3|nwrfcsdk)/",
    r"(^|/)public/models/|(^|/)haarcascade[^/]*\.xml$",
    r"(^|/)\.(agents|cursor|claude)/",
    r"(^|/)(generated|__generated__)/|\.generated\.|(^|/)openapi[^/]*$|/api/src/schema\.ts$",
    r"(^|/)migrations/",
    r"\.(orig|bak)$|(^|/)[^/]*\.(backup|bakcup)\.[^/]*$",
    r"\.postman_collection\.json$",
    r"(^|/)CHANGELOG\.md$",
]), re.I)
# apps de ejemplo de VTEX que en su manifest.json no dicen vendor "vtex"
APPS_VTEX_EXTRA = {"example-payment-authorization-app"}
# carpeta de un repo -> otras bases además del original de VTEX: (repo propio, carpeta en ese repo)
REUSO = {
    ("vtex-colehaan", "unitystores-store-components"): [("vtex-unitystores", "store-components")],
}
POR_CORREO = {c: i for i, p in enumerate(PERSONAS) for c in p["correos"]}
POR_LOGIN = {p["login"]: i for i, p in enumerate(PERSONAS)}


def run(*args):
    return subprocess.run(args, capture_output=True, text=True, check=True, errors="replace").stdout


class Blobs:
    """Lee contenidos de git rápido con un solo proceso `git cat-file --batch` por repo."""
    def __init__(self, ruta):
        self.p = subprocess.Popen(["git", "-C", ruta, "cat-file", "--batch"], stdin=subprocess.PIPE, stdout=subprocess.PIPE)

    def lineas(self, objeto):
        self.p.stdin.write(objeto.encode() + b"\n"); self.p.stdin.flush()
        cabecera = self.p.stdout.readline().rstrip(b"\n")
        if cabecera.endswith((b" missing", b" ambiguous")):
            return None
        _, tipo, tam = cabecera.rsplit(b" ", 2)            # "<sha> <tipo> <tamaño>"
        datos = self.p.stdout.read(int(tam)); self.p.stdout.read(1)
        if tipo != b"blob":
            return None
        return datos.decode("utf-8", "replace").splitlines()


class Bases:
    """Contenido original contra el que se compara una carpeta copiada (VTEX o REUSO)."""
    def __init__(self, dir_repos):
        self.dir = dir_repos
        self.blobs = {}
        self.fuentes = {}   # (repo, carpeta) -> [(ruta git, ref, prefijo)]

    def _blobs(self, ruta):
        if ruta not in self.blobs:
            self.blobs[ruta] = Blobs(ruta)
        return self.blobs[ruta]

    def _original_vtex(self, app, version):
        ruta = os.path.join(self.dir, "_vtex", f"{app}@{version}.git")
        if not os.path.exists(ruta):
            r = subprocess.run(["git", "clone", "-q", "--bare", "--depth", "1", "--branch", f"v{version}",
                                f"https://github.com/vtex-apps/{app}.git", ruta], capture_output=True)
            if r.returncode != 0:
                print(f"aviso: no encontré vtex-apps/{app} v{version}; esa carpeta cuenta completa", file=sys.stderr)
                return None
        return (ruta, "HEAD", "")

    def preparar(self, repo, sha, fecha, carpeta):
        """Busca las bases de una carpeta la primera vez que aparece en un commit."""
        clave = (repo, carpeta)
        if clave in self.fuentes:
            return self.fuentes[clave]
        fuentes = []
        man = self._blobs(os.path.join(self.dir, repo + ".git")).lineas(f"{sha}:{carpeta}/manifest.json")
        try:
            m = json.loads("\n".join(man)) if man else {}
        except ValueError:
            m = {}
        if (m.get("vendor") == "vtex" or carpeta in APPS_VTEX_EXTRA) and m.get("version"):
            f = self._original_vtex(carpeta, m["version"])
            if f:
                fuentes.append(f)
        for otro, sub in REUSO.get(clave, []):
            ruta = os.path.join(self.dir, otro + ".git")
            ref = run("git", "-C", ruta, "rev-list", "-1", f"--before={fecha}T23:59:59", "HEAD").strip()
            if ref:
                fuentes.append((ruta, ref, sub + "/"))
        self.fuentes[clave] = fuentes
        return fuentes

    def original(self, repo, archivo):
        """Multiconjunto de líneas del archivo original, o None si la carpeta no tiene base."""
        if "/" not in archivo:
            return None
        carpeta, rel = archivo.split("/", 1)
        fuentes = self.fuentes.get((repo, carpeta))
        if not fuentes:
            return None
        total = collections.Counter()
        for ruta, ref, prefijo in fuentes:
            lineas = self._blobs(ruta).lineas(f"{ref}:{prefijo}{rel}")
            if lineas:
                total |= collections.Counter(lineas)
        return total


def commits_de(ruta, repo, bases):
    """[sha, árbol, fecha, correo, altas, bajas, asunto] de la rama principal, sin fusiones."""
    try:
        log = run("git", "-C", ruta, "log", "--no-merges", "--raw", "--no-abbrev", "--numstat",
                  "--date=short", "--format=@@%H\x1f%T\x1f%ad\x1f%ae\x1f%s", "HEAD")
    except subprocess.CalledProcessError:
        return []  # repo vacío
    blobs = Blobs(ruta)
    out, nuevos = [], {}
    for linea in log.splitlines():
        if linea.startswith("@@"):
            sha, arbol, fecha, correo, asunto = linea[2:].split("\x1f", 4)
            out.append([sha, arbol, fecha, correo.lower(), 0, 0, asunto]); nuevos = {}
        elif linea.startswith(":"):                       # --raw: archivos añadidos y su blob
            meta, archivo = linea.split("\t", 1)
            campos = meta.split()
            if campos[4] == "A" and "/" in archivo:
                nuevos[archivo] = campos[3]
                bases.preparar(repo, out[-1][0], out[-1][2], archivo.split("/", 1)[0])
        elif linea.strip():
            a, b, archivo = linea.split("\t", 2)
            if a == "-" or NO_ES_CODIGO.search(archivo.split(" => ")[-1].strip("{}")):
                continue
            a, b = int(a), int(b)
            if archivo in nuevos:                         # archivo copiado: solo cuenta lo que cambia
                original = bases.original(repo, archivo)
                if original is not None:
                    nuevo = collections.Counter(blobs.lineas(nuevos[archivo]) or [])
                    a, b = sum((nuevo - original).values()), sum((original - nuevo).values())
            out[-1][4] += a
            out[-1][5] += b
    return out


def codigo_vivo(ruta, repo, bases):
    """Líneas de código que existen hoy, por persona (+ 'otros' al final)."""
    cuenta = [0] * (len(PERSONAS) + 1)
    try:
        texto = run("git", "-C", ruta, "grep", "-I", "-l", "-e", "", "HEAD")
    except subprocess.CalledProcessError:
        return cuenta
    for linea in texto.splitlines():
        archivo = linea.split(":", 1)[1]
        if NO_ES_CODIGO.search(archivo):
            continue
        original = bases.original(repo, archivo) or collections.Counter()
        blame = run("git", "-C", ruta, "blame", "-w", "--line-porcelain", "HEAD", "--", archivo)
        quien = None
        for l in blame.splitlines():
            if l.startswith("author-mail "):
                quien = POR_CORREO.get(l[13:-1].lower(), len(PERSONAS))
            elif l.startswith("\t"):                      # el contenido de la línea
                if original[l[1:]] > 0:                   # igual que el original: no es de nadie del equipo
                    original[l[1:]] -= 1
                    quien = len(PERSONAS)
                cuenta[quien] += 1
    return cuenta


def vivo_con_cache(dir_repos, repos, bases):
    """git blame es lento: se guarda por repo y solo se recalcula si cambió la rama principal."""
    ruta_cache = os.path.join(dir_repos, ".vivo-cache.json")
    clave = NO_ES_CODIGO.pattern + "|" + json.dumps(PERSONAS) + "|" + repr(sorted(REUSO.items())) + "|vtex2"
    cache = {}
    if os.path.exists(ruta_cache):
        cache = json.load(open(ruta_cache))
        if cache.get("_clave") != clave:
            cache = {}
    vivo = {}
    for i, r in enumerate(repos):
        ruta = os.path.join(dir_repos, r + ".git")
        try:
            head = run("git", "-C", ruta, "rev-parse", "HEAD").strip()
        except subprocess.CalledProcessError:
            continue
        if cache.get(r, {}).get("head") != head:
            cache[r] = {"head": head, "vivo": codigo_vivo(ruta, r, bases)}
        if any(cache[r]["vivo"]):
            vivo[i] = cache[r]["vivo"]
    cache["_clave"] = clave
    json.dump(cache, open(ruta_cache, "w"))
    return vivo


def main(dir_repos, salida):
    repos = sorted(d[:-4] for d in os.listdir(dir_repos)
                   if d.endswith(".git") and d[:-4] not in EXCLUIDOS)
    bases = Bases(dir_repos)
    historial = {r: commits_de(os.path.join(dir_repos, r + ".git"), r, bases) for r in repos}

    # Proyectos copiados: el mismo árbol de archivos en otro repo, más tarde, no cuenta.
    primero = {}
    for r in repos:
        for sha, arbol, fecha, *_ in historial[r]:
            if arbol not in primero or (fecha, r) < primero[arbol]:
                primero[arbol] = (fecha, r)

    # Commits repetidos entre repos: se quedan en el repo más pequeño.
    vistos = set()
    commits = []
    for r in sorted(repos, key=lambda r: len(historial[r])):
        for sha, arbol, fecha, correo, a, b, asunto in historial[r]:
            p = POR_CORREO.get(correo)
            if p is None or sha in vistos or primero[arbol][1] != r:
                continue
            vistos.add(sha)
            m = min(a, b)
            commits.append([fecha, repos.index(r), p, a - m, m, b - m, sha[:7], asunto])

    prs = []
    for i, r in enumerate(repos):
        datos = json.loads(run("gh", "pr", "list", "-R", f"{ORG}/{r}", "--state", "all",
                               "--limit", "5000", "--json", "author,createdAt,state,number,title"))
        for pr in datos:
            p = POR_LOGIN.get((pr.get("author") or {}).get("login"))
            if p is not None:
                prs.append([pr["createdAt"][:10], i, p, pr["state"].lower(), pr["number"], pr["title"]])

    data = {
        "generado": datetime.date.today().isoformat(),
        "personas": [p["nombre"] for p in PERSONAS],
        "repos": repos,
        "excluidos": sorted(EXCLUIDOS),
        "commits": sorted(commits),
        "prs": sorted(prs),
        "vivo": vivo_con_cache(dir_repos, repos, bases),
    }
    with open(salida, "w") as f:
        f.write("window.DATA = ")
        json.dump(data, f, separators=(",", ":"))
        f.write(";\n")
    print(f"{len(commits)} commits y {len(prs)} PRs en {len(repos)} repos -> {salida}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
