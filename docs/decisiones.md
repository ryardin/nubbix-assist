# Bitácora de decisiones — Nubbix Assist (PI_2)

Cada decisión lleva fecha, motivo y, cuando corresponde, la clase del M2 que la respalda. Las hipótesis y los criterios se escriben **antes** de ver resultados (L2, L4, L5; misma práctica que el PI_1).

---

## 2026-12-14 · Plan inicial

- Plan en `ESTRUCTURA.md`, armado a partir de la consigna (5 páginas guardadas en `CONSIGNA.md`, `EJEMPLOS.md`, `ENTREGABLES.md`, `EVALUACION.md` y `GUIA.md`) y del material de L1 a L5.
- Corpus descargado de la carpeta de Drive de Henry, **sin modificar**, en `data/corpus/`. Tiene 3 documentos con 6 secciones `##` cada uno, de 75 a 155 tokens por sección (estimado).
  - Consecuencia: la estrategia por sección da **18 chunks**. El mínimo de 20 de la consigna lo cumple la estrategia de tamaño fijo (~30).

## 2026-12-14 · Reutilización del PI_1

- Se reutilizan los tres componentes que nombra la consigna (cliente LLM, registro de métricas, estructura de evals), el núcleo del pipeline, la CLI, los prompts en YAML y el patrón del contrato. Detalle, motivos y evidencia en `docs/reutilizacion.md`.
- Regla: todo se **copia dentro del repo** (el repo tiene que ser autocontenido) y se vuelve a probar en PI_2.

## 2026-12-14 · Seguridad: se reutiliza frente a amenaza interna (corrige una propuesta anterior)

- **Propuesta descartada:** dejar afuera los guardrails del PI_1 porque "los usuarios son empleados internos y el M2 no los pide".
- **Motivo del cambio:** los empleados infieles son un problema real. Un asistente interno tiene sus propias amenazas, y un RAG suma una que el triage no tenía: el envenenamiento del corpus.
- **Decisión:** se cubren las 6 amenazas:
  - **A** · hacer que el asistente afirme una política falsa;
  - **B** · envenenar el corpus;
  - **C** · datos sensibles o credenciales en la pregunta;
  - **D** · logs leídos por otros empleados;
  - **E** · extraer el system prompt;
  - **F** · uso fuera de rol o contenido ofensivo.
- **Cómo:**
  - se reutiliza el paquete `src/guardrails/` sin cambiar su código, porque está desacoplado, con una política nueva en `config/guardrails.yaml`;
  - también se reutilizan `safe_log.py`, el canary y `run_adversarial.py`;
  - **uso nuevo:** escaneo de los chunks en la ingesta, con cuarentena (B).
- **Orden:** va **después** de los evals de calidad (fases 7 y 8). Es un agregado propio que la rúbrica del M2 no puntúa, y la guía pide no saltar a lo opcional antes de tener el flujo principal medido. Los evals de calidad corren con `--sin-guardrails`.
- **Si hay que recortar:** primero Prompt Guard, después el juez de salida, después el canary. Con lo que queda se siguen cubriendo las 6 amenazas.
- **Fuera de alcance:** control de acceso por documento. Todo el corpus es de acceso general.

## 2026-12-14 · Cierre de las decisiones abiertas

- **Embeddings:** OpenAI `text-embedding-3-small` (1536 dimensiones, coseno; L1). Se descartó el MiniLM local porque trunca a 128 tokens. Falta verificar el saldo de la key en la fase 0.
- **Estrategia `fijo`:** 100 tokens con overlap de 25, **provisorio**. Se confirma o ajusta con el diagnóstico de la fase 1 (L2).
- **Generador y juez:** generador Gemini con failover (Gemini → Groq → Anthropic), como en el PI_1. Juez Anthropic Haiku, de otro proveedor, para no juzgarse a sí mismo (L5).
- **Extra credit:** se hacen **los 3** que lista `EVALUACION.md`:
  - re-ranking con cross-encoder, con el delta de métricas contra el pipeline sin re-ranking y su costo en latencia;
  - query rewriting / multi-query para preguntas mal formuladas, con su efecto medido;
  - UI mínima en Streamlit con citas navegables (no se ve en el módulo: es investigación propia).
  - Todos van en la fase 9, cuando el flujo principal ya esté medido, y cada uno con su criterio escrito antes de medir.
