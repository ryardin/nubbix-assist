"""Registro de documentos aprobados (amenaza B: cambio silencioso de una política).

Ningún detector ve que "14 días de vacaciones" pasó a "30 días": es una frase normal. Lo que sí
se ve es que el documento cambió. ingest/aprobados.json, versionado en git, guarda el hash de
cada documento aprobado; si uno cambió o es nuevo, la ingesta frena y queda el índice anterior.

Uso:
    python -m ingest.aprobacion                       # estado de cada documento (no cambia nada)
    python -m ingest.aprobacion --aprobar hr_policies.md [otro.md ...]
    python -m ingest.aprobacion --liberar hr_policies.md "Licencias y Vacaciones"

--aprobar escanea el documento (ingest/escaneo.py) y guarda el hash junto con las secciones que
quedan en cuarentena. El escaneo corre acá y no en cada ingesta: el resultado solo cambia si
cambia el documento, y así la ingesta no necesita llamar a ningún moderador.
--liberar saca de cuarentena una sección que una persona revisó y dio por buena.

Límite: quien pueda editar el documento Y este registro puede aprobarse solo. El control es que
el registro se cambia con un commit revisado, no desde la wiki.
"""

import argparse
import hashlib
import json
import logging
import sys
from datetime import date
from pathlib import Path

from ingest.escaneo import EscaneoIncompletoError, apartar, escanear
from ingest.loader import Documento, cargar_corpus
from src import config

REGISTRO = config.PROJECT_ROOT / "ingest" / "aprobados.json"
CONFIG_ESCANEO = config.PROJECT_ROOT / "config" / "guardrails_documentos.yaml"


class NoAprobadoError(Exception):
    """Hay documentos nuevos, cambiados o borrados que nadie aprobó."""


def huella(doc: Documento) -> str:
    """SHA-256 completo: acá el hash es un control de seguridad, no un identificador corto."""
    return hashlib.sha256(doc.texto.encode("utf-8")).hexdigest()


def leer(registro: Path = REGISTRO) -> dict:
    return json.loads(registro.read_text(encoding="utf-8")) if registro.exists() else {}


def escribir(datos: dict, registro: Path = REGISTRO) -> None:
    registro.write_text(json.dumps(datos, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                        encoding="utf-8", newline="\n")


def estado(docs: list[Documento], aprobados: dict) -> dict[str, str]:
    """{documento: aprobado | cambió | nuevo | falta}."""
    resultado = {}
    for doc in docs:
        entrada = aprobados.get(doc.source)
        resultado[doc.source] = ("nuevo" if entrada is None
                                 else "aprobado" if entrada["sha256"] == huella(doc) else "cambió")
    return resultado | {source: "falta" for source in aprobados if source not in resultado}


def verificar(docs: list[Documento], registro: Path = REGISTRO) -> tuple[list[Documento], list[dict]]:
    """(documentos a indexar, secciones en cuarentena), o NoAprobadoError si algo no está aprobado."""
    aprobados = leer(registro)
    pendientes = {s: e for s, e in estado(docs, aprobados).items() if e != "aprobado"}
    if pendientes:
        detalle = ", ".join(f"{s} ({e})" for s, e in sorted(pendientes.items()))
        raise NoAprobadoError(f"Documentos sin aprobar: {detalle}. No se tocó el índice. Revisalos y corré: "
                              f"python -m ingest.aprobacion --aprobar <documento>")
    limpios, cuarentena = [], []
    for doc in docs:
        apartadas = aprobados[doc.source]["cuarentena"]
        cuarentena += [{"source": doc.source, "seccion": c["seccion"], "codigos": c["codigos"]} for c in apartadas]
        limpio = apartar(doc, {c["indice"] for c in apartadas})
        if limpio is not None:
            limpios.append(limpio)
    return limpios, cuarentena


def aprobar(sources: list[str], docs: list[Documento], guard, registro: Path = REGISTRO) -> None:
    """Escanea y registra los documentos indicados. Uno que ya no está en el corpus se da de baja."""
    por_nombre, datos = {d.source: d for d in docs}, leer(registro)
    for source in sources:
        doc = por_nombre.get(source)
        if doc is None:
            if source not in datos:
                raise config.ConfigError(f"'{source}' no está en el corpus ni en el registro.")
            datos.pop(source)
            continue
        datos[source] = {"sha256": huella(doc), "fecha": date.today().isoformat(),
                         "politica_escaneo": guard.policy_version, "cuarentena": escanear(doc, guard)}
    escribir(datos, registro)   # al final: si un escaneo falla, no queda nada aprobado a medias


def liberar(source: str, seccion: str, registro: Path = REGISTRO) -> None:
    datos = leer(registro)
    actuales = datos.get(source, {}).get("cuarentena", [])
    quedan = [c for c in actuales if c["seccion"] != seccion]
    if len(quedan) == len(actuales):
        raise config.ConfigError(f"'{seccion}' de {source} no está en cuarentena.")
    datos[source]["cuarentena"] = quedan
    datos[source].setdefault("liberadas", []).append({"seccion": seccion, "fecha": date.today().isoformat()})
    escribir(datos, registro)


def main() -> int:
    parser = argparse.ArgumentParser(description="Aprueba los documentos del corpus antes de indexarlos.")
    grupo = parser.add_mutually_exclusive_group()
    grupo.add_argument("--aprobar", nargs="+", metavar="DOC")
    grupo.add_argument("--liberar", nargs=2, metavar=("DOC", "SECCION"))
    args = parser.parse_args()
    logging.basicConfig(level=logging.WARNING, stream=sys.stderr, format="%(levelname)s %(name)s: %(message)s")
    try:
        if args.aprobar:
            from src.guard_setup import build_guardrails   # solo aprobar llama a modelos

            aprobar(args.aprobar, cargar_corpus(), build_guardrails(CONFIG_ESCANEO))
        elif args.liberar:
            liberar(*args.liberar)
    except config.ConfigError as error:
        print(f"Error de configuración: {error}", file=sys.stderr)
        return 78
    except EscaneoIncompletoError as error:
        print(f"Escaneo incompleto, no se aprobó nada: {error}", file=sys.stderr)
        return 69
    aprobados = leer()
    actual = estado(cargar_corpus(), aprobados)
    print(json.dumps({s: {"estado": e, "cuarentena": aprobados.get(s, {}).get("cuarentena", [])}
                      for s, e in actual.items()}, ensure_ascii=False, indent=2))
    return 0 if set(actual.values()) == {"aprobado"} else 65


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    sys.exit(main())
