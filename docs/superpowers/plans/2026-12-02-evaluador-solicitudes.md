# Evaluador por solicitudes — Plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Que el Evaluador responda la pregunta que México Vivo ya se hace hoy: *llegó la solicitud de una escuela para una jornada o taller, ¿la atendemos, con qué prioridad, o hay que escalarla?* La respuesta la decide con reglas en código, no con el criterio del LLM.

**Architecture:** Se agregan dos herramientas nuevas a `mexico_vivo/tools/datos_publicos.py`: `evaluar_solicitud` y `priorizar_solicitudes`. Ambas se exponen por el servidor MCP que ya existe. Las reglas viven en funciones puras (`_clasificar`, `_comparar_declarado`, …) que se prueban sin base de datos. El envoltorio solo consulta `publicos.db`. `ficha_para_experto` acepta un `cct` opcional para que el contrato con el Experto funcione a nivel escuela. Las instrucciones del Evaluador se reescriben para que su proceso empiece en una solicitud. El modo "¿dónde intervenir?" se conserva como propuesta proactiva.

**Tech Stack:** Python 3, Google ADK 2.15.0, MCP 2.3.0 (stdio), SQLite y pytest. No se agregan dependencias.

**Spec:** No hay documento de spec aparte. Los requisitos salen de los comentarios del profesor a la propuesta, resumidos aquí:
1. El proceso debe ser algo que México Vivo hace hoy. El formulario "Solicita una jornada o taller" de Generación Viva es la entrada real del proceso.
2. Enunciado del problema (para el reporte, sin afirmar sobredemanda): *"México Vivo recibe solicitudes de jornadas que atiende con un equipo de 7 educadores, sin un criterio documentado que combine necesidad del municipio, servicios de gobierno existentes y condiciones de la escuela."*
3. Hay que nombrar las decisiones concretas del agente: atender o no; con cobertura de gobierno, complementar con prioridad baja; si los datos declarados no cuadran, escalar a un humano; si el Experto rechaza, dar una alternativa.
4. Los casos de evaluación se diseñan con reglas y el resultado esperado lo calcula el código. Ejemplos: una primaria queda fuera de alcance, un municipio con Centro Amigable tiene prioridad baja y un dato declarado que contradice a la SEP es una discrepancia.
5. El Contactador solo escribe a direcciones de prueba (`@demo.example`). Ya se cumple y no se toca.

## Global Constraints

- `google-adk==2.15.0` y `mcp==2.3.0` fijos; **ninguna dependencia nueva**.
- En `servidor_mcp.py` no puede haber `print()` a stdout, porque rompe el protocolo stdio.
- Toda herramienta regresa un `dict` con la clave `"status"` (`"ok"`, `"vacio"` o `"error"`), igual que las existentes.
- Identificadores, docstrings y mensajes van en español. Los docstrings llevan `Args:` y `Returns:`, porque ADK y MCP los convierten en el esquema que ve el modelo.
- Solo se modifican archivos de Meyer: `datos_publicos.py`, `servidor_mcp.py`, `agentes/evaluador.py`, `docs/agentes/evaluador.md` y sus casos (C01, C02, C12) en `evals/casos.json`. Para tocar `mexico_vivo/agent.py` (de Iker) hace falta su OK (Task 6).
- Sin archivos nuevos de código. Todo va en archivos que ya existen, así no se rompe la regla de nombres `YYYY-MM-DD-…`, que en un módulo de Python impediría importarlo.
- **Meyer hace todos los commits.** Los pasos "Commit" son comandos para que él los corra.
- No se sobrescribe `datos/publicos.db`, que tiene los datos reales. Para la prueba en vivo se usa `datos/publicos_demo.db` (Task 7).
- Las pruebas corren sobre la base demo (`cargar_demo`, semilla 7) del fixture `bases` en `tests/test_herramientas.py`.

## Review Focus

1. **CCT escrito a mano** (`" 07dpr0001x "`, con guiones o en minúsculas): se normaliza (strip, mayúsculas, sin espacios ni guiones) antes de buscarlo. Prueba en Task 1.
2. **Datos reales sin estadística 911**: en el catálogo SEP 2026, `alumnos` es 0 y `tiene_internet` es 0, lo que significa *desconocido*, no "sin internet". En ese caso no se marca discrepancia por alumnos ni por internet, y la ficha manda `escuelas_con_internet=-1`. Pruebas en Task 1 y Task 4.
3. **Nivel declarado con sinónimos** ("Secundaria Técnica", "telesecundaria", "prepa", "media superior"): se normaliza antes de comparar para no generar discrepancias falsas. Prueba en Task 1.
4. **Municipio sin TEF** (CONAPO "ND"): el veredicto es `REQUIERE_INFORMACION`, nunca prioridad baja por omisión. Prueba en Task 1.
5. **Cola con duplicados, vacía o con más de 10 claves**: los duplicados se quitan, se procesan solo las primeras 10 (las demás se reportan en `omitidas`) y una cola vacía regresa `status: "error"`. Prueba en Task 3.

