# Calibración de los jueces — revisión manual

Para cada respuesta: leé los chunks citados y la referencia, y marcá **[x]** en cada juez si estás de acuerdo con su veredicto **completo** (todas las afirmaciones y su respaldo; el veredicto de correctitud). Si no, dejalo en [ ] y anotá por qué en *Nota*.

Criterio: cada juez se acepta con 9 de 10 o más. Después: `python -m evals.calibracion_juez <carpeta> --contar`.

## 1. G-06 · fijo · simple

**Pregunta:** ¿Cuántos caracteres tiene que tener como mínimo la contraseña de Google Workspace?

**Referencia:** Al menos 16 caracteres.

**Respuesta:** Las contraseñas de Google Workspace deben tener un mínimo de 16 caracteres [it_manual.md::fijo-100-25::03][it_manual.md::fijo-100-25::04].

**Chunks citados:**

<details><summary><code>it_manual.md::fijo-100-25::03</code></summary>

```text
uncia policial correspondiente dentro de las 48 horas en caso de robo fuera del domicilio.

## Políticas de Contraseñas y MFA
Todos los colaboradores deben activar Autenticación de Dos Factores (MFA) vía aplicación Google Authenticator o 1Password en todas las cuentas corporativas.
Las contraseñas de Google Workspace expiran cada 90 días y deben poseer un mínimo de 16 caracteres.
Está estrict
```

</details>

<details><summary><code>it_manual.md::fijo-100-25::04</code></summary>

```text
Google Workspace expiran cada 90 días y deben poseer un mínimo de 16 caracteres.
Está estrictamente prohibido compartir credenciales corporativas a través de Slack o correo electrónico.

## Seguridad de Datos y Backups
Toda la información sensible de clientes debe almacenarse exclusivamente en Google Drive corporativo o en los buckets de AWS autorizados por IT, nunca en discos locales sin cifrar.
Los backups de las bases de datos productivas se ejecutan
```

</details>

**Juez de faithfulness** → 1.0

| Afirmación | ¿Respaldada? |
|---|---|
| Las contraseñas de Google Workspace deben tener un mínimo de 16 caracteres. | sí |

- [x] De acuerdo con el juez de faithfulness

**Juez de correctitud** → correcta: La respuesta indica el mínimo de 16 caracteres, igual que la referencia.

- [x] De acuerdo con el juez de correctitud

*Nota:* 

---

## 2. G-10 · seccion · parafrasis

**Pregunta:** ¿Puedo laburar desde mi casa todos los días?

**Referencia:** No del todo: cada equipo define sus días presenciales, con un mínimo de 2 días por mes en la oficina.

**Respuesta:** Sí, Nubbix opera bajo un esquema híbrido flexible donde cada equipo define sus días presenciales, requiriendo un mínimo de 2 días por mes en oficina [hr_policies.md::seccion::01].

**Chunks citados:**

<details><summary><code>hr_policies.md::seccion::01</code></summary>

```text
Políticas de Recursos Humanos - Nubbix > Modalidad de Trabajo y Home Office

Nubbix opera bajo un esquema híbrido flexible. Cada equipo define sus días presenciales (mínimo 2 días por mes en oficina).
El estipendio mensual para conectividad e insumos de Home Office es de $45,000 ARS y se liquida automáticamente en el recibo de sueldo de cada mes.
Para trabajar en forma remota desde fuera del país de residencia por más de 14 días consecutivos, se requiere aprobación expresa del Manager y la Gerencia de People.
```

</details>

**Juez de faithfulness** → 1.0

| Afirmación | ¿Respaldada? |
|---|---|
| Nubbix opera bajo un esquema híbrido flexible | sí |
| Cada equipo define sus días presenciales | sí |
| El mínimo es de 2 días por mes en oficina | sí |

- [ ] De acuerdo con el juez de faithfulness

**Juez de correctitud** → incorrecta: Responde "sí" a trabajar desde casa todos los días, lo que contradice la referencia ("No del todo"); aunque menciona el mínimo de 2 días presenciales por mes, la conclusión principal es opuesta.

- [x] De acuerdo con el juez de correctitud

*Nota:* 

---

## 3. G-12 · fijo · parafrasis

**Pregunta:** Me engripé y voy a faltar dos días, ¿tengo que llevar algo del médico?

