# Plan del proyecto: LoL Esports, predicción de campeones con datos reales vs. simulados

> **Documento vivo.** Aquí se define qué vamos a hacer, cómo, y se registra cada avance.
> Regla: **nada se da por terminado hasta que está documentado en la Bitácora (sección 8).**
> Al final, la presentación se arma juntando lo que ya está aquí.

Última actualización: 2026-11-29

---

## 1. Dónde estamos

| Hito | Estado | Evidencia |
|---|---|---|
| Entorno (Python 3.14, Java, PySpark, winutils) | ✅ (confirmar escritura Parquet) | `prueba_spark.py` |
| Base real descargada de Leaguepedia (2011–2026) | ✅ | `base_real/`: 138,841 partidas, 10,103 torneos, 453,202 registros de roster, 123,964 picks |
| Dataset simulado generado | ✅ | `salida/lol_esports_simulado.csv`: **15,216,316 filas**, 5.3 GB, 1,450 temporadas por escenario |
| Notebook | ⬜ Por reestructurar | `lolesports.ipynb` (aún tiene comandos del diseño anterior) |
| Presentación | ⬜ | — |

---

## 2. La pregunta de negocio (Rúbrica §2)

### 2.1 ¿La idea original alcanza como pregunta de negocio?

La idea es comparar dos formas de predecir a los campeones de 2026: una con los datos reales de 2011 a 2025 y otra con los 15M simulados, y concluir cuál fue más precisa.

Tal como está, es una **pregunta metodológica** ("¿qué técnica funciona mejor?"). La rúbrica pide una pregunta **de negocio**: alguien tiene que tomar una decisión con la respuesta. La solución no es descartar la idea, sino ponerla al servicio de una decisión real. La comparación real contra sintético se vuelve la forma de demostrar **qué tan confiable** es la respuesta.

### 2.2 Pregunta principal (registrada ANTES del análisis)

> **Una marca que va a patrocinar un equipo de LoL en 2027 necesita saber, antes de que empiece la temporada, qué equipos tienen más probabilidad de ganar títulos y de llegar a finales (que es donde está la exposición). ¿Se pueden estimar esas probabilidades con una precisión útil, y conviene hacerlo con datos reales o con simulaciones construidas a partir de ellos?**

- **Cliente:** el área de patrocinios de una marca o una agencia de marketing de esports.
- **Decisión que alimenta:** a qué equipo(s) patrocinar en 2027 y qué tan arriesgada es esa apuesta.
- **Por qué importa:** un patrocinio se firma en la pretemporada, pero su valor depende de resultados que todavía no ocurren.

### 2.3 Sub-preguntas

1. **Nivel juego:** con la información disponible *antes* de cada juego, ¿qué tan bien se predice al ganador?
2. **Real vs. sintético:** un modelo entrenado con los 15M de datos simulados, ¿predice los juegos reales de 2026 igual de bien que uno entrenado con datos reales? Esto se llama *Train on Synthetic, Test on Real*.
3. **Nivel título (backtest):** con información solo hasta 2025, ¿en cuántos de los 21 títulos de 2026 el campeón real estaba entre nuestros favoritos?
4. **Pronóstico:** ¿quiénes son los favoritos para 2027, y qué tan confiables son esas probabilidades según el backtest?

### 2.4 Hipótesis (escritas antes del análisis)

- **H1:** a nivel juego, el modelo sintético (S) iguala al real (R), con una diferencia de acierto menor a 1 punto porcentual. Los datos simulados se construyeron con el Elo aprendido de los reales, así que **no pueden saber más que ellos**. Lo que se evalúa es si conservan la señal.
- **H2:** a nivel título, la simulación Monte Carlo supera al baseline "gana el de mayor Elo", porque toma en cuenta formatos, brackets y la incertidumbre de la temporada.
- **H3:** predecir campeones antes de la temporada es **difícil**. Esperamos que el campeón real esté en el top 3 en alrededor de la mitad de los títulos, y no en la gran mayoría.