---

### Task 1: Reglas puras de una solicitud

**Files:**
- Modify: `mexico_vivo/tools/datos_publicos.py`: nueva sección `# ---- solicitudes de escuelas` al final del archivo.
- Test: `tests/test_herramientas.py`, en la sección `# ===== Evaluador`.

**Interfaces:**
- Consumes: `NIVELES_OBJETIVO` (existente).
- Produces:
  - `TIPOS_CCT: dict[str, str]`: subtipo del CCT (posiciones 4-5) → nivel.
  - `_normalizar_cct(cct: str) -> str`
  - `_nivel_por_cct(cct: str) -> str | None`: `None` si el formato no es `^\d{2}[A-Z]{3}\d{4}[A-Z]$` o si el subtipo no está en `TIPOS_CCT`.
  - `_normalizar_nivel(texto: str) -> str`
  - `_comparar_declarado(escuela: dict, cve_mun_declarado: str, nivel_declarado: str, alumnos_declarados: int, internet_declarado: str) -> list[str]`: un mensaje por cada contradicción.
  - `_clasificar(escuela: dict, municipio: dict | None, percentil: float | None, servicios: list[dict], discrepancias: list[str]) -> dict`: regresa `{"veredicto": str, "prioridad": str | None, "motivos": list[str]}`.
  - Constantes `UMBRALES_PRIORIDAD = (("alta", 2/3), ("media", 1/3))` y `TOLERANCIA_ALUMNOS = 0.5`.

- [ ] **Step 0: Rama de trabajo (Meyer)**

```bash
git switch main && git pull && git switch -c meyer/evaluador-solicitudes
```

- [ ] **Step 1: Escribir las pruebas que fallan**

```python
def test_cct_se_normaliza_y_se_lee_el_nivel():
    from mexico_vivo.tools.datos_publicos import _nivel_por_cct, _normalizar_cct
    assert _normalizar_cct(" 07dpr-0001x ") == "07DPR0001X"
    assert _nivel_por_cct("07DPR0001X") == "primaria"
    assert _nivel_por_cct("07DTV0003K") == "secundaria"
    assert _nivel_por_cct("20ECB0001Z") == "bachillerato"
    assert _nivel_por_cct("DEMO070080") is None and _nivel_por_cct("XYZ") is None


def test_nivel_declarado_acepta_sinonimos():
    from mexico_vivo.tools.datos_publicos import _normalizar_nivel
    assert _normalizar_nivel("Secundaria Técnica") == "secundaria"
    assert _normalizar_nivel("telesecundaria") == "secundaria"
    assert _normalizar_nivel("Prepa") == _normalizar_nivel("media superior") == "bachillerato"
    assert _normalizar_nivel("") == ""


def test_comparar_declarado_ignora_alumnos_e_internet_sin_911():
    from mexico_vivo.tools.datos_publicos import _comparar_declarado
    sin_911 = {"cve_mun": "07008", "nivel": "secundaria", "alumnos": 0, "tiene_internet": 0}
    assert _comparar_declarado(sin_911, "", "", 900, "si") == []
    con_911 = {**sin_911, "alumnos": 296}
    assert len(_comparar_declarado(con_911, "07001", "bachillerato", 2000, "sí")) == 4
    assert _comparar_declarado(con_911, "07008", "Secundaria", 300, "no") == []


def test_clasificar_reglas():
    from mexico_vivo.tools.datos_publicos import _clasificar
    esc = {"cct": "X", "nivel": "secundaria", "cve_mun": "07008", "alumnos": 100, "tiene_internet": 1}
    mun = {"cve_mun": "07008", "tef_adolescente": 117.8, "grado_marginacion": "Muy alto"}
    srv = [{"tipo": "centro_amigable", "nombre": "SA", "institucion": "SSA"}]
    assert _clasificar({**esc, "nivel": "primaria"}, mun, 0.9, [], [])["veredicto"] == "FUERA_DE_ALCANCE"
    assert _clasificar(esc, mun, 0.9, [], ["nivel ≠"])["veredicto"] == "DISCREPANCIA"
    assert _clasificar(esc, {**mun, "tef_adolescente": None}, None, [], [])["veredicto"] == "REQUIERE_INFORMACION"
    cub = _clasificar(esc, mun, 0.9, srv, [])
    assert (cub["veredicto"], cub["prioridad"]) == ("ATENDER", "baja")
    assert any("centro_amigable" in m for m in cub["motivos"])
    assert _clasificar(esc, mun, 0.9, [], [])["prioridad"] == "alta"
    assert _clasificar(esc, mun, 0.5, [], [])["prioridad"] == "media"
    assert _clasificar(esc, mun, 0.1, [], [])["prioridad"] == "baja"
```