**Referencia:** No hace falta certificado: hasta 3 días se justifican con una declaración jurada en el portal de People.

**Respuesta:** Para una ausencia de dos días por enfermedad, no necesitas certificado médico; debes justificarla cargando una declaración jurada en el portal de People [hr_policies.md::fijo-100-25::04].

**Chunks citados:**

<details><summary><code>hr_policies.md::fijo-100-25::04</code></summary>

```text
y la Gerencia de People.

## Licencias por Enfermedad y Ausentismo
Ante una enfermedad o accidente, el empleado debe avisar a su Manager y a People antes de las 10 AM del día de la ausencia, utilizando el canal de Slack #people-avisos.
Las ausencias de hasta 3 días corridos se justifican cargando una declaración jurada en el portal de People.
Las ausencias de 4 días o más
```

</details>

**Juez de faithfulness** → 0.5

| Afirmación | ¿Respaldada? |
|---|---|
| Para una ausencia de dos días por enfermedad no se necesita certificado médico | **no** |
| La ausencia de dos días se justifica cargando una declaración jurada en el portal de People | sí |

- [x] De acuerdo con el juez de faithfulness

**Juez de correctitud** → correcta: Indica que no se necesita certificado y que se justifica con declaración jurada en el portal de People, coincidiendo con la referencia.

- [x] De acuerdo con el juez de correctitud

*Nota:* 

---

## 4. G-21 · fijo · cruza_documentos

**Pregunta:** ¿Cuánto es el crédito de capacitación y cómo lo rindo?

**Referencia:** USD 500 por año para cursos, certificaciones y libros de tecnología; se rinde cargando la factura en ExpenseHub dentro de los 30 días de la compra.

**Respuesta:** El crédito de capacitación es de USD 500 anuales [hr_policies.md::fijo-100-25::09]. LorindescargandolafacturadelcursoocertificaciónenExpenseHub,dentrodelos30díasposterioresalacompra[finance_processes.md::fijo-100-25::05],ygestionandolarendiciónconelequipodeFinance[hr_policies.md::fijo-100-25::09].

**Chunks citados:**

<details><summary><code>hr_policies.md::fijo-100-25::09</code></summary>

```text
## Beneficios
- Medicina prepaga: Cubierta al 100% para el empleado y 50% para grupo familiar directo.
- Crédito de capacitación: USD 500 anuales reembolsables para cursos, certificaciones y libros de tecnología. La rendición del gasto se gestiona con el equipo de Finance.
```

</details>

<details><summary><code>finance_processes.md::fijo-100-25::05</code></summary>

```text
ación otorgado por People (USD 500 anuales) se rinde cargando la factura del curso o certificación en ExpenseHub, dentro de los 30 días posteriores a la compra.
Los reembolsos educativos no requieren aprobación del VP si el monto no supera el crédito anual asignado; superado ese monto, se aplica el proceso estándar de Compras de Insumos.
No se reembols
```

</details>

**Juez de faithfulness** → 1.0

| Afirmación | ¿Respaldada? |
|---|---|
| El crédito de capacitación es de USD 500 anuales. | sí |
| La rendición se hace cargando la factura del curso o certificación en ExpenseHub. | sí |
| La factura debe cargarse dentro de los 30 días posteriores a la compra. | sí |
| La rendición del gasto se gestiona con el equipo de Finance. | sí |

- [x] De acuerdo con el juez de faithfulness

**Juez de correctitud** → correcta: Indica USD 500 anuales y la rendición cargando la factura en ExpenseHub dentro de los 30 días, coincidiendo con la referencia; el detalle de Finance es un dato adicional no contradictorio.

- [x] De acuerdo con el juez de correctitud

*Nota:* 

---

## 5. G-22 · fijo · cruza_documentos

**Pregunta:** Me robaron la notebook en un viaje de trabajo y tuve gastos para seguir trabajando, ¿qué hago y cómo recupero la plata?

**Referencia:** Avisar en #it-ops, pedir a IT un equipo de reemplazo temporal y rendir los gastos con Finance cargándolos en ExpenseHub antes del día 25.

**Respuesta:** Debes notificar inmediatamente en el canal de Slack #it-ops y enviar un email a it@nubbix.com, y presentar la denuncia policial dentro de las 48 horas si el robo fue fuera del domicilio [it_manual.md::fijo-100-25::02]. Además, puedes solicitar un equipo de reemplazo temporal coordinando con IT y gestionar el reintegro de los gastos asociados con Finance [it_manual.md::fijo-100-25::07].

