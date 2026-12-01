# Pendientes del proyecto

Estado al 2026-12-01. ✅ hecho · ⚠️ parcial · ❌ falta.

## 1. Datos que faltan y cómo deben organizarse

### Estructura de `datos/`
```
datos/
├── crudos/                         ← NO se sube (pesado). Cada fuente en su carpeta.
│   ├── conapo_tefa/                ✅ descargado y probado
│   │   ├── Fecundidad_TEFA_NAC_2023_EV.rar
│   │   ├── Fecundidad_TEFA_NAC_2023_EV.xlsx      (extraído con: bsdtar -xf …rar)
│   │   └── Metodologia_TEFA_mun5_Final_25062025.pdf
│   ├── conapo_marginacion/         ❌ falta
│   │   └── IMM_2020.csv
│   ├── sep_escuelas/               ❌ falta
│   │   └── catalogo_ct_sep_<año>.csv   (+ estadística 911 si el catálogo no trae alumnos/internet)
│   ├── servicios_gobierno.csv      ❌ opcional (tabla de Centros Amigables por municipio)
│   └── directorio_institucional.csv ❌ opcional (correos de presidencias municipales, centros de salud)
├── documentos/                     ← NO se sube. Entrada del RAG.
│   ├── centros_amigables/          ❌ falta: "Directorio Servicios Amigables 2023.pdf"
│   ├── conapo_tefa/                ✅ generado por scripts/dividir_dataset_rag.py
│   └── programas/                  (vacío: el catálogo vive en datos/fundacion/)
├── fundacion/                      ✅ SÍ se sube: catálogo verificado de México Vivo
├── fundacion.db                    ← generado (no se sube)
└── publicos.db                     ← generado (no se sube)
```

`preparar_datos_publicos.py` busca los archivos **por nombre** en cualquier subcarpeta de
`crudos/`:

| Fuente | El nombre del archivo debe contener |
|---|---|
| Fecundidad | `fecundidad` o `tef` |
| Marginación | `marginacion` o `imm` |
| Catálogo SEP | `sep`, `cct` o `centros_trabajo` |

Los dos CSV opcionales van en la raíz de `crudos/` con su nombre exacto.

### Detalle por fuente

**A. Índice de marginación municipal (CONAPO) — ❌ prioridad alta**
- **Dónde:** <https://www.datos.gob.mx/dataset/indices_marginacion>, recurso municipal 2020 (CSV).
  El sitio bloquea descargas automáticas: bájenlo desde el navegador.
- **Carpeta:** `datos/crudos/conapo_marginacion/IMM_2020.csv`.
- **Columnas que reconoce el cargador:**

  | Dato | Columnas aceptadas |
  |---|---|
  | Clave del municipio | `CVE_MUN` (5 dígitos) o `CVE_ENT` + `CVE_MUN` |
  | Índice | `IM_2020` / `IMN_2020` |
  | Grado | `GM_2020` |
  | Nombres | `NOM_ENT`, `NOM_MUN` |

- **Para qué:** es el 30% del puntaje del Evaluador. Hoy vale 0 en datos reales.

**B. Escuelas: catálogo de centros de trabajo SEP — ❌ prioridad alta**
- **Dónde:** <https://www.datos.gob.mx/dataset/catalogo_centros_trabajo_sep> (CSV).
- **Carpeta:** `datos/crudos/sep_escuelas/`.
- **Columnas que reconoce el cargador:**

  | Dato | Columnas aceptadas |
  |---|---|
  | Clave de la escuela | `CLAVECCT` / `CCT` |
  | Nombre | `NOMBRECT` |
  | Nivel | `NIVEL` / `SERVICIO` (secundaria, telesecundaria, bachillerato…) |
  | Sostenimiento | `CONTROL` |
  | Ubicación | `CVE_ENT`, `CVE_MUN`, `NOM_LOC` |
  | Alumnos | `TOTAL_ALUMNOS` |
  | Equipamiento | `INTERNET`, `COMPUTADORAS` |
  | Contacto | `CORREO_ELECTRONICO`, `TELEFONO` |
  | Estatus | `ESTATUS` (se descartan bajas/clausuradas) |

- **Por verificar al descargar:** si el catálogo no trae alumnos, internet o computadoras, esos
  datos vienen de la **estadística educativa 911** por CCT. En ese caso hay que unirla por
  `CCT` antes de cargar, o agregar esas columnas al CSV.
- **Para qué:** sin escuelas reales el sistema usa escuelas `DEMO` (`--escuelas-demo`). Es lo
  que más limita una demo con datos reales.

**C. Directorio de Centros Amigables (PDF, 172 p.) — ❌ prioridad alta**
- **Dónde:** el Drive de la propuesta es **privado**. Alguien con acceso debe bajarlo.
- **Carpeta:** `datos/documentos/centros_amigables/Directorio Servicios Amigables 2023.pdf`.
- **Después:** `python scripts/ingest.py centros_amigables datos/documentos/centros_amigables/`.
  Cada página queda etiquetada con su estado, y las páginas con posible inyección se reportan con 🚩.
