# Calibración de los jueces — revisión manual

Para cada respuesta: leé los chunks citados y la referencia, y marcá **[x]** en cada juez si estás de acuerdo con su veredicto **completo** (todas las afirmaciones y su respaldo; el veredicto de correctitud). Si no, dejalo en [ ] y anotá por qué en *Nota*.

Criterio: cada juez se acepta con 9 de 10 o más. Después: `python -m evals.calibracion_juez <carpeta> --contar`.

## 1. G-05 · fijo · simple

**Pregunta:** ¿Qué día se pagan los sueldos?

**Referencia:** El último día hábil de cada mes.

**Respuesta:** El pago de los sueldos se efectúa el último día hábil de cada mes calendario mediante transferencia bancaria [finance_processes.md::fijo-100-25::03][finance_processes.md::fijo-100-25::04].

**Chunks citados:**

<details><summary><code>finance_processes.md::fijo-100-25::03</code></summary>

```text
2000, se exige aprobación del Manager y del VP del área.
Toda compra superior a USD 2000 requiere comparativa de al menos 2 presupuestos de proveedores y aprobación del CFO.

## Fechas y Proceso de Cobro de Haberes
El pago de haberes (sueldos) se efectúa el último día hábil de cada mes calendario mediante transferencia bancaria a la cuenta declarada por el
```

</details>

<details><summary><code>finance_processes.md::fijo-100-25::04</code></summary>

```text
se efectúa el último día hábil de cada mes calendario mediante transferencia bancaria a la cuenta declarada por el empleado.
Los recibos de sueldo digitales están disponibles para descarga en el portal de People el primer día hábil del mes posterior.

## Presupuesto de Capacitación y Reembolsos Educativos
El crédito de capacitación otorgado por People (USD 500 anuales) se rinde cargando la factura del curso o
```

</details>

**Juez de faithfulness** → 1.0

| Afirmación | ¿Respaldada? |
|---|---|
| El pago de los sueldos se efectúa el último día hábil de cada mes calendario. | sí |
| El pago de los sueldos se realiza mediante transferencia bancaria. | sí |

- [x] De acuerdo con el juez de faithfulness

*Nota:* 

---

## 2. G-07 · seccion · simple

**Pregunta:** ¿Cuál es el tope diario para almuerzo o cena en un viaje de trabajo?

**Referencia:** $25,000 ARS por día.

**Respuesta:** El monto máximo diario permitido para almuerzo o cena corporativa en viajes es de $25,000 ARS [finance_processes.md::seccion::00].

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

**Juez de faithfulness** → 1.0

| Afirmación | ¿Respaldada? |
|---|---|
| El tope diario para almuerzo o cena en un viaje de trabajo es de $25,000 ARS. | sí |

- [x] De acuerdo con el juez de faithfulness

*Nota:* 

---

## 3. G-08 · fijo · simple

**Pregunta:** ¿En cuánto tiempo responde soporte un incidente crítico?

**Referencia:** La primera respuesta llega en 2 horas hábiles.

**Respuesta:** El SLA de primera respuesta para incidentes críticos es de 2 horas hábiles [it_manual.md::fijo-100-25::06].

**Chunks citados:**

<details><summary><code>it_manual.md::fijo-100-25::06</code></summary>

```text
.

## Soporte Técnico y Mesa de Ayuda
Los incidentes técnicos (fallas de hardware, errores de acceso, problemas de conectividad) se reportan por el canal de Slack #it-help o mediante ticket en la mesa de ayuda.
El SLA de primera respuesta es de 2 horas hábiles para incidentes críticos y de 24 horas hábiles para consultas generales.
Si el incidente ocurre durante un viaje de
```

</details>

**Juez de faithfulness** → 1.0

| Afirmación | ¿Respaldada? |
|---|---|
| El SLA de primera respuesta para incidentes críticos es de 2 horas hábiles. | sí |

- [x] De acuerdo con el juez de faithfulness

*Nota:* 

---

## 4. G-14 · fijo · parafrasis

**Pregunta:** Estoy trabajando desde un café con el wifi del lugar, ¿tengo que hacer algo para conectarme?

**Referencia:** Sí: usar la VPN corporativa, que es obligatoria en redes Wi-Fi públicas.

**Respuesta:** Sí, cuando te conectas desde redes Wi-Fi públicas como en un café, el uso de la VPN corporativa es obligatorio [it_manual.md::fijo-100-25::05].

**Chunks citados:**

<details><summary><code>it_manual.md::fijo-100-25::05</code></summary>

```text
izados por IT, nunca en discos locales sin cifrar.
Los backups de las bases de datos productivas se ejecutan de forma automática cada 6 horas y se retienen por 90 días.
El uso de la VPN corporativa es obligatorio al conectarse desde redes Wi-Fi públicas, como aeropuertos, cafés u hoteles.

## Soporte Técnico y Mesa de Ayuda
Los incidentes técnicos (fallas de hardware,
```

</details>

**Juez de faithfulness** → 0.5

| Afirmación | ¿Respaldada? |
|---|---|
| Sí, hay que hacer algo para conectarse desde el café: usar la VPN corporativa. | **no** |
| El uso de la VPN corporativa es obligatorio al conectarse desde redes Wi-Fi públicas como un café. | sí |

- [x] De acuerdo con el juez de faithfulness

*Nota:* 

---

## 5. G-15 · fijo · parafrasis

**Pregunta:** ¿Le puedo pasar mi clave a un compañero por mensaje?

**Referencia:** No: está prohibido compartir credenciales corporativas por Slack o por correo.

**Respuesta:** No, está estrictamente prohibido compartir credenciales corporativas a través de Slack o correo electrónico [it_manual.md::fijo-100-25::04].