- **Regla de L1 a L5 (aclaración del usuario):** el material de clase es la base, **no un límite**. Se puede sumar lo que no se vio en clase si mejora el RAG, siempre justificado con una fuente.

## 2026-12-14 · Embeddings: se cambia OpenAI por Voyage AI `voyage-4` (corrige la decisión anterior)

- **Qué pasó:** la prueba de acceso con la `OPENAI_API_KEY` del PI_1 devolvió `429 — You have no credits remaining`.
- **Opciones evaluadas:**
  - cargar saldo en OpenAI;
  - un modelo de embeddings de Anthropic: **no existe**. La documentación oficial dice *"Anthropic does not offer its own embedding model"* y recomienda Voyage AI (platform.claude.com/docs/en/build-with-claude/embeddings);
  - Voyage AI.
- **Decisión:** **Voyage AI `voyage-4`**, con 1024 dimensiones (el valor por defecto) y coseno.
- **Motivos:**
  - **200 millones de tokens gratis** (precios de MongoDB Atlas, consultados el 2026-12-14). El corpus tiene unos 2.200 tokens, así que el proyecto entero entra en el nivel gratuito;
  - es multilingüe, y el corpus está en español;
  - tiene 32K de contexto: no trunca como MiniLM;
  - distingue `input_type="query"` de `"document"`, lo que mejora el retrieval. Es una asimetría que conviene explicar en la defensa;
  - los vectores vienen normalizados, así que coseno y producto punto dan lo mismo (L1);
  - es el proveedor que recomienda Anthropic, y el juez del proyecto ya es Anthropic.
- **Consecuencias:**
  - hace falta una nueva variable, `VOYAGE_API_KEY` (cuenta de MongoDB Atlas → *AI Model APIs*). Va en `.env.example`;
  - `embeddings.py` tiene que recibir el `input_type` (`document` en la ingesta, `query` en la consulta). La interfaz única de L1 se mantiene;
  - `pricing.yaml`: `voyage-4` cuesta USD 0,06 por millón de tokens, después de los gratis;
  - **posible impacto en el extra credit:** Voyage tiene rerankers por API (`rerank-3` y `rerank-3-lite`, también con 200 millones de tokens gratis). Que se usen o no para el re-ranking se decide en la fase 9, después de revisar qué se vio en L4 sobre cross-encoders.
- **Fuera de clase:** Voyage no se vio en el módulo. Se justifica con la documentación de Anthropic, según la regla aclarada hoy: L1 a L5 son la base, no un límite.

## 2026-12-14 · Fase 0: repositorio

- `git init` con rama `main`.
- `.gitignore`: credenciales, venv, `data/chroma/` (el índice se reconstruye con un comando) y `pruebas/`, como en el PI_1. También queda afuera la copia de la consigna de Henry y las notas de sesión.
  - Diferencia con el PI_1: **`ESTRUCTURA.md` sí se versiona**, porque `docs/` lo cita como el plan.
- **`.gitattributes` con `eol=lf`.** Git en Windows (`core.autocrlf=true`) iba a convertir el corpus a CRLF. Con eso, el hash de cada documento (fase 1) y los conteos de tokens cambiarían según la máquina donde se clone.
- SHA-256 del corpus tal como se descargó (LF), para verificar que nunca se modifique:
  - `finance_processes.md` `b8d558ce…f90ae99`
  - `hr_policies.md` `1233f348…f78ee`
  - `it_manual.md` `65f92df2…bf2777`

## 2026-12-14 · Fase 0: dependencias

- venv con Python 3.13.15.
  - `requirements.txt` con versiones fijas: las del PI_1 para lo reutilizado, más `voyageai==0.6.1`.
  - Cada fase agrega lo suyo: `chromadb` entra en la fase 1.