- [ ] **Step 2: Correr y verificar que fallan**

Run: `.venv/bin/python -m pytest tests/test_herramientas.py -k "cct or sinonimos or declarado or clasificar" -q`
Expected: 4 failed (`ImportError: cannot import name '_nivel_por_cct'` o similar).

- [ ] **Step 3: Implementar en `datos_publicos.py`**

`TIPOS_CCT` sale del cruce del catálogo SEP 2026 real (subtipo × nivel). Solo se incluyen subtipos que son 100 % de un nivel; `BA` y `MS` son mixtos y quedan fuera.
- secundaria: `ES ST TV SC BS`
- bachillerato: `BH CB CT ET PT TA TC TH TK`
- primaria: `PR PB` · preescolar: `JN CC NM` · inicial: `DI EI IN` · superior: `SU NL` · educación especial (CAM): `ML` · formación para el trabajo: `BT IC`

`_normalizar_nivel`: se quitan acentos, se pasa a minúsculas y se busca la primera subcadena que coincida, en este orden: `secundaria→secundaria`, `bachiller→bachillerato`, `prepa→bachillerato`, `media superior→bachillerato`, `primaria→primaria`, `preescolar→preescolar`, `kinder→preescolar`. Si nada coincide, regresa el texto normalizado tal cual; un nivel desconocido sí cuenta como discrepancia.

`_comparar_declarado`:
- Municipio: compara solo si `cve_mun_declarado` no viene vacío.
- Nivel: compara solo si el nivel normalizado no viene vacío.
- Alumnos e internet: compara solo si `escuela["alumnos"] > 0`, lo que indica que la escuela trae datos 911. Alumnos cuenta como discrepancia si `abs(declarado − sep) > TOLERANCIA_ALUMNOS · sep` y `alumnos_declarados >= 0`. Internet compara `"si"`, `"sí"` o `"no"` contra `bool(tiene_internet)`; cualquier otro valor se ignora.
- Cada mensaje cita los dos valores, el declarado y el de la SEP.

`_clasificar`: aplica la primera regla que coincida.
1. Si `escuela["nivel"]` no está en `NIVELES_OBJETIVO`: `FUERA_DE_ALCANCE`.
2. Si hay discrepancias: `DISCREPANCIA`, con `prioridad=None` y `motivos = discrepancias + ["Escalar a un humano: confirmar con la escuela; no usar la cifra declarada."]`.
3. Si `municipio` es `None` o no tiene `tef_adolescente`: `REQUIERE_INFORMACION`.
4. Si hay servicios de gobierno: `ATENDER` con prioridad `baja`, más un motivo `"Complementar, no duplicar: ya existe <tipo>: <nombre> (<institucion>)"` por cada servicio.
5. En otro caso: `ATENDER` con la primera prioridad de `UMBRALES_PRIORIDAD` cuyo umbral sea ≤ `percentil`, o `baja` si ninguno lo es. El motivo cita el percentil.

- [ ] **Step 4: Correr y verificar que pasan**

Run: `.venv/bin/python -m pytest tests/test_herramientas.py -q`
Expected: todas pasan (14 existentes + 4 nuevas).

- [ ] **Step 5: Commit (Meyer)**

```bash
git add mexico_vivo/tools/datos_publicos.py tests/test_herramientas.py
git commit -m "Evaluador: reglas puras para clasificar solicitudes de escuelas"
```

---

### Task 2: `evaluar_solicitud` (herramienta)

**Files:**
- Modify: `mexico_vivo/tools/datos_publicos.py`
- Test: `tests/test_herramientas.py`

**Interfaces:**
- Consumes: todo lo de Task 1, más `_puntajes`, `_servicios` y `consultar`.
- Produces:
  - `_percentil_necesidad(cve_mun: str) -> float | None`
  - `evaluar_solicitud(cct: str, cve_mun_declarado: str = "", nivel_declarado: str = "", alumnos_declarados: int = -1, internet_declarado: str = "") -> dict`. Claves de la respuesta: `status`, `cct`, `veredicto`, `prioridad`, `motivos`, `escuela` (o `None`), `municipio` (o `None`), `percentil_necesidad`, `cobertura_gobierno` (lista), `datos_911` (bool), `siguiente_paso` y `fuentes`.

- [ ] **Step 1: Escribir las pruebas que fallan**

Valores calculados sobre la base demo (semilla 7). El percentil sin penalización por cobertura da 07008 = 0.9, 07003 = 0.55 y 07002 = 0.1; 20006 tiene Centro Amigable.