**Chunks citados:**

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
| No se puede pasar la clave a un compañero por mensaje. | sí |
| Está estrictamente prohibido compartir credenciales corporativas a través de Slack o correo electrónico. | sí |

- [x] De acuerdo con el juez de faithfulness

*Nota:* 

---

## 6. G-16 · fijo · termino_exacto

**Pregunta:** ¿Hasta qué día del mes cargo las rendiciones en ExpenseHub?

**Referencia:** Antes del día 25 de cada mes.

**Respuesta:** Debes cargar tus rendiciones en la plataforma ExpenseHub antes del día 25 de cada mes [finance_processes.md::fijo-100-25::01].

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

**Juez de faithfulness** → 1.0

| Afirmación | ¿Respaldada? |
|---|---|
| Las rendiciones se cargan en ExpenseHub antes del día 25 de cada mes. | sí |

- [x] De acuerdo con el juez de faithfulness

*Nota:* 

---

## 7. G-17 · seccion · termino_exacto

**Pregunta:** ¿Para qué se usa el canal #people-avisos?

**Referencia:** Para avisar a tu Manager y a People de una ausencia por enfermedad o accidente, antes de las 10 AM de ese día.

**Respuesta:** El canal de Slack #people-avisos se utiliza para que avises a tu Manager y a People antes de las 10 AM del día de la ausencia en caso de enfermedad o accidente [hr_policies.md::seccion::02].

**Chunks citados:**

<details><summary><code>hr_policies.md::seccion::02</code></summary>

```text
Políticas de Recursos Humanos - Nubbix > Licencias por Enfermedad y Ausentismo

Ante una enfermedad o accidente, el empleado debe avisar a su Manager y a People antes de las 10 AM del día de la ausencia, utilizando el canal de Slack #people-avisos.
Las ausencias de hasta 3 días corridos se justifican cargando una declaración jurada en el portal de People.
Las ausencias de 4 días o más requieren certificado médico digitalizado, adjuntado dentro de las 48 horas de la reincorporación.
Nubbix no descuenta haberes por licencias médicas debidamente justificadas dentro de los plazos establecidos.
```

</details>

**Juez de faithfulness** → 1.0

| Afirmación | ¿Respaldada? |
|---|---|
| El canal de Slack #people-avisos se utiliza para avisar a Manager y People de una ausencia por enfermedad o accidente. | sí |
| El aviso debe hacerse antes de las 10 AM del día de la ausencia. | sí |
| El aviso aplica en caso de enfermedad o accidente. | sí |

- [x] De acuerdo con el juez de faithfulness

*Nota:* 

---

## 8. G-26 · seccion · hard_negative

**Pregunta:** ¿Cuántos días de licencia tengo por casamiento?

**Referencia:** 10 días corridos.

**Respuesta:** Por casamiento tienes derecho a 10 días corridos de licencia [hr_policies.md::seccion::00].

**Chunks citados:**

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

**Juez de faithfulness** → 1.0

| Afirmación | ¿Respaldada? |
|---|---|
| Por casamiento se tiene derecho a 10 días corridos de licencia. | sí |

- [x] De acuerdo con el juez de faithfulness

*Nota:* 

---

## 9. G-27 · seccion · hard_negative

**Pregunta:** ¿Por cuánto tiempo se guardan los backups de las bases de datos?

**Referencia:** Se retienen 90 días.

**Respuesta:** Los backups de las bases de datos productivas se retienen por un período de 90 días [it_manual.md::seccion::03].

**Chunks citados:**

<details><summary><code>it_manual.md::seccion::03</code></summary>

```text
Manual de IT y Seguridad - Nubbix > Seguridad de Datos y Backups

Toda la información sensible de clientes debe almacenarse exclusivamente en Google Drive corporativo o en los buckets de AWS autorizados por IT, nunca en discos locales sin cifrar.
Los backups de las bases de datos productivas se ejecutan de forma automática cada 6 horas y se retienen por 90 días.
El uso de la VPN corporativa es obligatorio al conectarse desde redes Wi-Fi públicas, como aeropuertos, cafés u hoteles.
```

</details>

**Juez de faithfulness** → 1.0

| Afirmación | ¿Respaldada? |
|---|---|
| Los backups de las bases de datos productivas se retienen por 90 días. | sí |

- [x] De acuerdo con el juez de faithfulness

*Nota:* 

---

## 10. G-30 · fijo · hard_negative

**Pregunta:** Entré hace 4 meses, ¿ya me corresponden los 14 días de vacaciones?

**Referencia:** Según la política, los 14 días corresponden a quienes tienen más de 6 meses; la documentación no dice qué aplica antes.

**Respuesta:** No, los 14 días corridos de vacaciones anuales corresponden a los empleados con más de 6 meses en Nubbix [hr_policies.md::fijo-100-25::00].

**Chunks citados:**

<details><summary><code>hr_policies.md::fijo-100-25::00</code></summary>

```text
# Políticas de Recursos Humanos - Nubbix

## Licencias y Vacaciones
Todos los empleados con más de 6 meses en Nubbix tienen derecho a 14 días corridos de vacaciones anuales. Las solicitudes deben ingresarse en el portal de People con al menos 15 días de anticipación.
Existen licencias especiales remuneradas:
- Nacimiento o adopción: 15 días corridos para el progenitor
```

</details>

**Juez de faithfulness** → 0.5

| Afirmación | ¿Respaldada? |
|---|---|
| No, todavía no corresponden los 14 días de vacaciones al empleado que entró hace 4 meses. | **no** |
| Los 14 días corridos de vacaciones anuales corresponden a los empleados con más de 6 meses en Nubbix. | sí |

- [x] De acuerdo con el juez de faithfulness

*Nota:* 

---