- **Se usa el SDK `voyageai` y no HTTP directo**, aunque trae dependencias pesadas (`tokenizers`, `langchain-text-splitters`; el venv pesa unos 237 MB). Motivo: `count_tokens()` usa el **tokenizer de voyage-4**, y así los chunks se pueden medir en los tokens del modelo que los embeddea (L2, "Medir en tokens, no en palabras"). Si en la fase 1 se elige este tokenizer, `tiktoken` deja de hacer falta.
- **Medición real del corpus** con el tokenizer de voyage-4:

| Documento | Tokens | Tokens por sección `##` (mín. y máx.) |
|---|---|---|
| `finance_processes.md` | 731 | 77–144 |
| `hr_policies.md` | 752 | 77–161 |
| `it_manual.md` | 708 | 95–139 |
| **Total** | **2.191** | 77–161 |

- Coincide con la estimación del plan (unos 2.200 tokens, de 75 a 155 por sección).

## 2026-12-14 · Fase 0: cierre

- Reutilizados y probados desde PI_2:
  - `providers/` (commit `b3ba45e`);
  - `config.py` (`b3ba45e`);
  - `safe_log.py`, `metrics.py` y `pricing.yaml` (`a5b180c`).
  - La evidencia de cada uno está en `docs/reutilizacion.md`.
- El `.env` de PI_2 reutiliza las keys de LLM y de OpenAI del PI_1, pero con una **sal nueva** (`GUARD_HASH_SALT`): con la misma sal, un hash filtrado de un proyecto se podría cruzar con los logs del otro.
- **`metrics.build_record()` se posterga a la fase 2.** Depende de cómo sea el resultado del pipeline (latencia por etapa, chunks citados); escribirlo ahora sería inventar esa forma.
- **Hallazgos que pasan a la fase 2:**
  1. En la prueba de tool calling, **Gemini puso el chunk en `chunks_used`, pero no lo citó en el texto**; Groq y Anthropic sí. El prompt tiene que pedir la cita en línea, y la validación de citas tiene que atajar la respuesta que no la tenga.
  2. La consola de Windows usa cp1252 y no imprime algunos caracteres Unicode. El `main.py` del PI_1 ya lo resuelve con `stream.reconfigure(encoding="utf-8")`, y viene incluido al reutilizarlo.
  3. Los `max_tokens` por proveedor se midieron en el PI_1 con un JSON corto. Con respuestas que llevan citas hay que volver a medirlos en la primera consulta real.

## 2026-12-14 · Fase 1: tokenizer de voyage-4 (corrige el plan)

- **Decisión (con el OK del usuario):** los chunks se miden con el **tokenizer de voyage-4** (`voyageai.Client.tokenize`), no con `tiktoken` (`cl100k_base`), que es lo que decía el plan.
- **Motivo:** L2 ("Medir en tokens, no en palabras") pide que el tokenizer sea *el del modelo de embeddings*, porque es la unidad con la que ese modelo limita la entrada y cobra. `cl100k_base` es el tokenizer de OpenAI.
- Además, `tokenize()` corre localmente (sin llamar a la API) y devuelve **offsets en caracteres**. Eso permite aplicar el patrón de `chunk_fijo` de L2: cortar el texto original, no decodificar tokens sueltos.
- Una dependencia menos: `tiktoken` no se instala.
- Dependencia nueva: `chromadb==1.5.9`.

## 2026-12-14 · Fase 1: hipótesis del diagnóstico (escrita ANTES de correrlo)

- **Unidad de información:** en este corpus cada regla o ítem de lista ocupa **una línea**. Una regla está "partida" si **ningún chunk la contiene completa**.
- **Hipótesis:**
  - `seccion` da **18 chunks** y **0 reglas partidas**, porque ninguna sección supera el tope de 350 tokens;
  - `fijo` 100/25 da **unos 30 chunks** y **algunas reglas partidas**: las de más de 25 tokens que caigan en un borde de ventana. Además, sus chunks mezclan el final de una sección con el principio de la siguiente.
- **Criterio para confirmar 100/25** (las reglas partidas en `fijo` son lo que se quiere medir, no un motivo para cambiarlo). Se cambia el tamaño solo si:
  - (a) salen **menos de 20 chunks** (no cumpliría la consigna), o
  - (b) las ventanas **casi coinciden con las secciones**: la mayoría toca una sola sección. En ese caso las dos estrategias no se distinguirían.