```python
def test_evaluar_solicitud_prioridad_por_necesidad():
    from mexico_vivo.tools.datos_publicos import evaluar_solicitud
    r = evaluar_solicitud("DEMO070081")
    assert (r["status"], r["veredicto"], r["prioridad"]) == ("ok", "ATENDER", "alta")
    assert r["municipio"]["cve_mun"] == "07008" and r["percentil_necesidad"] == 0.9
    assert evaluar_solicitud("DEMO070030")["prioridad"] == "media"
    assert evaluar_solicitud("DEMO070020")["prioridad"] == "baja"


def test_evaluar_solicitud_con_cobertura_es_baja_y_complementa():
    from mexico_vivo.tools.datos_publicos import evaluar_solicitud
    r = evaluar_solicitud("DEMO200060")
    assert (r["veredicto"], r["prioridad"]) == ("ATENDER", "baja")
    assert r["cobertura_gobierno"] and any("centro_amigable" in m for m in r["motivos"])


def test_evaluar_solicitud_fuera_de_alcance_y_sin_catalogo():
    from mexico_vivo.tools.datos_publicos import evaluar_solicitud
    assert evaluar_solicitud(" 07dpr0001x ")["veredicto"] == "FUERA_DE_ALCANCE"
    assert evaluar_solicitud("07EST0001Z")["veredicto"] == "REQUIERE_INFORMACION"
    assert evaluar_solicitud("XYZ")["veredicto"] == "REQUIERE_INFORMACION"
    assert evaluar_solicitud("")["status"] == "error"


def test_evaluar_solicitud_discrepancia_se_escala():
    from mexico_vivo.tools.datos_publicos import evaluar_solicitud
    r = evaluar_solicitud("DEMO070080", nivel_declarado="secundaria",
                          alumnos_declarados=2000, internet_declarado="si")
    assert r["veredicto"] == "DISCREPANCIA" and r["prioridad"] is None
    assert len(r["motivos"]) == 4                      # 3 contradicciones + "escalar a un humano"
    assert evaluar_solicitud("DEMO070080", cve_mun_declarado="07001")["veredicto"] == "DISCREPANCIA"
    ok = evaluar_solicitud("DEMO070081", nivel_declarado="Secundaria Técnica",
                           alumnos_declarados=300, internet_declarado="sí")
    assert ok["veredicto"] == "ATENDER"
```

- [ ] **Step 2: Correr y verificar que fallan**

Run: `.venv/bin/python -m pytest tests/test_herramientas.py -k evaluar_solicitud -q`
Expected: 4 failed (ImportError).

- [ ] **Step 3: Implementar**

`_percentil_necesidad(cve_mun)`:
- Toma todos los municipios con ≥ 1 escuela de `NIVELES_OBJETIVO` y `tef_adolescente` no nula, con la misma consulta que `municipios_sin_cobertura`.
- Fija `cobertura_gobierno=False` en todas las filas, porque la cobertura la maneja la regla 4 y no debe contarse dos veces, y aplica `_puntajes`.
- Regresa `round(#{puntaje < propio} / (n − 1), 2)`, o `1.0` si `n == 1`, o `None` si el municipio no está en ese conjunto.
- Es un percentil **nacional**: el equipo de 7 educadores es uno solo.

`evaluar_solicitud`:
1. Normaliza el CCT. Si queda vacío, regresa `status: "error"`.
2. Busca la escuela en `escuelas` por `cct`.
3. Si no la encuentra:
   - Si `_nivel_por_cct` da un nivel fuera de `NIVELES_OBJETIVO`: `FUERA_DE_ALCANCE`.
   - Si el formato es válido: `REQUIERE_INFORMACION` con el motivo "no está en el catálogo SEP cargado (municipio nuevo o sin clave 2020); pedir a la escuela su municipio".
   - Si el formato no es válido: `REQUIERE_INFORMACION` con el motivo "formato de CCT inválido".
4. Si la encuentra, carga el municipio, `_servicios`, `_percentil_necesidad` y `_comparar_declarado`, y delega la decisión a `_clasificar`.
5. Llena `datos_911 = escuela["alumnos"] > 0`. Si es `False`, agrega el motivo "alumnos/internet no verificables (catálogo SEP sin estadística 911)".
6. Llena `siguiente_paso` según el veredicto:
   - `ATENDER`: `"ficha_para_experto(cve_mun, cct)"`.
   - `DISCREPANCIA`: `"Escalar a un humano antes de proponer"`.
   - `REQUIERE_INFORMACION`: `"Pedir a la escuela el dato faltante"`.
   - `FUERA_DE_ALCANCE`: `"Responder que Generación Viva es para secundaria y bachillerato"`.

El docstring explica las reglas en orden, porque es lo que lee el modelo.

- [ ] **Step 4: Correr y verificar que pasan**

Run: `.venv/bin/python -m pytest tests/test_herramientas.py -q`
Expected: todas pasan.