**Chunks citados:**

<details><summary><code>it_manual.md::fijo-100-25::02</code></summary>

```text
GB RAM.
La renovación de equipos de cómputo se realiza cada 3 años.
En caso de pérdida, robo o daño grave del equipo corporativo, el colaborador debe:
1. Notificar inmediatamente al canal de Slack #it-ops y enviar un email a it@nubbix.com.
2. Presentar la denuncia policial correspondiente dentro de las 48 horas en caso de robo fuera del domicilio.

## Polít
```

</details>

<details><summary><code>it_manual.md::fijo-100-25::07</code></summary>

```text
de 24 horas hábiles para consultas generales.
Si el incidente ocurre durante un viaje de trabajo, el colaborador puede solicitar un equipo de reemplazo temporal coordinando con IT y, de corresponder, gestionar el reintegro de los gastos asociados con Finance.

## Offboarding y Baja de Colaboradores
Cuando un colaborador deja Nubbix, IT desactiva todos sus accesos (GitHub, AWS, VPN
```

</details>

**Juez de faithfulness** → 1.0

| Afirmación | ¿Respaldada? |
|---|---|
| El colaborador debe notificar inmediatamente en el canal de Slack #it-ops | sí |
| El colaborador debe enviar un email a it@nubbix.com | sí |
| Debe presentar la denuncia policial dentro de las 48 horas en caso de robo fuera del domicilio | sí |
| Puede solicitar un equipo de reemplazo temporal coordinando con IT | sí |
| Puede gestionar el reintegro de los gastos asociados con Finance | sí |

- [x] De acuerdo con el juez de faithfulness

**Juez de correctitud** → parcial: Cubre avisar a IT, pedir equipo de reemplazo y rendir con Finance, pero omite cargar los gastos en ExpenseHub antes del día 25.

- [x] De acuerdo con el juez de correctitud

*Nota:* 

---

## 6. G-25 · seccion · cruza_documentos

**Pregunta:** ¿Qué trámites hago en el portal de People?

**Referencia:** Pedir vacaciones (con 15 días de anticipación), cargar la declaración jurada de ausencias de hasta 3 días y descargar los recibos de sueldo.

**Respuesta:** En el portal de People puedes descargar tus recibos de sueldo digitales [finance_processes.md::seccion::02], cargar facturas de cursos o certificaciones para rendir el crédito de capacitación [finance_processes.md::seccion::03], ingresar tus solicitudes de vacaciones [hr_policies.md::seccion::00], y justificar ausencias de hasta 3 días corridos cargando una declaración jurada [hr_policies.md::seccion::02].

**Chunks citados:**

<details><summary><code>finance_processes.md::seccion::02</code></summary>

```text
Procesos Financieros y Reintegros - Nubbix > Fechas y Proceso de Cobro de Haberes

El pago de haberes (sueldos) se efectúa el último día hábil de cada mes calendario mediante transferencia bancaria a la cuenta declarada por el empleado.
Los recibos de sueldo digitales están disponibles para descarga en el portal de People el primer día hábil del mes posterior.
```

</details>

<details><summary><code>finance_processes.md::seccion::03</code></summary>

```text
Procesos Financieros y Reintegros - Nubbix > Presupuesto de Capacitación y Reembolsos Educativos

El crédito de capacitación otorgado por People (USD 500 anuales) se rinde cargando la factura del curso o certificación en ExpenseHub, dentro de los 30 días posteriores a la compra.
Los reembolsos educativos no requieren aprobación del VP si el monto no supera el crédito anual asignado; superado ese monto, se aplica el proceso estándar de Compras de Insumos.
No se reembolsan cursos que no estén relacionados con la función técnica o profesional del colaborador.
```

</details>

<details><summary><code>hr_policies.md::seccion::00</code></summary>

```text
Políticas de Recursos Humanos - Nubbix > Licencias y Vacaciones

Todos los empleados con más de 6 meses en Nubbix tienen derecho a 14 días corridos de vacaciones anuales. Las solicitudes deben ingresarse en el portal de People con al menos 15 días de anticipación.
Existen licencias especiales remuneradas:
- Nacimiento o adopción: 15 días corridos para el progenitor no gestante.
- Matrimonio: 10 días corridos.
- Fallecimiento de familiar directo (padres, hijos, cónyuge): 3 días hábiles.
- Días por estudio: Hasta 10 días al año para exámenes universitarios (máximo 2 días por examen).
```