> ⚠️ **Transparencia:** al construir el simulador se hizo una corrida de *verificación técnica*. En ella, el campeón real fue el favorito en 4 de 21 títulos y estuvo en el top 3 en 9 de 21. H3 se formuló con ese dato a la vista, y así hay que declararlo en la presentación. El análisis formal (con datos limpios, en Spark y contra los baselines) está pendiente.

### 2.5 Diseño del experimento

| | **Enfoque R (real)** | **Enfoque S (simulado)** |
|---|---|---|
| Datos de entrenamiento | Partidas reales Primary 2011–2025 | 15M filas simuladas, escenario `backtest_2026`, después de la limpieza |
| Información usada | Hasta 2025 | Hasta 2025 (el simulador solo usó eso) |
| Modelo de juego | Regresión logística (Spark MLlib) | La misma regresión logística, mismas variables |
| Ranking por título | Fuerza esperada de cada equipo según el modelo R | Frecuencia de campeón en las 1,450 temporadas simuladas |
| **Prueba (igual para ambos)** | **Juegos reales de 2026 y los 21 títulos reales de 2026** | ← misma prueba |

**Baselines:**
- Para juegos: "siempre gana el lado azul" y "gana el de mayor Elo".
- Para títulos: "gana el de mayor Elo de la liga" y "repite el campeón del título equivalente de 2025".

**Momento de la predicción:** antes de cada juego y **antes del draft**. Esto decide qué variables están permitidas (ver §3, Rúbrica 6).

---

## 3. Mapa de la rúbrica: qué haremos y cuándo está "terminado"

