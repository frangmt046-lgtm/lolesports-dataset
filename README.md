# Dataset sintético de LoL Esports: 15 millones de filas

Proyecto final de Big Data. 

## 1. Diccionario de datos

**Granularidad:** cada fila es **un equipo en una partida**. Cada partida tiene 2 filas (lado azul y lado rojo) con el mismo `id_partida`. Varias partidas forman una serie (`id_serie`, Bo1/Bo3/Bo5).

| Columna | Nivel | Descripción |
|---|---|---|
| `id_partida` | partida | Identificador del juego. Se repite en las 2 filas |
| `id_serie` | serie | Identificador de la serie (Bo1/Bo3/Bo5) |
| `fecha` | partida | Fecha del juego (ISO `YYYY-MM-DD` cuando está limpia) |
| `temporada` | partida | Año |
| `pais`, `ciudad` | torneo | Sede del torneo |
| `torneo` | torneo | Nombre del torneo según Leaguepedia (p. ej. "LCS 2026 Spring Season") |
| `liga` | torneo | Liga o circuito |
| `region` | torneo | Región (Korea, China, North America, International…) |
| `tipo_torneo` | torneo | Liga tier 1, Liga tier 2, Internacional oficial, Internacional no oficial |
| `fase` | serie | Temporada regular, Play-In, Swiss Stage, Fase de grupos, Playoffs, Promoción/Relegación, Clasificatoria, Desempate, Exhibición |
| `ronda` | serie | Semana N, Ronda N, Cuartos de final, Semifinal, Final… |
| `formato_serie` | serie | Bo1, Bo3, Bo5 |
| `juego_en_serie` | partida | Número de juego dentro de la serie (1 a 5) |
| `lado` | equipo | Azul o Rojo |
| `equipo`, `rival` | equipo | Equipo de esta fila y su oponente |
| `coach` | equipo | Coach registrado en el roster del torneo |
| `top`, `jungla`, `mid`, `adc`, `support` | equipo | Jugadores titulares de ese juego (salen del roster real del torneo) |
| `resultado` | equipo | Victoria / Derrota |
| `mvp` | partida | Jugador MVP del juego (92% de las veces es del equipo ganador) |
| `duracion_seg` | partida | Duración del juego en segundos |
| `oro_total` | equipo | Oro total del equipo al final |
| `diferencia_oro` | equipo | Oro del equipo menos el oro del rival, al final |
| `diferencia_oro_15` | equipo | Lo mismo, pero al minuto 15 |
| `kills_equipo` | equipo | Kills del equipo |
| `kills_totales` | partida | Kills de ambos equipos (= suma de las 2 filas) |
| `dragones` | equipo | Dragones asesinados (incluye el dragón ancestral) |
| `heraldos` | equipo | Heraldos obtenidos (0–2 antes de 2024, 0–1 desde 2024) |
| `larvas_vacio` | equipo | Larvas del vacío. **Nulo antes de 2024** porque no existían |
| `barones` | equipo | Barones Nashor |
| `atakhan` | equipo | Atakhan (0/1). **Nulo antes de 2025** porque no existía |
| `torres` | equipo | Torres destruidas por el equipo |

> **Nulos estructurales vs. errores:** que `larvas_vacio` y `atakhan` estén nulos en temporadas viejas es *correcto*, no es un error. Distinguir esos nulos de los nulos por fallas es parte de la limpieza.
>
> Algunos coaches o jugadores pueden faltar porque Leaguepedia no los tiene registrados en ese torneo. Esas son faltas reales de la fuente.

---

## 2. Cómo se generan los datos

