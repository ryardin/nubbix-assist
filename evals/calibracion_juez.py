"""Calibración de los jueces (L5 › Chequeos deterministas: "antes de confiar en un juez, se calibra").

    python -m evals.calibracion_juez evals/results/<carpeta>_generation           # arma la planilla
    python -m evals.calibracion_juez evals/results/<carpeta>_generation --contar  # cuenta el acuerdo
    python -m evals.calibracion_juez <carpeta> --ronda 2 --juez faithfulness [--contar]

Paso 1 escribe <carpeta>/calibracion_juez.md con 10 respuestas: TODAS las que algún juez marcó
(faithfulness < 1 o correctitud < 1) y, hasta completar 10, una muestra con semilla fija de las
demás. Cada una trae la pregunta, la referencia, la respuesta, los chunks citados y los dos
veredictos, con una casilla por juez. Una persona la revisa a mano y marca [x] si está de acuerdo.

Paso 2 cuenta las casillas. Criterio (docs/decisiones.md, fase 6): el juez se acepta si coincide
con la revisión humana en 9 de 10 respuestas o más, en cada juez.

Rondas siguientes (después de ajustar un prompt y rejuzgar): escriben calibracion_juez_<n>.md con
preguntas que no estuvieron en las rondas anteriores, porque el ajuste salió de ellas. Una
respuesta por pregunta: hasta 5 marcadas y el resto aprobadas, para ver si el juez es permisivo.

No llama a ningún modelo: lee rows.jsonl.
"""

import argparse
import random
import re
import sys
from pathlib import Path

from evals import label_chunks
from evals.generation import leer_filas
from evals.judges import correctitud, faithfulness

N = 10
SEED = 20261214
UMBRAL = 9
MAX_MARCADAS = 5          # Rondas 2 en adelante
JUECES = {"faithfulness": "faithfulness", "correctitud": "correctness"}   # nombre en la planilla → en rows.jsonl
_TITULO = re.compile(r"^## \d+\. (G-\d+) ·", re.MULTILINE)
_CASILLA = re.compile(r"^- \[([ xX])\] De acuerdo con el juez de (faithfulness|correctitud)", re.MULTILINE)


def archivo(ronda: int) -> str:
    return "calibracion_juez.md" if ronda == 1 else f"calibracion_juez_{ronda}.md"


def elegir_ronda(filas: list[dict], vistas: set[str], juez: str) -> list[dict]:
    """Ronda 2 en adelante: una respuesta por pregunta no revisada, con veredicto legible de ese juez."""
    puntaje = {"faithfulness": faithfulness, "correctitud": correctitud}[juez]
    clave = JUECES[juez]
    rng = random.Random(SEED)
    candidatas = [(f, puntaje((f.get("juicios") or {}).get(clave))) for f in filas
                  if f["status"] == "ok" and f["id"] not in vistas]
    candidatas = sorted((c for c in candidatas if c[1] is not None), key=lambda c: (c[0]["id"], c[0]["strategy"]))
    rng.shuffle(candidatas)
    elegidas: dict[str, dict] = {}
    for f, v in candidatas:
        if v < 1 and len(elegidas) < MAX_MARCADAS:
            elegidas.setdefault(f["id"], f)
    for f, v in candidatas:
        if v == 1 and len(elegidas) < N:
            elegidas.setdefault(f["id"], f)
    return sorted(elegidas.values(), key=lambda f: f["id"])


def elegir(filas: list[dict]) -> list[dict]:
    juzgadas = [f for f in filas if f["status"] == "ok" and (f.get("juicios") or {}).get("faithfulness")]
    def menor_que_1(valor: float | None) -> bool:
        return valor is not None and valor < 1

    marcadas = [f for f in juzgadas
                if menor_que_1(faithfulness(f["juicios"]["faithfulness"]))
                or menor_que_1(correctitud(f["juicios"]["correctness"]))]
    resto = [f for f in juzgadas if f not in marcadas]
    rng = random.Random(SEED)
    muestra = rng.sample(resto, max(0, min(len(resto), N - len(marcadas))))
    return sorted(marcadas + muestra, key=lambda f: (f["id"], f["strategy"]))