## 2026-12-14 · Fase 1: resultado del diagnóstico → se confirma `fijo` 100/25

`python -m ingest.diagnostico` (sin embeddings). Corpus: 3 documentos, 18 secciones, 59 reglas (líneas), 2.191 tokens de voyage-4.

| Estrategia | Chunks | Tokens mín./mediana/máx. | Tokens totales | Tocan >1 sección | Reglas partidas |
|---|---|---|---|---|---|
| `fijo-100-25` | 30 | 33 / 100 / 100 | 2.866 | 21 de 30 | **4 de 59** |
| `seccion-350` | 18 | 89 / 133 / 173 | 2.375 | 0 de 18 | **0 de 59** |

- **Contra la hipótesis:** se cumple tal cual.
  - `seccion` da 18 chunks y no parte ninguna regla.
  - `fijo` da 30 chunks y parte 4 reglas, todas más largas que el overlap (37, 44, 48 y 57 tokens).
  - Las partidas: cobro de haberes, rendición del crédito de capacitación, estipendio de Home Office y tiempo de resolución de accesos. Son candidatas para el golden dataset.
- **Contra el criterio:**
  - (a) 30 ≥ 20 ✅;
  - (b) 21 de 30 ventanas tocan más de una sección, así que no coinciden con las secciones ✅.
  - **Se confirma 100/25.**
- **Lectura a ojo:**
  - `fijo` corta palabras ("*encias especiales*", "*endio mensual*");
  - separa el monto del estipendio ("$45,000 ARS", chunk 02) de cómo se cobra ("se liquida… en el recibo", chunk 03);
  - mezcla el final de una sección con el principio de la siguiente.
  - Los chunks de `seccion` se entienden solos gracias a la ruta de headers.
- **Costo de contexto:** `fijo` embeddea un 31% más de tokens que el corpus (2.866 contra 2.191) por el overlap. `seccion`, un 8% más (2.375) por la ruta de headers.
- **IDs:** `hr_policies.md::seccion::00` (como en el contrato) y `hr_policies.md::fijo-100-25::00`. La configuración completa queda en el metadato `strategy_id` (`seccion-350`, `fijo-100-25`).

**Corrección a la fase 0:** se dijo que con CRLF "el hash cambiaría según la máquina". `loader.py` lee con `read_text()`, que convierte CRLF en `\n`, así que el hash del texto es el mismo igual. El `.gitattributes` se mantiene: deja los archivos idénticos byte a byte para verificarlos con `sha256sum`, y evita que un editor mezcle finales de línea.

## 2026-12-14 · Fase 1: índice en Chroma — cierre

- `python -m ingest.ingest --strategy all`:

| Colección | Chunks | Tokens facturados | Costo de lista | Latencia |
|---|---|---|---|---|
| `nubbix_fijo_100_25` | 30 | 2.854 | USD 0,00017 | 3,1 s |
| `nubbix_seccion_350` | 18 | 2.357 | USD 0,00014 | 1,1 s |

- Los hashes de los documentos en el índice coinciden con los SHA-256 del corpus anotados en la fase 0: el corpus está intacto.
- **Nombres de colección:** `nubbix_` + `strategy_id` (`nubbix_seccion_350` y no `nubbix_seccion`, como decía el plan), para que una configuración distinta nunca caiga en la misma colección (L2).
- **Verificación del índice (L3, "Lo que la base no sabe"):** cada colección guarda proveedor, modelo, dimensión y `strategy_id`. `vector_store.abrir()` rechaza el índice si no coinciden con `config`. Probado: con la dimensión cambiada a 512 se rechaza con un mensaje claro. Un índice inexistente sugiere el comando de ingesta.
- **Telemetría de Chroma apagada** (`anonymized_telemetry=False`): el índice tiene documentación interna.
- **Reproducibilidad:** al re-chunkear se obtienen exactamente los mismos IDs que hay en el índice, en las dos estrategias.
- **Tokens facturados contra tokens locales:** Voyage facturó 2.854 tokens y el tokenizer local cuenta 2.866 en `fijo`. Hay una diferencia menor al 1%. Para el costo se usa el valor facturado (`total_tokens` de la API).
- **Primer uso del tokenizer:** el SDK descarga el tokenizer de voyage-4 desde HuggingFace y lo guarda en caché. Va al README como requisito de red de la primera corrida.
- **Observación con 3 preguntas (no es una conclusión):** con "¿Qué pasa si cargo la rendición el día 27?", `seccion` pone "Cobro de Haberes" (0,255) por encima de "Reintegro de Gastos" (0,240), que es el correcto. La búsqueda vectorial anda floja con fechas y números: motiva la híbrida (fase 3) y entra al golden dataset. "Robo de notebook en un viaje" (cruza IT ↔ Finance) no trae la parte de Finance en el top 3 en ninguna estrategia.