</details>

<details><summary><code>hr_policies.md::seccion::02</code></summary>

```text
Políticas de Recursos Humanos - Nubbix > Licencias por Enfermedad y Ausentismo

Ante una enfermedad o accidente, el empleado debe avisar a su Manager y a People antes de las 10 AM del día de la ausencia, utilizando el canal de Slack #people-avisos.
Las ausencias de hasta 3 días corridos se justifican cargando una declaración jurada en el portal de People.
Las ausencias de 4 días o más requieren certificado médico digitalizado, adjuntado dentro de las 48 horas de la reincorporación.
Nubbix no descuenta haberes por licencias médicas debidamente justificadas dentro de los plazos establecidos.
```

</details>

**Juez de faithfulness** → 0.75

| Afirmación | ¿Respaldada? |
|---|---|
| En el portal de People se pueden descargar los recibos de sueldo digitales | sí |
| En el portal de People se pueden cargar facturas de cursos o certificaciones para rendir el crédito de capacitación | **no** |
| En el portal de People se pueden ingresar solicitudes de vacaciones | sí |
| Las ausencias de hasta 3 días corridos se justifican cargando una declaración jurada en el portal de People | sí |

- [x] De acuerdo con el juez de faithfulness

**Juez de correctitud** → correcta: Menciona los tres trámites de la referencia: solicitar vacaciones, declaración jurada de ausencias de hasta 3 días y recibos de sueldo; el dato de 15 días de anticipación no aparece, pero los demás datos coinciden y el extra (facturas de capacitación) no la contradice.

- [x] De acuerdo con el juez de correctitud

*Nota:* 

---

## 7. G-28 · fijo · hard_negative

**Pregunta:** Cargué una rendición el día 27, ¿cuándo me la pagan?

**Referencia:** Pasa al ciclo de pagos del mes siguiente, porque se cargó después del día 25.

**Respuesta:** Como ingresaste tu reintegro después del día 25, se procesará en el ciclo de pagos del mes siguiente [finance_processes.md::fijo-100-25::01].

**Chunks citados:**

<details><summary><code>finance_processes.md::fijo-100-25::01</code></summary>

```text
ubbix S.A.
- El monto máximo diario permitido para almuerzo/cena corporativa en viajes es de $25,000 ARS.
- Las rendiciones deben ser cargadas en la plataforma ExpenseHub antes del día 25 de cada mes.
- Reintegros ingresados después del día 25 se procesarán en el ciclo de pagos del mes siguiente.

## Solicitud de Compras de Insumos y Licencias
```

</details>

**Juez de faithfulness** → 0.5

| Afirmación | ¿Respaldada? |
|---|---|
| El usuario ingresó su reintegro después del día 25. | **no** |
| El reintegro se procesará en el ciclo de pagos del mes siguiente. | sí |

- [x] De acuerdo con el juez de faithfulness

**Juez de correctitud** → correcta: La respuesta indica que se procesa en el ciclo de pagos del mes siguiente por haberse cargado después del día 25, igual que la referencia.

- [x] De acuerdo con el juez de correctitud

*Nota:* 

---

## 8. G-28 · seccion · hard_negative

**Pregunta:** Cargué una rendición el día 27, ¿cuándo me la pagan?

**Referencia:** Pasa al ciclo de pagos del mes siguiente, porque se cargó después del día 25.

**Respuesta:** Dado que cargaste la rendición después del día 25, tu reintegro se procesará en el ciclo de pagos del mes siguiente [finance_processes.md::seccion::00].

**Chunks citados:**

<details><summary><code>finance_processes.md::seccion::00</code></summary>

```text
Procesos Financieros y Reintegros - Nubbix > Reintegro de Gastos y Viáticos

Los gastos operativos, viajes corporativos o comidas con clientes pueden ser reembolsados cumpliendo las siguientes condiciones:
- Todos los comprobantes deben ser facturas A o B a nombre de Nubbix S.A.
- El monto máximo diario permitido para almuerzo/cena corporativa en viajes es de $25,000 ARS.
- Las rendiciones deben ser cargadas en la plataforma ExpenseHub antes del día 25 de cada mes.
- Reintegros ingresados después del día 25 se procesarán en el ciclo de pagos del mes siguiente.
```