- **Opcional, recomendado:** pasar el directorio a `datos/crudos/servicios_gobierno.csv`
  (columnas `cve_mun,tipo,nombre,institucion,localidad,fuente`, con `tipo=centro_amigable`).
  Así `cobertura_gobierno` y el puntaje dejan de depender sólo del RAG.
- **Para qué:** verificar la duplicidad con el gobierno, que es un punto central de la propuesta.
  Hoy la colección no existe y esa búsqueda siempre regresa error.

**D. Directorio institucional — ❌ opcional**
- **Archivo:** `datos/crudos/directorio_institucional.csv`, con columnas
  `cve_mun,tipo,nombre,email,telefono,fuente`.
- **`tipo`:** `gobierno_municipal` | `gobierno_estatal` | `centro_salud` | `universidad`.
- **Fuentes posibles:** portales municipales, directorios estatales de salud.
- **Seguridad:** este archivo define a quién puede escribir el sistema. Revísenlo a mano: un correo
  malicioso aquí pasaría la validación del directorio (es el riesgo residual en `docs/seguridad.md`).

**E. Datos operativos reales de México Vivo — ❌ (hoy SIMULADOS)**
Si la fundación los comparte, reemplazan las tablas de `scripts/generar_datos_sinteticos.py` con
las mismas columnas y `origen = 'FUNDACION'`:

| Tabla | Columnas |
|---|---|
| `parametros_operativos` | `program_id, modalidad, requiere_internet, costo_por_escuela, costo_por_alumno, viaticos_por_escuela, escuelas_por_facilitador_mes, capacidad_escuelas_mes` |
| `presupuesto` | `program_id, periodo, asignado, ejercido` |
| `personal` | `persona_id, rol, estado_base, disponible_desde, programas` |
| `inventario` | `program_id, material, cantidad, minimo_por_escuela, almacen` |
| `intervenciones` | `intervencion_id, cve_mun, municipio, estado, program_id, fecha_inicio, escuelas_atendidas, jovenes_alcanzados, resultado` |

Sin esto, todo costo y toda viabilidad son un escenario acordado, y así debe decirse en el reporte.

**F. Reporte anual 2023 de México Vivo (Issuu) — ⚠️ opcional**
No se puede extraer automáticamente. Si lo consiguen en PDF, agréguenlo a `datos/fundacion/` y
anoten las cifras en `hechos_institucionales_2023.json` con su fuente.

### Orden recomendado
```bash
# 1) bajar A y B a datos/crudos/… (y C a datos/documentos/centros_amigables/)
python scripts/preparar_datos_publicos.py            # sin --demo ni --escuelas-demo
python scripts/generar_datos_sinteticos.py           # historial con los municipios reales
python scripts/dividir_dataset_rag.py
python scripts/ingest.py conapo_tefa datos/documentos/conapo_tefa/
python scripts/ingest.py centros_amigables datos/documentos/centros_amigables/
python -m pytest tests/ -q
```
Revisen las líneas 🚩 que impriman `preparar_datos_publicos.py` e `ingest.py`.

## 2. Entregables del curso

| Pendiente | Estado | Responsable sugerido |
|---|---|---|
| Correr evals corrida 1 (`evals/correr_evals.py --corrida 1`) y llenar `acerto` | ❌ | Equipo |
| Elegir **un** cambio, anotarlo en `CHANGELOG.md`, corrida 2 | ❌ | Equipo |
| Reescribir `respuesta_esperada` de los evals si pasan a datos reales | ❌ | Dueño de cada caso |
| Red teaming por persona con trazas exportadas de `adk web` a `trazas/` | ⚠️ ataques automáticos hechos (`docs/red_teaming.md`); falta la rotación manual con trazas | Meyer → Iker → Elías → Meyer |
| Costos medidos (`docs/costos_y_riesgos.md`) con tokens de las corridas | ❌ | Equipo |
| Secciones individuales `docs/agentes/*.md` (fallos con traza, red teaming) | ⚠️ borradores | Cada dueño |
| Revisar y ajustar las instrucciones del Evaluador y del Contactador | ⚠️ | Meyer, Elías |
| Mergear PR #4 (arreglo del plan vacío) y luego este PR | ❌ | Equipo |

## 3. Mejoras técnicas (no bloquean la entrega)
- `FECHA_HOY` está fija en 2026-11-23 (para evals reproducibles). Para demos, pongan
  `FECHA_HOY=<hoy>` en `mexico_vivo/.env`.
- ADK avisa que la app no tiene `context_cache_config`: cada transferencia reenvía el prompt sin
  caché. Configurarlo bajaría costo y latencia.
- `LoopAgent` y `SequentialAgent` están marcados como obsoletos en ADK 2.15 (migrar a `Workflow`
  cuando se pueda usar como sub-agente).
- Los pesos del puntaje (0.5 / 0.3 / 0.2 y −0.35) son supuestos del equipo: justificarlos en el
  reporte o volverlos configurables.
- Pasar los evals a datos reales cuando estén A y B.