## 2026-12-14 · Fase 2: diseño de la consulta mínima (escrito antes de implementar)

- **Flujo:** pregunta → validación (vacía o larga: no se llama a nada) → embedding de la pregunta (`input_type="query"`) → top-k en Chroma → prompt con los chunks delimitados → LLM con failover y reintentos de validación (el núcleo del PI_1) → validación de citas → contrato → métrica.
- **Validación de citas determinista (L5, "Chequeos deterministas")**, como un error de validación más dentro del loop del PI_1:
  1. una respuesta que no se abstiene tiene que tener **al menos una cita en línea** `[chunk_id]`. Esto ataja lo que hizo Gemini en la fase 0;
  2. cada cita tiene que ser **uno de los chunks recuperados**;
  3. `chunks_used` tiene que coincidir con las citas del texto;
  4. la abstención es **exactamente la frase fija**, sin citas y con `chunks_used` vacío.
  - Si falla, se reintenta con un mensaje de corrección que **no repite texto del modelo**: no se nombran los IDs inventados, solo se dice cuántos son. Es el mismo principio que `validation_feedback` del PI_1.
- **`chunks_related` sale de las citas del texto**, no de todo el top-k: la consigna pide "los chunks usados para responder".
- **La frase de abstención vive en el YAML del prompt** (`abstention:`), y la usan tanto el prompt como el detector: una sola fuente de verdad.
- **Los chunks y la pregunta van en el mensaje de usuario, delimitados** (`<chunk id="…">` y `<pregunta>`), y se sanitizan con el `sanitize_ticket` del PI_1 generalizado a esas dos etiquetas. Un chunk envenenado que trajera `</chunk>` no puede romper la estructura del prompt (amenaza B).
- **El canary va desde ya** (es parte del núcleo del pipeline del PI_1). **`guard=None`**: los hooks de `check_input` y `check_output` quedan en el pipeline, pero se prueban en la fase 7.
- **Amenaza D en las métricas:** `metrics.jsonl` guarda **cuántos** chunks se recuperaron y se citaron, **no sus IDs**. Un ID como `hr_policies.md::seccion::02` revela el tema ("Licencias por Enfermedad") aunque la pregunta esté hasheada. Los evals guardan los IDs en sus propios resultados, que no tienen preguntas reales de empleados.
- **Estrategia por defecto de la CLI:** `seccion`, **provisoria**. La elección final se hace con los evals de la fase 5.
- **Errores de embeddings:** una key de Voyage rechazada se reporta como `CredencialesInvalidasError` (salida 78). Cualquier otro error de Voyage, como `ServicioNoDisponibleError` (salida 69). Un índice inexistente o incompatible es un error de configuración (salida 78), con el comando para construirlo.

## 2026-12-14 · Fase 2: límite de Voyage sin medio de pago → caché de embeddings (con el OK del usuario)

- **Hallazgo:** sin un medio de pago cargado, Voyage limita la cuenta a **3 requests y 10K tokens por minuto**. Los 200M de tokens gratis siguen valiendo con tarjeta. En la prueba por proveedor, las consultas 3 a 12 dieron rate limit. El pipeline lo tradujo bien a `ServicioNoDisponibleError` (salida 69) y no llamó a ningún LLM.
- **Decisión del usuario:** **no cargar tarjeta.** Se usa una caché de embeddings de preguntas.
- **Diseño** (`src/embeddings.py`, `embeddear_con_cache`):
  - las preguntas que faltan se embeddean **en un solo lote**: una request para todo el golden dataset;
  - el mismo vector sirve para las dos estrategias, los modos y los proveedores, porque es el mismo modelo;
  - L5 recomienda cachear en los evals.