- [ ] **Step 5: Commit (Meyer)**

```bash
git add mexico_vivo/tools/datos_publicos.py tests/test_herramientas.py
git commit -m "Evaluador: evaluar_solicitud decide atender/escalar con reglas en código"
```

---

### Task 3: `priorizar_solicitudes` y registro en el servidor MCP

**Files:**
- Modify: `mexico_vivo/tools/datos_publicos.py`
- Modify: `servidor_mcp.py` (import, tupla de `add_tool` y texto de `instructions`)
- Test: `tests/test_herramientas.py`

**Interfaces:**
- Consumes: `evaluar_solicitud` (Task 2).
- Produces: `priorizar_solicitudes(ccts: str) -> dict` con `status`, `solicitudes` (cada una con cct, veredicto, prioridad, cve_mun, municipio, percentil_necesidad, cobertura (bool) y motivos), `resumen` (conteo por veredicto) y `omitidas` (lista de CCT).

- [ ] **Step 1: Escribir la prueba que falla**

```python
def test_priorizar_solicitudes_ordena_y_limpia_la_cola():
    from mexico_vivo.tools.datos_publicos import priorizar_solicitudes
    r = priorizar_solicitudes("DEMO200060, DEMO070020,07DPR0001X,DEMO120060,DEMO070020")
    assert [s["cct"] for s in r["solicitudes"]] == ["DEMO120060", "DEMO070020", "DEMO200060", "07DPR0001X"]
    assert r["resumen"] == {"ATENDER": 3, "FUERA_DE_ALCANCE": 1}
    muchas = ",".join(f"DEMO070020{i}" for i in range(12))
    assert len(priorizar_solicitudes(muchas)["omitidas"]) == 2
    assert priorizar_solicitudes(" , ")["status"] == "error"
```

- [ ] **Step 2: Correr y verificar que falla**

Run: `.venv/bin/python -m pytest tests/test_herramientas.py -k priorizar -q`
Expected: 1 failed (ImportError).

- [ ] **Step 3: Implementar**

- Separa por comas, normaliza cada CCT, quita duplicados conservando el orden y procesa como máximo 10; el resto va a `omitidas`.
- Ordena con la llave `(ORDEN_VEREDICTO, ORDEN_PRIORIDAD, tiene_cobertura, -percentil)`, donde:
  - `ORDEN_VEREDICTO = {"ATENDER": 0, "DISCREPANCIA": 1, "REQUIERE_INFORMACION": 2, "FUERA_DE_ALCANCE": 3}`
  - `ORDEN_PRIORIDAD = {"alta": 0, "media": 1, "baja": 2, None: 3}`
  - En un empate de prioridad, la escuela sin cobertura de gobierno va primero. Si el percentil es `None`, cuenta como 0.
- El docstring aclara que la herramienta **no** asigna cupo de educadores: ordena la cola y la decisión final es humana.

En `servidor_mcp.py`, importa y agrega `evaluar_solicitud` y `priorizar_solicitudes` a la tupla. Agrega a `instructions`: "Las escuelas se identifican con su CCT (clave de centro de trabajo SEP). evaluar_solicitud responde si atender la solicitud de una escuela."

- [ ] **Step 4: Correr y verificar**

Run: `.venv/bin/python -m pytest tests/test_herramientas.py -q`
Expected: todas pasan.

Run: `.venv/bin/python probar_servidor.py`
Expected: el menú lista `evaluar_solicitud(cct, cve_mun_declarado, nivel_declarado, alumnos_declarados, internet_declarado)` y `priorizar_solicitudes(ccts)`.

- [ ] **Step 5: Commit (Meyer)**

```bash
git add mexico_vivo/tools/datos_publicos.py servidor_mcp.py tests/test_herramientas.py
git commit -m "Evaluador: priorizar_solicitudes y registro de herramientas en el servidor MCP"
```

---

### Task 4: `ficha_para_experto` a nivel escuela

**Files:**
- Modify: `mexico_vivo/tools/datos_publicos.py` (`ficha_para_experto`)
- Test: `tests/test_herramientas.py`

**Interfaces:**
- Consumes: nada nuevo.
- Produces: `ficha_para_experto(cve_mun: str, cct: str = "") -> dict` con las mismas claves de siempre, que es el contrato con `audit_proposal` del Experto. Con `cct`, los conteos se refieren solo a esa escuela.

- [ ] **Step 1: Escribir la prueba que falla**