1. **Torneos, equipos y jugadores son reales** (Leaguepedia). Se usan todos los torneos que tienen partidas registradas y al menos 2 equipos con roster: ligas tier 1 y tier 2, promociones, internacionales oficiales y no oficiales.
2. **Cuántas partidas tiene cada torneo:** el peso de cada torneo es `partidas_reales ^ balance`. Con `balance=1` se respeta la proporción real (la LPL tendría muchísimas filas). Con `balance=0`, todos los torneos pesan igual. El valor por defecto es 0.5.
3. **Series:** cada equipo tiene un nivel oculto. La probabilidad de ganar cada juego depende de la diferencia de nivel y del lado (el lado azul tiene una ligera ventaja, calibrada con datos reales). La serie se juega juego por juego hasta que alguien gana: un Bo5 puede durar 3, 4 o 5 juegos.
4. **Estadísticas:** la duración, las kills por minuto y el oro por minuto se calibran por temporada con las partidas reales (`calibracion.json`). Una variable de "dominancia" hace que las victorias aplastantes sean más cortas y tengan más diferencia de oro, kills y torres. También hay remontadas: el ganador va detrás en oro al minuto 15 en ~30% de los juegos.
5. **Reglas del mapa por año:** las larvas existen desde 2024, Atakhan desde 2025, hay un solo heraldo desde 2024 y el barón aparece al minuto 25 desde 2025. Estos valores están como constantes al inicio de `02_generar_dataset.py`; ajústalos si tu fuente dice otra cosa.

**Supuestos que debes mencionar en la presentación:**
- El volumen es irreal: el profesional real tiene unos pocos miles de partidas al año, y aquí hay ~7.3 millones de partidas. Es un "universo simulado" con la estructura real.
- Cuando Leaguepedia no registra la ciudad de una liga, se usa la sede típica de esa región (por ejemplo, Seúl para la LCK).

---

## 3. Catálogo de errores inyectados

Cada error tiene una explicación de negocio. Las tasas son aproximadas y se calculan sobre partidas, filas o celdas, según el caso.

| Tipo | Columnas | % aprox. | Qué pasó (explicación) |
|---|---|---|---|
| `partida_cancelada` | resultado, duración, estadísticas | 0.1% de partidas | **Remake** o partida cancelada en los primeros minutos (bug, desconexión). No hay ganador: `resultado` queda vacío o como "Remake", dura 1–5 min y las estadísticas están en 0 |
| `ambos_ganadores` | resultado | 0.05% de partidas | El resultado se corrigió por decisión arbitral (p. ej. pérdida por sanción) y la corrección **no se propagó** a los dos registros |
| `caida_feed` | todas las estadísticas | 0.4% de partidas | **Se cayó el sistema** de captura de estadísticas: la partida existe, pero oro, kills, dragones, etc. quedan nulos |
| `pausa_tecnica` | duracion_seg | 0.15% de partidas | Se registró el **tiempo real con pausas** (fallas de periféricos, de red, chronobreak) en vez del reloj del juego. Partidas de 60–110 min: son plausibles, no imposibles |
| `duracion_en_minutos` | duracion_seg | 0.5% de partidas | Un proveedor reporta **minutos** en lugar de segundos (p. ej. `33.3`) |
| `kills_desincronizadas` | kills_totales | 0.4% de filas | `kills_totales` se tomó de un snapshot anterior al final, así que no coincide con la suma de los dos equipos |
| `centinela_-1` | kills, dragones, barones, torres, oro | ~0.06% por columna | El sistema usa **-1** como código de "sin dato" |
| `oro_formato_regional` | oro_total | 0.5% de filas | Exportado desde una hoja de cálculo con **separador de miles** (`62,341` o `62.341`) |
| `resultado_variante` | resultado | 6% de filas | Integración de varias fuentes: `victoria`, `W`, `Win`, `1`, `Derrota `, `L`, `0`… |
| `fecha_formato_regional` | fecha | 8% de filas | Cada liga reporta en su **formato local**: Europa/Brasil/LatAm `DD/MM/YYYY`, Norteamérica `MM/DD/YYYY`, Asia `YYYY/MM/DD`, internacionales `12 May 2024`. La región te dice cómo interpretar fechas ambiguas como `03/04/2024` |
| `texto_sucio` | equipo, rival, torneo, coach, jugadores | ~0.7% por columna | Captura manual: espacios extra y mayúsculas/minúsculas inconsistentes |
| `vacio` | país, ciudad, coach, mvp, fecha, duración, kills, fase, jugadores | ~0.25% por columna | Registro manual incompleto (celda vacía) |
| `marcador_nulo` | las mismas | ~0.12% por columna | Cada operador marca "sin dato" distinto: `N/A`, `-`, `?`, `null`, `desconocido` |
| `duplicado_exacto` | fila completa | 2% de filas | El feed **reenvió** el registro y se ingirió dos veces |
| `casi_duplicado` | fecha | 0.5% de filas | El mismo registro llegó de **otro proveedor** con la fecha en otro formato: es idéntico salvo por la fecha |