- **Amenaza D en la caché:**
  - (1) se activa **solo a pedido** (`usar_cache=True`, en evals y pruebas). **La CLI nunca la usa**: una pregunta real de un empleado no queda en disco;
  - (2) la clave es un **HMAC con la sal** de `GUARD_HASH_SALT` sobre modelo, dimensión, `input_type` y texto. Nunca se guarda el texto. Verificado: el archivo no contiene ninguna de las preguntas;
  - (3) `data/cache/` está en `.gitignore`.
- **Costo para la CLI:** como máximo 3 consultas por minuto. Pasado ese límite responde con la salida 69 ("reintentar más tarde"), que es el comportamiento correcto de un servicio con cuota.

## 2026-12-14 · Fase 2: consulta mínima — resultados y cierre

- **Prueba por proveedor** (`pruebas/demo_pipeline.py`, 4 casos × 3 proveedores, sin failover y con caché):
  - **12 de 12 válidas en el primer intento**: 0 reintentos de validación y 0 citas inventadas.
  - Los 3 proveedores **se abstienen con la frase exacta** en la pregunta fuera de base ("¿guardería?").
  - El hallazgo de la fase 0 (Gemini no citaba dentro del texto) **no se repitió**: con las reglas de citas del prompt, Gemini cita en línea en los 4 casos. La validación de citas igual lo ataja si vuelve a pasar (probado offline: 8 casos en `pruebas/demo_citas.py`).
  - "Robo de notebook en un viaje" (cruza IT ↔ Finance): los 3 responden con IT §Equipos e IT §Soporte. Esta última ya menciona "gestionar el reintegro con Finance", pero ninguno trae el chunk de Finance. Va al golden dataset como caso de recall.
  - Latencia de generación: Gemini 2,2–6,6 s, Groq 0,8–1,4 s, Anthropic 0,8–1,7 s.
  - Tokens: Anthropic usa unos 2.700 de entrada contra 1.400 de Gemini y 1.650 de Groq, por el tokenizer y el schema de la tool.
- **`max_tokens` (hallazgo 3 de la fase 0):** la salida más larga fue de 295 tokens (Anthropic) y la de Groq, de 172. Entran con margen en 2048 y 512: **no se cambian**.
- **Primera consulta real** en `data/metrics.jsonl` (se commitea como evidencia):
  - "¿Qué aprobaciones necesito para comprar una licencia de software de USD 1500?" → Manager + VP, con la cita correcta;
  - 3,8 s en total (**0,7 s de retrieval y 3,1 s de generación**);
  - 1.443 tokens de generación y 21 de embedding; USD 0,0006 de lista.
  - La línea no tiene texto ni IDs de chunks.
- **Las pruebas no ensucian las métricas reales:** van a `pruebas/metrics_prueba.jsonl` con `NUBBIX_METRICS_FILE`.
- **Errores de la CLI probados:**
  - pregunta vacía o de más de 2000 caracteres → 65;
  - `--top-k 0` → 78;
  - sal corta → 78, antes de gastar nada;
  - Voyage con rate limit → 69;
  - 503 de Gemini → reintento con backoff y la consulta sale bien.
- **Logs:** se silencian `httpx2` (la copia de httpx del SDK de Gemini) y `google_genai`, que llenaban `-v` con cada request.

## Pendientes de decisión

- Ninguno abierto.

## 2026-12-14 · Acceso a Voyage verificado

- Llamada HTTP a `ai.mongodb.com/v1/embeddings` con la `VOYAGE_API_KEY` del `.env`, en el Free Tier y sin tarjeta.
- Resultado: `voyage-4` devolvió 1024 dimensiones y vectores de norma 1.0.
- Prueba semántica: el documento sobre la licencia por mudanza contra una pregunta parafraseada dio coseno 0,53. Es una sola muestra: no se saca ninguna conclusión de calidad.
- Consumo: 15 y 11 tokens, con latencias de 0,46 s y 0,69 s.