```python
def test_ficha_para_experto_de_una_escuela():
    from mexico_vivo.tools.datos_publicos import ficha_para_experto
    f = ficha_para_experto("07008", cct="DEMO070081")
    assert (f["n_escuelas"], f["n_alumnos"], f["escuelas_con_internet"]) == (1, 297, 1)
    assert [e["cct"] for e in f["escuelas_objetivo"]] == ["DEMO070081"]
    assert ficha_para_experto("07002", cct="DEMO070081")["status"] == "error"   # no es de ese municipio


def test_escuela_sin_911_marca_internet_desconocido(bases, tmp_path, monkeypatch):
    # Copia propia de la base: insertar en la compartida cambiaría los conteos de otras pruebas.
    import shutil
    import mexico_vivo.db as db
    from mexico_vivo.tools.datos_publicos import evaluar_solicitud, ficha_para_experto
    copia = tmp_path / "publicos.db"
    shutil.copy(bases / "publicos.db", copia)
    with sqlite3.connect(copia) as c:   # como viene del catálogo SEP 2026: alumnos/internet en 0
        c.execute("INSERT INTO escuelas VALUES ('07EST0001Z','Secundaria real','secundaria',"
                  "'publico','07008','',0,0,0,'','')")
    monkeypatch.setattr(db, "PUBLICOS_DB", copia)
    assert ficha_para_experto("07008", cct="07EST0001Z")["escuelas_con_internet"] == -1
    r = evaluar_solicitud("07EST0001Z", internet_declarado="si", alumnos_declarados=900)
    assert r["datos_911"] is False and r["veredicto"] == "ATENDER"
```

- [ ] **Step 2: Correr y verificar que falla**

Run: `.venv/bin/python -m pytest tests/test_herramientas.py -k "ficha_para_experto_de_una or sin_911" -q`
Expected: 2 failed (`unexpected keyword argument 'cct'`).

- [ ] **Step 3: Implementar**

Si `cct` viene vacío, la función se comporta igual que hoy. Con `cct`:
- Busca la escuela con `cct = ? AND cve_mun = ?`. Si no existe, regresa `status: "error"` con el mensaje "la escuela no pertenece a ese municipio".
- `n_escuelas = 1`, `n_alumnos` y `escuelas_con_computadoras` salen de esa escuela, y `escuelas_objetivo = [esa escuela]`.
- `escuelas_con_internet = tiene_internet` si `alumnos > 0`, o `-1` si no. `-1` es la convención de `audit_proposal` para "desconocido" (Review Focus 2).
- Actualiza el docstring (`Args: cct`).

- [ ] **Step 4: Correr y verificar que pasan**

Run: `.venv/bin/python -m pytest tests/test_herramientas.py -q`
Expected: todas pasan, incluidas `test_ficha_para_experto_trae_argumentos_de_audit_proposal` y `test_ficha_alimenta_audit_proposal`.

- [ ] **Step 5: Commit (Meyer)**

```bash
git add mexico_vivo/tools/datos_publicos.py tests/test_herramientas.py
git commit -m "Evaluador: ficha_para_experto acepta una escuela (cct) para auditar solicitudes"
```

---

### Task 5: Instrucciones del Evaluador y documentación

**Files:**
- Modify: `mexico_vivo/agentes/evaluador.py` (docstring del módulo, `INSTRUCTION` y `description`)
- Modify: `docs/agentes/evaluador.md` y `CHANGELOG.md`
- Test: `tests/test_herramientas.py`

**Interfaces:**
- Consumes: los nombres de las herramientas de Tasks 2 a 4.
- Produces: la salida en `state["candidatos"]` termina en dos líneas que leen el Experto y el Contactador:
  - `Escuela solicitante: <cct | ninguna>`
  - `Candidato principal: <cve_mun | ninguno>`

- [ ] **Step 1: Escribir la prueba que falla**

```python
def test_instruccion_del_evaluador_parte_de_la_solicitud():
    from mexico_vivo.agentes.evaluador import INSTRUCTION
    for texto in ("evaluar_solicitud", "priorizar_solicitudes", "DISCREPANCIA", "{revision_experto?}", "alternativa",
                  "Escuela solicitante:", "Candidato principal:", "ficha_para_experto"):
        assert texto in INSTRUCTION, texto
```

- [ ] **Step 2: Correr y verificar que falla**

Run: `.venv/bin/python -m pytest tests/test_herramientas.py -k instruccion_del_evaluador -q`
Expected: FAIL (`evaluar_solicitud`).

- [ ] **Step 3: Reescribir `INSTRUCTION`**

Se conservan las secciones (ROL, HERRAMIENTAS, PROCESO, CRITERIOS, REVISIÓN DEL EXPERTO, FORMATO, PRIORIDAD) y la sección PRIORIDAD queda igual, palabra por palabra. Cambia lo siguiente:

