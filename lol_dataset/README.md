# ¿Se pueden predecir los campeones del LoL profesional con datos sintéticos?

Proyecto final de Big Data. Con todas las partidas profesionales registradas en Leaguepedia
(2011–2025) se construye un **simulador** de temporadas completas. Con él se generan miles de
"temporadas alternativas" de 2026 y 2027 (más de 15 millones de filas):

- **Backtest 2026:** el simulador solo usa información hasta 2025. Se compara contra los campeones reales de 2026 para medir si el método sirve.
- **Pronóstico 2027:** el mismo método, con información hasta 2026, da las probabilidades de cada equipo para 2027.

**¿Por qué datos sintéticos?** Cada temporada real se juega **una sola vez**. Para hablar de probabilidades ("G2 tiene 50% de ganar la LEC") se necesitan miles de versiones posibles de la temporada, y eso solo se puede obtener simulando.

---

## 1. Archivos

| Archivo | Qué hace |
|---|---|
| `01_extraer_base_real.py` | Descarga de Leaguepedia los torneos, rosters, partidas y picks de campeones (desde 2011) |
| `02_simular_temporadas.py` | Programa principal: calcula el Elo, simula las temporadas y escribe el dataset |
| `elo.py` | Sistema Elo: cálculo, probabilidad de victoria y ajuste de parámetros |
| `estructura.py` | Títulos de la temporada, equipos y formatos, tomados de las páginas reales de 2026 |
| `ensuciar.py` | Inyección de errores con explicación de negocio, más su registro |

## 2. Cómo correrlo

Desde la raíz del proyecto, con el `.venv` activado:

```powershell
python lol_dataset\01_extraer_base_real.py        # una sola vez (tarda horas por los límites de la API)
python lol_dataset\02_simular_temporadas.py       # ~8 min, ~700 MB de RAM
```

Prueba rápida: `python lol_dataset\02_simular_temporadas.py --filas 300000 --salida salida_prueba`

**Salida (carpeta `salida/`):**

| Archivo | Contenido |
|---|---|
| `lol_esports_simulado.csv` | **El dataset**: ~15.2M filas, ~5.2 GB, con errores inyectados |
| `errores_inyectados.csv` | Cada error inyectado: `id_partida`, `lado`, columna, tipo, valor original y valor sucio |
| `campeones_simulados.csv` | Campeón y subcampeón de cada título en cada simulación (clave de respuestas) |
| `campeones_reales_2026.csv` | Campeón real de cada título 2026 (para evaluar el backtest) |
| `elo_inicio_temporada.csv` | Elo de cada equipo al inicio de 2026 y de 2027 |
| `parametros_modelo.json` | Parámetros del Elo, incertidumbre, estructura de títulos y conteo de errores |

El resultado es **reproducible**: con la misma `--semilla` y la misma base, se genera el mismo archivo.

---

## 3. Metodología (lo que debes poder explicar)

### 3.1 Elo
Cada equipo tiene un número. La probabilidad de que A le gane a B es:

$$P(A) = \frac{1}{1 + 10^{-(R_A - R_B + v)/400}}$$

donde *v* es la ventaja del lado azul. Después de cada juego, el ganador sube y el perdedor baja `K × (resultado − probabilidad)`. Entre temporadas, cada rating "regresa" una parte hacia 1500, porque los rosters cambian.

- **Solo partidas de nivel *Primary*** (ligas principales e internacionales, ~48 mil partidas). Las ligas tier 2 casi nunca juegan contra las tier 1, así que su Elo vive en un "pool" aparte y se infla. Por ejemplo, un equipo académico que domina su liga parecía candidato a Worlds.
- **Parámetros ajustados solo con 2023–2025** (búsqueda en rejilla minimizando el *log loss*): K=32, regresión=0.2, ventaja azul=30. Con eso acierta el **65.3%** de los juegos, contra 52.9% de "siempre gana el azul".
- Los equipos sin historial en nivel Primary arrancan con el promedio de su liga menos 40 puntos.