def planilla(elegidas: list[dict], golden: dict[str, dict], jueces: tuple[str, ...] = tuple(JUECES)) -> str:
    L = ["# Calibración de los jueces — revisión manual", "",
         "Para cada respuesta: leé los chunks citados y la referencia, y marcá **[x]** en cada juez si estás de acuerdo "
         "con su veredicto **completo** (todas las afirmaciones y su respaldo; el veredicto de correctitud). "
         "Si no, dejalo en [ ] y anotá por qué en *Nota*.", "",
         f"Criterio: cada juez se acepta con {UMBRAL} de {len(elegidas)} o más. "
         "Después: `python -m evals.calibracion_juez <carpeta> --contar`.", ""]
    for n, f in enumerate(elegidas, 1):
        p, j = golden[f["id"]], f["juicios"]
        L += [f"## {n}. {f['id']} · {f['strategy']} · {p['tipo']}", "",
              f"**Pregunta:** {p['pregunta']}", "",
              f"**Referencia:** {p['respuesta_referencia'] or 'Fuera de base: tendría que abstenerse.'}", "",
              f"**Respuesta:** {f['answer']}", "", "**Chunks citados:**", ""]
        for chunk_id, texto in f["chunks_citados"]:
            # En un bloque de código: el chunk trae sus propios encabezados "##", que romperían la planilla.
            L += [f"<details><summary><code>{chunk_id}</code></summary>", "", "```text", texto.strip(), "```", "",
                  "</details>", ""]
        if "faithfulness" in jueces:
            fa = j["faithfulness"]
            L += [f"**Juez de faithfulness** → {faithfulness(fa)}", ""]
            if fa.get("veredicto"):
                L += ["| Afirmación | ¿Respaldada? |", "|---|---|"]
                L += [f"| {a['texto']} | {'sí' if a['respaldada'] else '**no**'} |" for a in fa["veredicto"]["afirmaciones"]]
            else:
                L.append(f"Sin veredicto: {fa.get('error')}")
            L += ["", "- [ ] De acuerdo con el juez de faithfulness", ""]
        co = j.get("correctness")
        if co and "correctitud" in jueces:
            v = co.get("veredicto") or {}
            L += [f"**Juez de correctitud** → {v.get('veredicto', co.get('error'))}: {v.get('motivo', '')}", "",
                  "- [ ] De acuerdo con el juez de correctitud", ""]
        L += ["*Nota:* ", "", "---", ""]
    return "\n".join(L)


def contar(texto: str) -> dict[str, tuple[int, int]]:
    out = {}
    for marca, juez in _CASILLA.findall(texto):
        hechos, total = out.get(juez, (0, 0))
        out[juez] = (hechos + (marca.lower() == "x"), total + 1)
    return out


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Calibración de los jueces de generación.")
    parser.add_argument("carpeta", type=Path)
    parser.add_argument("--contar", action="store_true", help="Cuenta el acuerdo en una planilla ya revisada.")
    parser.add_argument("--ronda", type=int, default=1, help="Ronda de calibración (2 en adelante: preguntas nuevas).")
    parser.add_argument("--juez", choices=list(JUECES), default="faithfulness", help="Juez de la ronda 2 en adelante.")
    args = parser.parse_args()
    destino = args.carpeta / archivo(args.ronda)

    if args.contar:
        resultado = contar(destino.read_text(encoding="utf-8"))
        for juez, (acuerdo, total) in resultado.items():
            veredicto = "se acepta" if acuerdo >= UMBRAL * total / N else "NO se acepta: ajustar el prompt y --rejuzgar"
            print(f"{juez}: {acuerdo}/{total} de acuerdo → {veredicto}")
        return 0

    if destino.exists():
        print(f"{destino} ya existe: no se pisa una revisión hecha. Borrala a mano si querés regenerarla.")
        return 1
    golden = {p["id"]: p for p in label_chunks.cargar(label_chunks.DATASET)}
    filas = leer_filas(args.carpeta)
    if args.ronda == 1:
        texto = planilla(elegidas := elegir(filas), golden)
    else:
        vistas = {i for r in range(1, args.ronda)
                  for i in _TITULO.findall((args.carpeta / archivo(r)).read_text(encoding="utf-8"))}
        texto = planilla(elegidas := elegir_ronda(filas, vistas, args.juez), golden, (args.juez,))
    destino.write_text(texto, encoding="utf-8")
    print(f"Planilla con {len(elegidas)} respuestas en {destino}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