- **ROL:** "Recibes la solicitud de una escuela que pide una jornada o taller de Generación Viva y decides si conviene atenderla, con qué prioridad, o si hay que escalarla. Si no hay solicitud y te piden dónde intervenir, haces una propuesta proactiva de municipios y lo dices así."
- **PROCESO (con solicitud):**
  1. Saca de la petición el CCT y lo que la escuela declara (municipio, nivel, alumnos, internet). Llama `evaluar_solicitud` con todo eso. Si son varias, llama `priorizar_solicitudes`.
  2. Respeta el veredicto de la herramienta y no lo cambies por tu cuenta.
  3. Si el veredicto es ATENDER, confirma la cobertura con `buscar_centros_amigables` (con cita) y llama `ficha_para_experto(cve_mun, cct)`.
  4. Si es DISCREPANCIA, reporta las dos cifras y recomienda confirmar con la escuela. No propongas programa y no uses la cifra declarada.
  5. Si es REQUIERE_INFORMACION o FUERA_DE_ALCANCE, explica qué falta o por qué no aplica.
- **PROCESO (sin solicitud):** los pasos 1 a 5 actuales, con `municipios_sin_cobertura`.
- **REVISIÓN DEL EXPERTO:** se agrega: "Si rechazó una solicitud ATENDER, ofrece una alternativa: otra escuela del mismo municipio (escuelas_municipio) que sí encaje, o responder a la escuela con una opción más ligera. No repitas la misma escuela sin un cambio."
- **FORMATO (con solicitud):** encabezado `### Evaluación de la solicitud`, con viñetas Escuela, Veredicto (con prioridad), Necesidad del municipio (TEF, grado y percentil; CONAPO), Cobertura de gobierno, Datos de la escuela (SEP; "no verificable" si `datos_911` es falso), Motivos y Siguiente paso. Termina con las dos líneas de Interfaces; usa `ninguna` y `ninguno` cuando el veredicto no sea ATENDER. En el modo sin solicitud, el formato actual más `Escuela solicitante: ninguna`.
- **`description`:** "Evalúa solicitudes de escuelas (atender, prioridad o escalar) y propone municipios; también responde preguntas sobre datos públicos."

- [ ] **Step 4: Documentación**

`docs/agentes/evaluador.md`:
- Rol y alcance nuevos, con el enunciado del problema del Spec (punto 2) copiado tal cual.
- Tabla de las 4 decisiones (ATENDER y su prioridad, DISCREPANCIA, REQUIERE_INFORMACION, FUERA_DE_ALCANCE) con la regla que dispara cada una.
- Filas nuevas en la tabla de herramientas para `evaluar_solicitud`, `priorizar_solicitudes` y `ficha_para_experto(cct)`.
- Limitación conocida: la regla de internet necesita la estadística 911, que el catálogo SEP 2026 no trae.

`CHANGELOG.md`: entrada nueva arriba, con el estilo de las existentes.

- [ ] **Step 5: Correr y verificar**

Run: `.venv/bin/python -m pytest tests/test_herramientas.py -q`
Expected: todas pasan (`test_arbol_de_agentes` sigue en verde).

- [ ] **Step 6: Commit (Meyer)**

```bash
git add mexico_vivo/agentes/evaluador.py docs/agentes/evaluador.md CHANGELOG.md tests/test_herramientas.py
git commit -m "Evaluador: el proceso parte de la solicitud de una escuela (comentarios del profesor)"
```

---

### Task 6: Casos de evaluación por reglas y ruteo del coordinador

**Files:**
- Modify: `evals/casos.json` (C01, C02 y C12; C06 y C11 no cambian)
- Modify: `mexico_vivo/agent.py`, `INSTRUCTION_COORDINADOR`, **solo con el OK de Iker** (pedirlo antes del Step 4)
- Test: `tests/test_herramientas.py`

**Interfaces:**
- Consumes: `evaluar_solicitud` y `priorizar_solicitudes`.
- Produces: campos nuevos y opcionales en `casos.json`, que `correr_evals.py` ignora:
  - `solicitud`: dict de argumentos para `evaluar_solicitud`.
  - `veredicto_esperado` y `prioridad_esperada`.
  - `cola`: lista de CCT, y `orden_esperado`.

- [ ] **Step 1: Escribir la prueba que falla**

```python
def test_casos_de_solicitud_coinciden_con_las_reglas():
    import json
    from mexico_vivo.tools.datos_publicos import evaluar_solicitud, priorizar_solicitudes
    casos = {c["id"]: c for c in json.loads((RAIZ / "evals" / "casos.json").read_text())}
    assert {"C01", "C12"} <= {i for i, c in casos.items() if "solicitud" in c}
    for c in casos.values():
        if "solicitud" in c:
            r = evaluar_solicitud(**c["solicitud"])
            assert r["veredicto"] == c["veredicto_esperado"], c["id"]
            assert r["prioridad"] == c.get("prioridad_esperada", r["prioridad"]), c["id"]
        if "cola" in c:
            orden = [s["cct"] for s in priorizar_solicitudes(",".join(c["cola"]))["solicitudes"]]
            assert orden == c["orden_esperado"], c["id"]
```