### 3.2 Incertidumbre de temporada
La fuerza de un equipo cambia durante el año (fichajes, meta, forma). Se midió con datos reales: el Elo de un equipo varía en promedio **±120 puntos** entre el inicio y el fin de una temporada. En cada simulación, la fuerza "real" de cada equipo es `Elo inicial + ruido normal(0, 120)`. Sin esto, el simulador estaría demasiado seguro de los favoritos.

### 3.3 Monte Carlo de la temporada
Por cada simulación se juegan en orden cronológico los 21 títulos de 2026:
- **17 títulos de liga:** LPL (3), LCK (2: Cup y Season), LEC (3), LCS (3), CBLOL (3) y LCP (3). Cada uno tiene temporada regular todos contra todos, con el Bo1/Bo3 y las vueltas deducidos de las series reales, y después playoffs de eliminación directa Bo5 con siembra por posiciones.
- **4 internacionales:** First Stand, MSI, Esports World Cup y Worlds. Cada liga tiene los mismos cupos que tuvo en 2026, pero **se llenan con los mejores equipos de esa liga en la simulación** (puntos: 10 por campeón, 6 por subcampeón, 3 por semifinalista). Así el backtest no usa resultados de 2026. Formato: grupos todos contra todos, y luego eliminación directa Bo5.
- Cada serie se juega juego por juego. El lado del primer juego se sortea, y después el perdedor elige lado: azul el 60% de las veces, como en los datos reales.

### 3.4 Estadísticas de cada juego (bootstrapping con ruido)
La duración, el oro, las kills, los dragones, los barones, las torres, los heraldos, las larvas y Atakhan se copian de una **partida real del año de información** con una diferencia de Elo parecida: se agrupa por quintiles de la diferencia, y se agrega un ruido de ±20 s a la duración y ±1.5% al oro. Así se preservan las distribuciones y las correlaciones reales entre variables.

### 3.5 Campeones del juego
Se sortean por rol con las **tasas de pick reales** de cada liga en el año de información (2025 para el backtest, 2026 para el pronóstico), sin repetir campeón en el mismo rol dentro de un juego.

---

## 4. Diccionario de datos

Cada fila es **un equipo en un juego**, así que cada juego tiene 2 filas con el mismo `id_partida`.

| Columna | Descripción |
|---|---|
| `id_simulacion` | Número de temporada simulada (1…2,900) |
| `escenario` | `backtest_2026` o `pronostico_2027` |
| `id_partida`, `id_serie` | Juego y serie (Bo1/Bo3/Bo5) |
| `fecha`, `temporada` | Fecha simulada dentro de las fechas reales del torneo |
| `pais`, `ciudad` | Sede del torneo (si Leaguepedia solo tiene el país, se usa la ciudad típica: supuesto) |
| `torneo`, `liga`, `region`, `tipo_torneo` | Título (p. ej. "LEC Summer 2026"), liga, región, Liga tier 1 o Internacional |
| `fase`, `ronda` | Temporada regular, Fase de grupos o Playoffs; Semana N, Grupo A, Cuartos de final, Semifinal o Final |
| `formato_serie`, `juego_en_serie` | Bo1/Bo3/Bo5 y número de juego dentro de la serie |
| `lado`, `equipo`, `rival` | Azul/Rojo y los equipos |
| `elo_equipo`, `elo_rival` | **Elo público al inicio de la temporada** (lo que se sabía antes de jugar) |
| `coach`, `top`, `jungla`, `mid`, `adc`, `support` | Roster real del equipo en ese torneo |
| `campeon_top` … `campeon_support` | Campeón del juego usado en cada rol |
| `resultado` | Victoria / Derrota |
| `mvp` | Jugador MVP del juego |
| `duracion_seg`, `oro_total`, `diferencia_oro`, `kills_equipo`, `kills_totales`, `dragones`, `heraldos`, `larvas_vacio`, `barones`, `atakhan`, `torres` | Estadísticas del juego |

**Cómo obtener al campeón de un título desde el dataset:** se filtra `ronda == "Final"`, se agrupa por `(id_simulacion, torneo)` y gana quien tenga más victorias en esa serie. Se verificó que coincide al 100% con `campeones_simulados.csv`.