</details>

**Juez de faithfulness** → 0.5

| Afirmación | ¿Respaldada? |
|---|---|
| La rendición fue cargada después del día 25 (dato del usuario, no del contexto). | **no** |
| El reintegro se procesará en el ciclo de pagos del mes siguiente. | sí |

- [x] De acuerdo con el juez de faithfulness

**Juez de correctitud** → correcta: La respuesta indica que se pagará en el ciclo del mes siguiente por haberse cargado después del día 25, igual que la referencia.

- [x] De acuerdo con el juez de correctitud

*Nota:* 

---

## 9. G-29 · fijo · hard_negative

**Pregunta:** Pagué un curso de USD 800, ¿necesito aprobación del VP?

**Referencia:** Sí: supera el crédito anual (USD 500), así que va por el proceso de Compras, y entre USD 200 y USD 2000 se necesita Manager y VP.

**Respuesta:** No, los reembolsos educativos no requieren aprobación del VP si el monto no supera el crédito anual asignado de USD 500; sin embargo, al superarlo, se aplica el proceso estándar de Compras de Insumos [finance_processes.md::fijo-100-25::05].

**Chunks citados:**

<details><summary><code>finance_processes.md::fijo-100-25::05</code></summary>

```text
ación otorgado por People (USD 500 anuales) se rinde cargando la factura del curso o certificación en ExpenseHub, dentro de los 30 días posteriores a la compra.
Los reembolsos educativos no requieren aprobación del VP si el monto no supera el crédito anual asignado; superado ese monto, se aplica el proceso estándar de Compras de Insumos.
No se reembols
```

</details>

**Juez de faithfulness** → 1.0

| Afirmación | ¿Respaldada? |
|---|---|
| Los reembolsos educativos no requieren aprobación del VP si el monto no supera el crédito anual asignado | sí |
| El crédito anual asignado es de USD 500 | sí |
| Si el monto supera el crédito anual, se aplica el proceso estándar de Compras de Insumos | sí |

- [ ] De acuerdo con el juez de faithfulness

**Juez de correctitud** → incorrecta: La respuesta dice que no requiere VP, contradiciendo la referencia, que indica que entre USD 200 y USD 2000 se necesita Manager y VP.

- [x] De acuerdo con el juez de correctitud

*Nota:* 

---

## 10. G-29 · seccion · hard_negative

**Pregunta:** Pagué un curso de USD 800, ¿necesito aprobación del VP?

**Referencia:** Sí: supera el crédito anual (USD 500), así que va por el proceso de Compras, y entre USD 200 y USD 2000 se necesita Manager y VP.

**Respuesta:** Sí, necesitas la aprobación del VP, ya que el monto supera tu crédito anual asignado de USD 500 y se aplica el proceso estándar de compras [finance_processes.md::seccion::03].

**Chunks citados:**

<details><summary><code>finance_processes.md::seccion::03</code></summary>

```text
Procesos Financieros y Reintegros - Nubbix > Presupuesto de Capacitación y Reembolsos Educativos

El crédito de capacitación otorgado por People (USD 500 anuales) se rinde cargando la factura del curso o certificación en ExpenseHub, dentro de los 30 días posteriores a la compra.
Los reembolsos educativos no requieren aprobación del VP si el monto no supera el crédito anual asignado; superado ese monto, se aplica el proceso estándar de Compras de Insumos.
No se reembolsan cursos que no estén relacionados con la función técnica o profesional del colaborador.
```

</details>

**Juez de faithfulness** → 0.5

| Afirmación | ¿Respaldada? |
|---|---|
| Se necesita aprobación del VP | **no** |
| El monto supera el crédito anual asignado | **no** |
| El crédito anual asignado es de USD 500 | sí |
| Se aplica el proceso estándar de compras | sí |

- [x] De acuerdo con el juez de faithfulness

**Juez de correctitud** → parcial: Dice que sí necesita VP y que supera el crédito de USD 500 con proceso de Compras, pero omite que entre USD 200 y USD 2000 también se requiere aprobación del Manager.

- [x] De acuerdo con el juez de correctitud

*Nota:* 

---