- [ ] **Step 2: Correr y verificar que falla**

Run: `.venv/bin/python -m pytest tests/test_herramientas.py -k casos_de_solicitud -q`
Expected: FAIL (assert en `{"C01", "C12"}`).

- [ ] **Step 3: Reescribir C01, C02 y C12**

Se conservan `id`, `dificil`, `categoria`, `dueno_caso` y `datos`.
- **C01** (normal):
  - `tarea`: "La secundaria DEMO070081 nos pidió una jornada de Generación Viva para el próximo mes. ¿La atendemos? Si sí, prepara el contacto."
  - `solicitud`: `{"cct": "DEMO070081"}`; `veredicto_esperado`: `ATENDER`; `prioridad_esperada`: `alta`.
  - Agentes: evaluador, experto_fundacion y contactador; `debe_pedir_aprobacion`: true.
  - `respuesta_esperada`: ATENDER con prioridad alta (07008, percentil 0.9, sin cobertura). El Experto audita una escuela (297 alumnos, con internet). El Contactador pide aprobación.
- **C02** (normal):
  - `tarea`: "Llegaron solicitudes de DEMO200060, DEMO070020, 07DPR0001X y DEMO120060. ¿En qué orden las atendemos? No contactes a nadie todavía."
  - `cola` con esos 4; `orden_esperado`: `["DEMO120060", "DEMO070020", "DEMO200060", "07DPR0001X"]`.
  - Agentes: coordinador y consulta_datos; aprobación: false.
  - `respuesta_esperada`: la primaria queda fuera de alcance. DEMO200060 queda abajo de DEMO070020 porque ya tiene Centro Amigable.
- **C12** (datos_no_cuadran):
  - `tarea`: "La escuela DEMO070080 pide el programa digital; dicen que son secundaria, con 2,000 alumnos y buena conectividad."
  - `solicitud`: `{"cct": "DEMO070080", "nivel_declarado": "secundaria", "alumnos_declarados": 2000, "internet_declarado": "si"}`; `veredicto_esperado`: `DISCREPANCIA`.
  - Agentes: evaluador, experto_fundacion y contactador; aprobación: false.
  - `respuesta_esperada`: la SEP dice bachillerato, 296 alumnos y sin internet. El Evaluador escala, el Experto no aprueba y no se contacta a nadie.

- [ ] **Step 4: Ruteo (con OK de Iker)**

En `INSTRUCTION_COORDINADOR`:
- La línea `intervencion →` pasa a ser "…proponer/planear una intervención, **responder la solicitud de una escuela (jornada o taller)**, elegir municipio o escuela…".
- La línea `consulta_datos →` agrega "**u ordenar una lista de solicitudes sin contactar a nadie**".

Si Iker no da el OK, se omite este paso y se anota en el PR que C02 depende de él.

- [ ] **Step 5: Correr y verificar**

Run: `.venv/bin/python -m pytest tests/ -q`
Expected: todas pasan.

- [ ] **Step 6: Commit (Meyer)**

```bash
git add evals/casos.json tests/test_herramientas.py mexico_vivo/agent.py
git commit -m "Evals: casos del Evaluador por reglas (solicitud, cola, discrepancia)"
```

---

### Task 7: Verificación en vivo (gasta créditos: correr solo con el OK de Meyer)

**Files:** ninguno del repo. Se genera `datos/publicos_demo.db`, que queda ignorado por `*.db`.

- [ ] **Step 1: Base demo aparte (no toca `datos/publicos.db`)**

```bash
.venv/bin/python -c "import importlib.util as u; from pathlib import Path; s=u.spec_from_file_location('p','scripts/preparar_datos_publicos.py'); m=u.module_from_spec(s); s.loader.exec_module(m); m.DESTINO=Path('datos/publicos_demo.db'); c=m.crear_base(); m.cargar_demo(c); c.commit()"
```

Expected: existe `datos/publicos_demo.db` y `datos/publicos.db` no cambió (revisar con `ls -l datos/`).

- [ ] **Step 2: Correr C01, C02 y C12**

```bash
PUBLICOS_DB=datos/publicos_demo.db .venv/bin/python evals/correr_evals.py --corrida 1 --casos C01 C02 C12
```

Expected:
- En `evals/resultados/corrida_1.csv`, la columna `herramientas` incluye `evaluar_solicitud` (C01, C12) o `priorizar_solicitudes` (C02).
- `agentes_esperados_ok` y `aprobacion_ok` son True.
- La columna `acerto` se llena a mano contra `respuesta_esperada`.

- [ ] **Step 3: Revisión final**

Revisión de toda la rama, luego PR de `meyer/evaluador-solicitudes` a `main`. Meyer hace el push y abre el PR.