**Pistas para la limpieza** (sin resolverla por ti):
- La llave natural de una fila es `(id_partida, lado)`. Si aparece más de una vez, es un duplicado.
- Cada `id_partida` debe tener exactamente 2 filas, una Victoria y una Derrota, con `kills_totales` igual en ambas e igual a la suma de `kills_equipo`.
- `diferencia_oro` de una fila debe ser el negativo de la otra, y `oro_total(azul) - oro_total(rojo)` debe coincidir con ella. Eso permite **recuperar** valores en vez de borrarlos.
- Muchos errores se pueden **reparar** usando la otra fila de la partida (resultado, duración, fecha). Decide qué reparas, qué imputas y qué eliminas, y justifícalo.
- Aunque elimines todo lo irrecuperable, te quedan más de 14 millones de filas.

---

## 4. Métricas de divergencia (paso 3)

**A) ¿Alguna columna está dominada por un solo valor?** Se compara la distribución de cada columna categórica contra la uniforme con la **divergencia de Jensen-Shannon** (base 2, de 0 a 1):

$$JS(P\|U) = \tfrac12 KL(P\|M) + \tfrac12 KL(U\|M), \quad M = \tfrac{P+U}{2}$$

Escala: < 0.05 casi uniforme, 0.05–0.20 moderado, > 0.20 sesgada. Si alguna columna sale sesgada, ajusta `--balance` (más cerca de 0 = más parejo).

**B) ¿Alguna columna predice sola el resultado?** Se calcula `JS( P(X|Victoria) || P(X|Derrota) )`. Las numéricas se agrupan en deciles antes. Dato útil para la presentación: como hay exactamente 50% de victorias, **esta JS es igual a la información mutua** `I(X; resultado)` en bits. También se reporta la precisión **OneR**, es decir, qué tanto aciertas el resultado usando solo esa columna.

**Resultado esperado e interpretación:** `diferencia_oro` (final) y `torres` salen como "domina el resultado" (OneR ≈ 0.86–0.89). Es correcto y realista: son **consecuencias** de ganar, no causas (no puedes ganar sin tirar torres). Es un buen ejemplo de **fuga de información (data leakage)**: si quieres predecir el resultado, usa variables que se conocen antes o durante la partida, como `diferencia_oro_15`, `lado`, `fase` o `dragones`. Ninguna de esas domina por sí sola (OneR entre 0.52 y 0.69).

---

## 5. Parámetros

```
02_generar_dataset.py
  --filas 15000000   filas totales
  --balance 0.5      0 = torneos parejos, 1 = proporción real
  --limpio           sin errores (útil para validar distribuciones)
  --semilla 2026     cambia la semilla para obtener otro dataset
  --bloque 300000    bájalo si tu computadora tiene poca RAM
  --demo             catálogo ficticio, sin internet

01_extraer_base_real.py
  --desde 2013       primer año a descargar
  --oracle archivo   (opcional) CSV de Oracle's Elixir para calibrar el oro al min 15

03_validar_divergencia.py
  --muestra 0.2      usar solo el 20% de las filas (más rápido)
  --memoria 4g       memoria del driver de Spark
```

Las tasas de cada error están en el diccionario `TASAS` y las reglas del mapa en las constantes al inicio de `02_generar_dataset.py`.

## 6. Fuentes

- **Leaguepedia** (lol.fandom.com): torneos, rosters, coaches y estadísticas de partidas, mediante su API Cargo. Contenido bajo licencia CC BY-SA; cítalo en tu presentación.
- **Oracle's Elixir** (oracleselixir.com, opcional): estadísticas de partidas de las ligas principales.

## 6. Plan

- Intentar predecir los campeones 