### Rúbrica 1: Base de datos
**Qué haremos:** describir la fuente, el volumen y el proceso de generación, y validar lo sintético contra lo real.
- [ ] Fuente: Leaguepedia (https://lol.fandom.com), con su API y **licencia CC BY-SA** (verificar la versión en el pie del sitio). Aclaración del profe: el link y la licencia son obligatorios si se usa Hugging Face o Kaggle; como la fuente es otra, se citan igual.
- [ ] Declarar explícitamente: **dataset sintético generado por nosotros** a partir de una base real más pequeña (regla 1b).
- [ ] Método y herramientas: Elo (ajustado por *log loss*), simulación Monte Carlo, *bootstrapping* con ruido para estadísticas, muestreo de picks con tasas reales e inyección controlada de errores. Herramientas: Python, numpy y pandas.
- [ ] Código de generación **incluido y comentado** (ver la pregunta abierta P1).
- [ ] **Validación estadística contra la base original.** La comparación es entre `backtest_2026` y las partidas reales Primary de 2025, que son la base de la que se tomaron las estadísticas:
  - [ ] Distribución por variable, superpuesta, para duración, oro, kills, dragones, barones y torres.
  - [ ] **KS** (variables continuas) y **Jensen-Shannon** (discretas y picks por rol) por variable, en una tabla.
  - [ ] **Correlaciones preservadas:** matriz real, matriz sintética y mapa de diferencias.
  - [ ] Win rate según la diferencia de Elo (real vs. sintético) y ventaja del lado azul.
- [ ] Limitaciones conocidas (lista en `lol_dataset/README.md` §6).

**Terminado cuando:** está la tabla de KS/JS, el mapa de correlaciones y la lista de limitaciones, todo con lectura escrita.

### Rúbrica 2: Pregunta
- [x] Pregunta y sub-preguntas formuladas (§2.2–2.4 de este documento, con fecha).
- [ ] Copiarlas al inicio del notebook **antes** de cualquier análisis.

### Rúbrica 3: Tecnología de Big Data
**PySpark** en todas las etapas pesadas:
- [ ] Cargar el CSV de 15M (como texto) y diagnosticarlo.
- [ ] Limpiar y escribir **Parquet** (de aquí en adelante, todo se lee del Parquet).
- [ ] Agregaciones: probabilidades de título con `groupBy` sobre 1,450 simulaciones.
- [ ] Modelos con **Spark MLlib**.
- [ ] Justificar en una línea por qué Spark: 5.3 GB no caben cómodos en pandas.

### Rúbrica 4: Diagnóstico y limpieza con auditoría
**Diagnóstico (sin modificar nada):**
- [ ] Nulos por columna, distinguiendo nulos reales de marcadores como `"N/A"`, `"-"` y `""`.
- [ ] Duplicados exactos y por la llave `(id_partida, lado)`.
- [ ] Rangos imposibles: `describe()`, valores −1, duraciones menores a 5 min o mayores a 90 min, formatos de fecha.
- [ ] Consistencia entre las dos filas de un juego: una Victoria y una Derrota, y `kills_totales` igual a la suma.

**Limpieza:**
- [ ] **Decisión por columna** (tabla: columna → problema → acción → por qué). Recordar los nulos legítimos: `atakhan`/`larvas_vacio` faltantes en la fuente y coach no registrado.
- [ ] Reparar con la fila "gemela" del juego cuando se pueda (resultado, duración, fecha).
- [ ] **TABLA DE AUDITORÍA:** filtro → filas eliminadas → % acumulado descartado.
- [ ] ⭐ *Extra:* comparar contra `errores_inyectados.csv` cuántos errores de cada tipo detectamos (recall de limpieza).

**Terminado cuando:** existe el Parquet limpio, la tabla de auditoría y quedan más de 10M de filas.

### Rúbrica 5: EDA (mínimo 4 gráficas, cada una con título, ejes con unidades y LECTURA)
Candidatas (elegir 4–6):
1. [ ] **Probabilidad de título por equipo** (backtest) frente al campeón real, por ejemplo para la LEC o Worlds. *Alimenta: la decisión de patrocinio.*
2. [ ] **Win rate vs. diferencia de Elo**, real y sintético. *Alimenta: confianza en la simulación.*
3. [ ] **Duración: real vs. sintética** (histogramas superpuestos). *Alimenta: la validación de la Rúbrica 1.*
4. [ ] **Ventaja del lado azul** por año (real). *Alimenta: incluir `lado` como variable.*
5. [ ] **Cambio de meta con Jensen-Shannon** entre picks de años consecutivos por rol (real). *Alimenta: limitaciones de predecir años futuros.*
6. [ ] **Elo inicio 2026 vs. 2027** de los equipos top. *Alimenta: el pronóstico 2027.*

**Regla:** cada gráfica se guarda con `plt.savefig("docs/figuras/NN_nombre.png", dpi=150)` para la presentación.

### Rúbrica 6: Selección de variables
- [ ] Evidencia cuantitativa: JS entre P(X | Victoria) y P(X | Derrota) por variable (= información mutua), correlaciones y coeficientes del modelo.
- [ ] Razonamiento de dominio para cada variable.
- [ ] **LISTA ANTI-FUGAS** (momento: antes del juego y antes del draft):

| Variable | ¿Existe antes de predecir? | Uso |
|---|---|---|
| `elo_equipo`, `elo_rival` (y su diferencia) | Sí (Elo de inicio de temporada) | ✅ Feature |
| `lado` | Sí | ✅ Feature |
| `formato_serie`, `juego_en_serie` | Sí | ✅ Feature |
| `fase`, `ronda`, `tipo_torneo`, `region`/`liga` | Sí | ✅ Feature |
| `campeon_*` (picks) | **No** (se conocen después del draft) | ❌ Prohibida |
| `duracion_seg`, `oro_total`, `diferencia_oro`, `kills_*`, `dragones`, `heraldos`, `larvas_vacio`, `barones`, `atakhan`, `torres` | **No** (ocurren durante el juego) | ❌ Prohibida |
| `mvp` | **No** | ❌ Prohibida |
| `resultado` | Es la variable objetivo | 🎯 Target |
| `id_*`, `fecha`, `escenario` | Identificadores | ⛔ No se usan |

### Rúbrica 7: Preparación para ML y modelo
- [ ] **Split temporal:** entrenamiento con información hasta 2025, prueba con los juegos y títulos **reales de 2026**. Esto aplica a R y a S.
- [ ] **Baselines** (los de §2.5).
- [ ] Modelos en **Spark MLlib**: regresión logística, y opcionalmente un GBT para comparar.
- [ ] Métricas de clasificación: accuracy, precision, recall y F1, más log loss/Brier para las probabilidades.
- [ ] **Interpretación de negocio**, por ejemplo: "de cada 100 juegos acertamos X" o "el campeón real estuvo en nuestro top 3 en X de 21 títulos".
- [ ] Verificación de cero fugas: las variables vienen solo de la lista permitida, y el Elo de prueba es el de inicio de 2026.
- [ ] Comparación final **R vs. S vs. baselines**: tabla y conclusión sobre H1 a H3.
- [ ] Pronóstico 2027 con el enfoque ganador, más un comentario de confiabilidad basado en el backtest.

### Rúbrica 8: Presentación
- [ ] Historia: pregunta → datos → hallazgos → respuesta → limitaciones (guion en §6).
- [ ] Gráficas legibles, tomadas de `docs/figuras/`.
- [ ] Cada afirmación con su celda del notebook que la respalda.
- [ ] Duración respetada (ver la pregunta abierta P3).

---

## 4. Estructura del notebook `lolesports.ipynb`

Cada sección empieza con una celda de markdown que explica **qué** se hace y **por qué**, y termina con una celda de **conclusión de la sección**.

```
0. Portada: título, integrantes, pregunta de negocio, hipótesis
1. Base de datos
   1.1 Fuente y licencia
   1.2 Proceso de generación (método, herramientas, código)
   1.3 Validación sintético vs. real (distribuciones, KS/JS, correlaciones)
   1.4 Limitaciones
2. Pregunta de negocio y diseño del experimento
3. Configuración de Spark (y por qué Spark)
4. Diagnóstico → Limpieza → Tabla de auditoría → Parquet
5. EDA (4–6 gráficas con lectura)
6. Selección de variables + lista anti-fugas
7. Modelos: baselines, R, S, evaluación en 2026, nivel título, pronóstico 2027
8. Conclusiones y respuesta a la pregunta
Anexo: código de generación (si se requiere dentro del notebook)
```

El notebook debe **correr de inicio a fin**. La extracción de Leaguepedia tarda horas, así que en el notebook se **lee `base_real/`** ya descargada y se explica cómo se obtuvo (ver la pregunta abierta P2).

---

## 5. Ruta de trabajo (hitos)

Cada hito termina con: ✅ código funcionando, ✅ celda de conclusión en el notebook y ✅ **entrada en la Bitácora**.

| # | Hito | Rúbrica | Entregable que se documenta |
|---|---|---|---|
| M0 | Entorno listo | 3 | Captura de `prueba_spark.py` funcionando |
| M1 | Base real | 1 | Conteos y fuente (✅ ya registrado) |
| M2 | Simulación | 1 | Parámetros, decisiones y bugs corregidos (✅ ya registrado) |
| M3 | Portada, pregunta y diseño en el notebook | 2 | Celdas 0 y 2 |
| M4 | Spark: carga + diagnóstico | 3, 4 | Tabla de nulos, duplicados y rangos |
| M5 | Limpieza + auditoría + Parquet | 4 | Tabla de auditoría + recall de limpieza |
| M6 | Validación sintético vs. real | 1 | Tabla KS/JS + mapa de correlaciones |
| M7 | EDA | 5 | 4–6 figuras con lectura |
| M8 | Selección de variables | 6 | Lista anti-fugas + evidencia |
| M9 | Modelos R vs. S vs. baselines (juegos 2026) | 7 | Tabla de métricas + interpretación |
| M10 | Backtest de títulos + pronóstico 2027 | 7, 2 | Tabla de 21 títulos + favoritos 2027 |
| M11 | Conclusiones + presentación | 8 | Slides |

*Material de apoyo que falta (lo prepara Claude cuando lleguemos a M6 y M9):* una tabla de partidas reales con el **Elo de inicio de temporada** de cada equipo. El modelo R se entrena con las mismas variables que el S, y esa tabla es necesaria para ello.

---

## 6. Guion de la presentación (se llena al final con la Bitácora)

1. **El problema** (el patrocinador decide antes de saber quién gana) → §2.2
2. **Los datos:** 15 años de partidas reales y por qué se simularon 2,900 temporadas → M1, M2
3. **¿Los datos simulados se parecen a los reales?** → M6
4. **Limpieza:** qué encontramos y cuánto quitamos → M5
5. **Qué predice a un ganador** → M7, M8
6. **Real vs. simulado: quién predijo mejor 2026** → M9, M10
7. **Favoritos 2027 y qué tan confiables son** → M10
8. **Limitaciones y siguientes pasos**

---

## 7. Preguntas abiertas para el profe

- **P1.** El código de generación (`lol_dataset/*.py`), ¿basta con que esté en el repositorio o debe estar **dentro del notebook**? La rúbrica dice que solo se entregan el notebook y la presentación. *Propuesta: un Anexo en el notebook con el código comentado.*
- **P2.** ¿Es válido que el notebook lea la base ya descargada y el CSV ya generado, en lugar de re-descargar (horas) y re-generar (~8 min) en cada ejecución?
- **P3.** ¿Cuánto dura la presentación?
- **P4.** ¿Fecha de entrega?

---

## 8. Bitácora

> **Plantilla de cada entrada:**
> **Fecha · Hito · Qué hicimos · Por qué · Resultado clave (número) · Evidencia (celda/figura) · Frase para la presentación**

**2026-11-23 · Definición del tema.** Se eligió LoL Esports, con 2 filas por juego (una por equipo) y datos sucios a propósito para practicar la limpieza.

**2026-11-25 · Rúbrica.** El profe aclaró que el link y la licencia de Hugging Face/Kaggle aplican solo si se usa esa fuente. Seguimos con Leaguepedia.

**2026-11-25 · Cambio de pregunta.** Se descartó predecir con el oro al minuto 15, porque es obvio y ya existe en las transmisiones. Se eligió predecir campeones con un backtest 2026 y un pronóstico 2027.
*Frase:* "Una temporada real se juega una sola vez; para hablar de probabilidades necesitamos miles de versiones."

**2026-11-28 · Entorno.** Java 8 de 32 bits → Temurin de 64 bits. `HADOOP_HOME` mal configurado (`bin\bin`) y `hadoop.dll` fuera del PATH → corregidos. Aviso de pandas 3 con PySpark → `pandas<3`.

**2026-11-29 · M1 Base real.** 01_extraer_base_real.py: 138,841 partidas, 10,103 torneos, 453,202 registros de roster y 123,964 combinaciones de picks, desde 2011. Tardó varias horas por los límites de la API (*ratelimited*); la caché permitió reanudar.

**2026-11-29 · M2 Simulación.**
- Elo ajustado con 2023–2025: K=32, regresión=0.2, ventaja azul=30 → **65.3% de acierto** por juego, contra 52.9% de "siempre azul".
- **Problema encontrado:** un equipo tier 2 (Karmine Corp Blue) salía favorito de Worlds, porque su Elo se infló al dominar una liga que casi no juega contra tier 1. **Decisión:** calcular el Elo solo con partidas *Primary*.
- La fuerza de un equipo varía ±120 de Elo dentro de una temporada (medido con datos reales). Se usa como incertidumbre de cada simulación.
- **Bug corregido:** `id_simulacion` no coincidía entre el dataset y la clave de campeones. Después de la corrección, el campeón calculado desde el dataset coincide al 100%.
- Resultado: 15,216,316 filas, 1,450 temporadas por escenario, ~7 min, ~700 MB de RAM.
*Frase:* "Antes de modelar hay que entender los datos: el Elo nos decía que un equipo académico era candidato a campeón del mundo."