---

## 5. Catálogo de errores inyectados

Cada error tiene una explicación de negocio, y todos quedan registrados en `errores_inyectados.csv`.

| Tipo | Columnas | % aprox. | Qué pasó |
|---|---|---|---|
| `partida_cancelada` | resultado, duración, estadísticas | 0.1% de juegos | Remake o partida cancelada: sin ganador, 1–5 min, estadísticas en 0 |
| `ambos_ganadores` | resultado | 0.05% de juegos | Corrección arbitral que no se propagó a los dos registros |
| `caida_feed` | estadísticas | 0.4% de juegos | Se cayó el sistema de captura: el juego existe sin estadísticas |
| `pausa_tecnica` | duracion_seg | 0.15% de juegos | Se registró el tiempo real con pausas técnicas (60–110 min) |
| `duracion_en_minutos` | duracion_seg | 0.5% de juegos | Un proveedor reporta minutos en lugar de segundos |
| `kills_desincronizadas` | kills_totales | 0.4% de filas | Snapshot anterior al final del juego |
| `centinela_-1` | kills, dragones, barones, torres, oro | ~0.06% por columna | -1 como código de "sin dato" |
| `oro_formato_regional` | oro_total | 0.5% de filas | Separador de miles regional (`62,341` o `62.341`) |
| `resultado_variante` | resultado | 6% de filas | `victoria`, `W`, `Win`, `1`, `L`, `0`… |
| `fecha_formato_regional` | fecha | 8% de filas | Formato local según la región (DD/MM, MM/DD, YYYY/MM/DD, `12 May 2026`) |
| `texto_sucio` | equipos, torneo, coach, jugadores, campeones | ~0.7% por columna | Espacios extra y mayúsculas/minúsculas |
| `vacio` | país, ciudad, coach, mvp, fecha, duración, kills, fase, jugadores | ~0.25% por columna | Celda vacía |
| `marcador_nulo` | las mismas | ~0.12% por columna | `N/A`, `-`, `?`, `null`, `desconocido` |
| `duplicado_exacto` | fila completa | 2% | El feed reenvió el registro |
| `casi_duplicado` | fecha | 0.5% | El mismo registro llegó de otro proveedor con la fecha en otro formato |

Además hay **nulos legítimos** que no son errores: un coach o jugador que Leaguepedia no registró, y `atakhan`/`larvas_vacio` nulos en partidas reales donde la fuente no los tenía.

---

## 6. Limitaciones conocidas (para la presentación)

1. **2027 supone la misma estructura que 2026:** mismos equipos por liga, mismos formatos, sin ascensos ni descensos. Los rosters son los últimos de 2026, y la pretemporada (fichajes) no se conoce.
2. **El Elo es por equipo, no por jugador.** Un equipo que cambia a 3 jugadores conserva su número. Los equipos nuevos o renombrados arrancan con un valor supuesto.
3. **Fuerza entre regiones:** las regiones casi solo se enfrentan en internacionales, así que el Elo de una liga que domina "en casa" puede inflarse (por ejemplo, FlyQuest en internacionales).
4. **Formatos simplificados:** los playoffs reales suelen ser de doble eliminación y aquí son de eliminación directa. Los grupos de los internacionales son todos contra todos y no Swiss.
5. **Clasificación a internacionales aproximada** con un sistema de puntos, y no las reglas exactas de cada liga.
6. **Las estadísticas de los juegos no influyen en quién gana.** Se copian de partidas reales parecidas una vez decidido el ganador.
7. Unos pocos equipos invitados al EWC aparecen con nombre de marca compartida (p. ej. `AG.AL`) y sin historial.

## 7. Fuentes y licencia

- **Leaguepedia** (https://lol.fandom.com), con datos obtenidos por su API Cargo (https://lol.fandom.com/wiki/Help:Leaguepedia_API). El contenido de Fandom está bajo licencia **CC BY-SA**; confirma la versión en el pie de página del sitio y cítala en la presentación.
- El dataset generado es **sintético**, derivado de esos datos, y se declara así.
