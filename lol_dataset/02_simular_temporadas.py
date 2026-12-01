"""
PASO 2 - Simular temporadas completas de LoL profesional (Monte Carlo)
=====================================================================

Pregunta del proyecto: ¿se pueden predecir los campeones de una temporada usando datos
sintéticos generados a partir de datos reales?

Cómo funciona:
  1. ELO con todas las partidas reales desde 2011 (elo.py). Sus parámetros (K, regresión
     entre temporadas y ventaja del lado azul) se ajustan SOLO con partidas hasta 2025.
  2. Estructura de la temporada 2026 (estructura.py): títulos, equipos y formatos reales.
  3. Se juega la temporada miles de veces. En cada simulación:
       - la fuerza de cada equipo = Elo al inicio de temporada + ruido (los equipos mejoran
         o empeoran durante el año; el tamaño del ruido se mide con datos reales)
       - cada juego se decide con la probabilidad del Elo; las series Bo1/Bo3/Bo5 se juegan
         juego por juego; hay temporada regular, playoffs y clasificación a internacionales
  4. Las estadísticas de cada juego (duración, oro, kills, dragones...) se toman de una partida
     REAL con una diferencia de Elo parecida (bootstrapping con ruido), así se preservan las
     distribuciones y correlaciones reales.
  5. Los campeones del juego por rol se sortean con las tasas de pick reales de cada liga.
  6. Se inyectan errores con explicación (ensuciar.py) para la etapa de limpieza.

Dos escenarios:
  backtest_2026   usa SOLO información hasta 2025 -> se compara con los campeones reales de 2026
  pronostico_2027 usa información hasta 2026      -> favoritos para 2027

Uso:
  python lol_dataset/02_simular_temporadas.py                    # 15M filas
  python lol_dataset/02_simular_temporadas.py --filas 300000     # prueba rápida
  python lol_dataset/02_simular_temporadas.py --limpio           # sin errores

Salida (carpeta salida/):
  lol_esports_simulado.csv     el dataset (una fila por equipo por juego)
  errores_inyectados.csv       registro de cada error inyectado
  campeones_simulados.csv      campeón de cada título en cada simulación (clave de respuestas)
  campeones_reales_2026.csv    campeones reales de 2026 (para evaluar el backtest)
  elo_inicio_temporada.csv     Elo público de cada equipo al inicio de 2026 y de 2027
  parametros_modelo.json       parámetros del Elo, incertidumbre y resumen
"""

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import elo                                   # noqa: E402
import estructura                            # noqa: E402
from ensuciar import Ensuciador, TASAS       # noqa: E402

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

ROLES = ["top", "jungla", "mid", "adc", "support"]
ROL_PICKS = {"Top": "top", "Jungle": "jungla", "Mid": "mid", "Bot": "adc", "Support": "support"}
PESO_MVP_ROL = np.array([0.18, 0.22, 0.24, 0.24, 0.12])

COLUMNAS = ["id_simulacion", "escenario", "id_partida", "id_serie", "fecha", "temporada", "pais", "ciudad",
            "torneo", "liga", "region", "tipo_torneo", "fase", "ronda", "formato_serie", "juego_en_serie",
            "lado", "equipo", "rival", "elo_equipo", "elo_rival", "coach", *ROLES,
            "campeon_top", "campeon_jungla", "campeon_mid", "campeon_adc", "campeon_support",
            "resultado", "mvp", "duracion_seg", "oro_total", "diferencia_oro", "kills_equipo", "kills_totales",
            "dragones", "heraldos", "larvas_vacio", "barones", "atakhan", "torres"]

FASES = ["Temporada regular", "Fase de grupos", "Playoffs"]
RONDAS = ["Octavos de final", "Cuartos de final", "Semifinal", "Final"]


# =============================================================================
# 1. PREPARACIÓN: Elo, incertidumbre, estructura, rosters, picks, pool de estadísticas
# =============================================================================
class Escenario:
    def __init__(self, nombre, anio, anio_info, base):
        self.nombre, self.anio, self.anio_info = nombre, anio, anio_info
        b = base
        ev = b["eventos"]
        self.eventos = ev
        # --- Elo público al inicio de la temporada (con regresión a la media) ---
        fin = b["fin"][anio_info]
        rg = b["param"]["regresion"]
        ini = {t: elo.BASE + (1 - rg) * (r - elo.BASE) for t, r in fin.items()}
        origen = estructura.liga_de_equipo(ev)
        self.equipos = sorted({t for e in ev for t in e["equipos"]})
        self.idx = {t: i for i, t in enumerate(self.equipos)}
        T = len(self.equipos)
        conocido = np.array([t in ini for t in self.equipos])
        r = np.array([ini.get(t, np.nan) for t in self.equipos])
        # equipos sin historial: promedio de su liga menos 40 (los nuevos suelen ser más débiles)
        for i, t in enumerate(self.equipos):
            if not conocido[i]:
                lg = origen.get(t)
                pares = [ini[x] for x in self.equipos if origen.get(x) == lg and x in ini] if lg else []
                r[i] = (np.mean(pares) if pares else elo.BASE) - 40
        self.elo_pub = r
        self.sin_historial = [t for t, c in zip(self.equipos, conocido) if not c]
        self.liga_eq = np.array([origen.get(t, "INT") for t in self.equipos], object)
        self.sigma = b["sigma"][anio_info]
        self.ventaja = b["param"]["ventaja"]

        # --- rosters: jugadores (5 roles) + coach por equipo ---
        ros = b["rosters"]
        paginas_por_ev = [set(e["paginas"]) for e in ev]
        cand = {}
        for i_e, e in enumerate(ev):
            sub = ros[ros["OverviewPage"].isin(paginas_por_ev[i_e])]
            for (eq, slot), g in sub.groupby(["Equipo", "slot"]):
                cand.setdefault((i_e, eq, slot), list(dict.fromkeys(g["Jugador"])))
                cand.setdefault((-1, eq, slot), list(dict.fromkeys(g["Jugador"])))   # respaldo por equipo
        nombres, ini_off, cnt = [], np.zeros((len(ev), T, 6), int), np.zeros((len(ev), T, 6), int)
        for i_e in range(len(ev)):
            for t, i_t in self.idx.items():
                for s in range(6):
                    lst = cand.get((i_e, t, s)) or cand.get((-1, t, s)) or []
                    ini_off[i_e, i_t, s] = len(nombres); cnt[i_e, i_t, s] = len(lst); nombres.extend(lst)
        self.jug_nombre = np.array(nombres + [None], object)
        self.jug_ini, self.jug_n = ini_off, cnt

        # --- picks de campeones del juego del año de información ---
        pk = b["picks"]
        pk = pk[pk["Anio"] == anio_info]
        self.picks = []
        for e in ev:
            sub = pk[pk["Liga"] == e["liga_nombre"]]
            if sub.empty:
                sub = pk
            por_rol = {}
            for rol_lp, rol in ROL_PICKS.items():
                g = sub[sub["Rol"] == rol_lp].groupby("Campeon")["Partidas"].sum()
                if g.empty:
                    g = pk[pk["Rol"] == rol_lp].groupby("Campeon")["Partidas"].sum()
                por_rol[rol] = (g.index.to_numpy(object), np.cumsum(g.to_numpy(float)) / g.sum())
            self.picks.append(por_rol)

        # --- pool de partidas reales para las estadísticas (bootstrapping) ---
        pool = b["pool"]
        pool = pool[pool["anio"] == anio_info].reset_index(drop=True)
        self.pool = pool
        self.cortes = np.quantile(pool["dif_elo"], [0.2, 0.4, 0.6, 0.8])
        cubeta = np.searchsorted(self.cortes, pool["dif_elo"])
        self.pool_por_cubeta = [np.flatnonzero(cubeta == k) for k in range(5)]
        self.desfase = np.timedelta64(365 * (anio - 2026), "D")


def preparar(base_dir: Path):
    print("Cargando base real y calculando Elo...")
    p = elo.cargar_partidas(base_dir / "partidas_reales.csv")
    torneos = pd.read_csv(base_dir / "torneos.csv", low_memory=False)
    # Solo partidas de nivel "Primary" (ligas principales e internacionales). Las ligas tier 2
    # casi nunca juegan contra las tier 1, así que su Elo vive en un "pool" aparte y se infla
    # (un equipo académico que domina su liga parecería candidato a Worlds).
    nivel = p["OverviewPage"].map(torneos.set_index("OverviewPage")["Nivel"])
    p = p[nivel == "Primary"].reset_index(drop=True)
    print(f"  {len(p):,} partidas de nivel Primary para el Elo")
    mejor, tabla = elo.ajustar(p, anios_eval=(2023, 2024, 2025))   # SOLO hasta 2025
    K, RG, V = mejor["K"], mejor["regresion"], mejor["ventaja"]
    ea, er, pa, fin = elo.correr_elo(p, K, RG, V)
    print(f"  Elo: K={K}, regresión={RG}, ventaja azul={V} -> acierto {mejor['acierto']:.3f} (2023-2025)")

    # incertidumbre: cuánto cambia la fuerza de un equipo durante una temporada (equipos con >=20 juegos)
    sigma_anio = {}
    for y in range(2015, int(p["anio"].max()) + 1):
        ini = {t: elo.BASE + (1 - RG) * (r - elo.BASE) for t, r in fin[y - 1].items()}
        g = p[p["anio"] == y]
        n = g["Azul"].value_counts().add(g["Rojo"].value_counts(), fill_value=0)
        d = [fin[y][t] - ini[t] for t in n[n >= 20].index if t in ini and t in fin[y]]
        sigma_anio[y] = float(np.std(d))
    sigma = {y: float(np.mean([sigma_anio[a] for a in range(y - 3, y + 1)])) for y in (2025, 2026)}

    eventos = estructura.cupos_internacionales(estructura.construir(p, torneos))

    # pool de estadísticas: partidas reales tier 1 + internacionales con estadísticas completas
    p = p.assign(elo_azul=ea, elo_rojo=er)
    ligas_ok = set(estructura.NOMBRE_LIGA.values()) | set(estructura.LIGA_PICKS_INTER.values()) | {
        "League of Legends Championship of The Americas North", "League of Legends Championship of The Americas South",
        "League of Legends Championship of The Americas"}
    pl = p.merge(torneos[["OverviewPage", "Liga"]], on="OverviewPage", how="left")
    pl = pl[pl["Liga"].isin(ligas_ok)]
    nucleo = ["Duracion", "KillsAzul", "KillsRojo", "OroAzul", "OroRojo", "DragAzul", "DragRojo",
              "BaronAzul", "BaronRojo", "TorreAzul", "TorreRojo"]
    pl = pl.dropna(subset=nucleo)
    az = pl["azul_gana"].to_numpy() == 1

    def ganador(col):
        a, r = pl[col + "Azul"].to_numpy(float), pl[col + "Rojo"].to_numpy(float)
        return np.where(az, a, r), np.where(az, r, a)

    pool = pd.DataFrame({"anio": pl["anio"].to_numpy(), "duracion": pl["Duracion"].to_numpy(float),
                         "dif_elo": np.where(az, pl["elo_azul"] - pl["elo_rojo"], pl["elo_rojo"] - pl["elo_azul"])})
    for col, nombre in [("Kills", "kills"), ("Oro", "oro"), ("Drag", "drag"), ("Baron", "baron"),
                        ("Torre", "torre"), ("Heraldo", "heraldo"), ("Larvas", "larvas"), ("Atakhan", "atakhan")]:
        w, l_ = ganador(col)
        pool[nombre + "_g"], pool[nombre + "_p"] = w, l_

    ros = pd.read_csv(base_dir / "rosters.csv", low_memory=False)
    ros["slot"] = ros["Rol"].map(_rol_a_slot)
    ros = ros.dropna(subset=["slot", "Jugador", "Equipo"])
    ros["slot"] = ros["slot"].astype(int)
    picks = pd.read_csv(base_dir / "picks_campeones.csv")
    picks["Anio"] = pd.to_numeric(picks["Anio"], errors="coerce")

    return {"partidas": p, "eventos": eventos, "fin": fin, "sigma": sigma, "sigma_anio": sigma_anio,
            "param": {"K": K, "regresion": RG, "ventaja": V, "acierto_2023_2025": mejor["acierto"],
                      "log_loss_2023_2025": mejor["log_loss"]},
            "tabla_ajuste": tabla, "pool": pool, "rosters": ros, "picks": picks}


def _rol_a_slot(rol):
    r = str(rol).lower()
    if "coach" in r:
        return 5
    for clave, slot in (("top", 0), ("jungl", 1), ("mid", 2), ("bot", 3), ("adc", 3), ("support", 4)):
        if clave in r:
            return slot
    return np.nan


# =============================================================================
# 2. SIMULACIÓN de un lote de S temporadas (vectorizada: todas las simulaciones a la vez)
# =============================================================================
class Lote:
    def __init__(self, esc: Escenario, S, rng, sim0):
        self.e, self.S, self.rng, self.sim0 = esc, S, rng, sim0
        # fuerza real (oculta) de cada equipo en cada simulación
        self.R = esc.elo_pub[None, :] + rng.normal(0, esc.sigma, (S, len(esc.equipos)))
        self.rec = {k: [] for k in ("sim", "ev", "fase", "ronda", "ronda_txt", "bo", "juego", "azul", "rojo",
                                    "azul_gana", "serie", "frac")}
        self.n_series = 0
        self.puntos = np.zeros((S, len(esc.equipos)))      # para clasificar a internacionales
        self.campeones = []

    # ---------- una serie Bo1/Bo3/Bo5 ----------
    def serie(self, sims, A, B, bo, ev, fase, ronda, ronda_txt, frac):
        m = len(sims)
        if m == 0:
            return A, B
        rng, R, V = self.rng, self.R, self.e.ventaja
        ids = self.n_series + np.arange(m); self.n_series += m
        necesita = (bo + 1) // 2
        wa = np.zeros(m, int); wb = np.zeros(m, int)
        a_azul = rng.random(m) < 0.5
        for j in range(bo):
            act = (wa < necesita) & (wb < necesita)
            if not act.any():
                break
            azul = np.where(a_azul, A, B); rojo = np.where(a_azul, B, A)
            q = elo.prob(R[sims, azul], R[sims, rojo], V)
            gana_azul = rng.random(m) < q
            gana_a = gana_azul == a_azul
            k = np.flatnonzero(act)
            for clave, val in (("sim", sims), ("azul", azul), ("rojo", rojo), ("azul_gana", gana_azul),
                               ("serie", ids), ("frac", frac)):
                self.rec[clave].append(val[k])
            for clave, val in (("ev", ev), ("fase", fase), ("ronda", ronda), ("bo", bo), ("juego", j + 1)):
                self.rec[clave].append(np.full(len(k), val))
            self.rec["ronda_txt"].append(np.broadcast_to(np.asarray(ronda_txt, object), (m,))[k])
            wa += act & gana_a; wb += act & ~gana_a
            # el perdedor del juego elige lado en el siguiente (en datos reales 2024-26 elige azul ~60%)
            perdio_a = ~gana_a
            a_azul = np.where(rng.random(m) < 0.6, perdio_a, ~perdio_a)
        gana = wa > wb
        return np.where(gana, A, B), np.where(gana, B, A)

    # ---------- todos contra todos (posiciones fijas, equipos por simulación) ----------
    def round_robin(self, equipos_pos, vueltas, bo, ev, fase, frac_hasta, etiqueta=None):
        """equipos_pos: (S, n) ids de equipo. Devuelve victorias por posición (S, n)."""
        S, n = equipos_pos.shape
        pares = [(i, j) for _ in range(vueltas) for i in range(n) for j in range(i + 1, n)]
        orden = self.rng.permutation(len(pares))
        vict = np.zeros((S, n))
        sims = np.arange(S)
        for k, o in enumerate(orden):
            i, j = pares[o]
            frac = np.full(S, frac_hasta * k / max(len(pares), 1))
            if etiqueta is None:
                txt = "Semana %d" % (1 + int(9 * k / max(len(pares), 1)))
            else:
                txt = etiqueta
            g, _ = self.serie(sims, equipos_pos[:, i], equipos_pos[:, j], bo, ev, fase, -1, txt, frac)
            vict[:, i] += g == equipos_pos[:, i]
            vict[:, j] += g == equipos_pos[:, j]
        return vict

    # ---------- eliminación directa con siembra ----------
    def bracket(self, siembra, bo, ev, frac_desde):
        """siembra: (S, k) ids ordenados del 1° al k°. Devuelve campeón, subcampeón, semifinalistas."""
        S, k = siembra.shape
        P = 1 << (k - 1).bit_length()
        pos = _orden_siembra(P)
        cur = np.full((S, P), -1)
        for slot, s in enumerate(pos):
            if s <= k:
                cur[:, slot] = siembra[:, s - 1]
        rondas_tot = int(np.log2(P))
        semis = None
        for r in range(rondas_tot):
            quedan = cur.shape[1]
            nombre = {2: 3, 4: 2, 8: 1, 16: 0}.get(quedan, 0)
            if quedan == 4:
                semis = cur.copy()
            frac = np.full(S, frac_desde + (1 - frac_desde) * (r + 0.5) / rondas_tot)
            sig = np.full((S, quedan // 2), -1)
            for m in range(quedan // 2):
                a, b = cur[:, 2 * m], cur[:, 2 * m + 1]
                ok = (a >= 0) & (b >= 0)
                w = np.where(a >= 0, a, b)
                idx = np.flatnonzero(ok)
                if len(idx):
                    g, _ = self.serie(idx, a[idx], b[idx], bo, ev, 2, nombre, RONDAS[nombre], frac[idx])
                    w[idx] = g
                sig[:, m] = w
            if quedan == 2:
                a, b = cur[:, 0], cur[:, 1]
                return sig[:, 0], np.where(sig[:, 0] == a, b, a), semis
            cur = sig
        return cur[:, 0], cur[:, 0], semis

    # ---------- un título de liga ----------
    def liga(self, i_e):
        e = self.e.eventos[i_e]
        ids = np.array([self.e.idx[t] for t in e["equipos"]])
        pos = np.broadcast_to(ids, (self.S, len(ids)))
        v = self.round_robin(pos, e["vueltas"], e["bo_regular"], i_e, 0, 0.7)
        desempate = self.R[:, ids] * 1e-6 + self.rng.random(v.shape) * 1e-9
        orden = np.argsort(-(v + desempate), axis=1)[:, :e["k_playoffs"]]
        siembra = ids[orden]
        return self._cerrar(i_e, *self.bracket(siembra, e["bo_playoffs"], i_e, 0.72))

    # ---------- un internacional ----------
    def internacional(self, i_e):
        e = self.e.eventos[i_e]
        S = self.S
        cols = []
        for lg, c in e["cupos"].items():                    # los mejores de cada liga SIMULADA
            ids = np.flatnonzero(self.e.liga_eq == lg)
            score = self.puntos[:, ids] + self.e.elo_pub[ids] * 1e-4 + self.rng.random((S, len(ids))) * 1e-6
            cols.append(ids[np.argsort(-score, axis=1)[:, :c]])
        for t in e["invitados"]:
            cols.append(np.full((S, 1), self.e.idx[t]))
        participantes = np.concatenate(cols, axis=1)
        n = participantes.shape[1]
        k = e["k_playoffs"]
        G = k // 2
        perm = np.argsort(self.rng.random((S, n)), axis=1)
        mezcla = np.take_along_axis(participantes, perm, axis=1)
        ganadores, segundos = [], []
        for g in range(G):
            pos = mezcla[:, g::G]
            v = self.round_robin(pos, 1, e["bo_regular"], i_e, 1, 0.5, etiqueta="Grupo " + "ABCDEFGH"[g])
            v = v + self.R[np.arange(S)[:, None], pos] * 1e-6
            o = np.argsort(-v, axis=1)
            ganadores.append(np.take_along_axis(pos, o[:, :1], 1)); segundos.append(np.take_along_axis(pos, o[:, 1:2], 1))
        siembra = np.concatenate(ganadores + segundos[::-1], axis=1)
        return self._cerrar(i_e, *self.bracket(siembra, e["bo_playoffs"], i_e, 0.55))

    def _cerrar(self, i_e, campeon, sub, semis):
        S = self.S
        e = self.e.eventos[i_e]
        if e["liga"] != "INT":
            fila = np.arange(S)
            self.puntos[fila, campeon] += 10
            self.puntos[fila, sub] += 6
            if semis is not None:
                for c in range(semis.shape[1]):
                    ok = semis[:, c] >= 0
                    self.puntos[fila[ok], semis[ok, c]] += 3
        self.campeones.append(pd.DataFrame({
            "id_simulacion": self.sim0 + np.arange(S), "escenario": self.e.nombre, "titulo": e["titulo"],
            "campeon": np.array(self.e.equipos, object)[campeon],
            "subcampeon": np.array(self.e.equipos, object)[sub]}))

    def temporada(self):
        for i_e, e in enumerate(self.e.eventos):
            (self.internacional if e["liga"] == "INT" else self.liga)(i_e)
        return {k: np.concatenate(v) for k, v in self.rec.items()}, pd.concat(self.campeones, ignore_index=True)


def _orden_siembra(P):
    """Orden estándar de un bracket: para 8 -> [1, 8, 4, 5, 2, 7, 3, 6]."""
    orden = [1]
    while len(orden) < P:
        m = 2 * len(orden) + 1
        orden = [x for s in orden for x in (s, m - s)]
    return orden


# =============================================================================
# 3. DE JUEGOS SIMULADOS A FILAS DEL DATASET
# =============================================================================
def a_filas(rec, esc: Escenario, rng, id_juego0, id_serie0, sim0):
    n = len(rec["sim"])
    ev = rec["ev"]
    E = esc.eventos
    azul, rojo, az_g = rec["azul"], rec["rojo"], rec["azul_gana"].astype(bool)
    gan = np.where(az_g, azul, rojo); per = np.where(az_g, rojo, azul)

    # ---- estadísticas: partida real con diferencia de Elo parecida ----
    dif = esc.elo_pub[gan] - esc.elo_pub[per]
    cub = np.searchsorted(esc.cortes, dif)
    fila_pool = np.empty(n, int)
    for k in range(5):
        m = np.flatnonzero(cub == k)
        cand = esc.pool_por_cubeta[k]
        fila_pool[m] = cand[rng.integers(0, len(cand), len(m))]
    P = esc.pool.iloc[fila_pool]
    dur = np.maximum(np.round(P["duracion"].to_numpy() * 60 + rng.normal(0, 20, n)), 600).astype(int)
    oro_g = np.round(P["oro_g"].to_numpy() * rng.normal(1, 0.015, n)).astype(int)
    oro_p = np.round(P["oro_p"].to_numpy() * rng.normal(1, 0.015, n)).astype(int)

    def lado(g_col, p_col):
        g, p = P[g_col].to_numpy(), P[p_col].to_numpy()
        return np.where(az_g, g, p), np.where(az_g, p, g)

    # ---- datos por juego ----
    eventos_txt = lambda clave: np.array([E[i][clave] for i in range(len(E))], object)[ev]  # noqa: E731
    inicio = np.array([E[i]["inicio"] for i in range(len(E))], "datetime64[D]")[ev] + esc.desfase
    dias = np.array([(E[i]["fin"] - E[i]["inicio"]).days for i in range(len(E))])[ev]
    fecha = inicio + np.floor(rec["frac"] * dias).astype("timedelta64[D]")

    filas = 2 * n

    def dos(a, b):
        out = np.empty(filas, dtype=object if a.dtype == object or b.dtype == object else np.result_type(a, b))
        out[0::2] = a; out[1::2] = b
        return out

    def rep(x):
        return np.repeat(x, 2)

    eq = dos(azul, rojo); riv = dos(rojo, azul)
    nom = np.array(esc.equipos, object)
    d = {}
    d["id_simulacion"] = rep(sim0 + rec["sim"])
    d["escenario"] = np.full(filas, esc.nombre, object)
    d["id_partida"] = rep(id_juego0 + np.arange(n))
    _, serie_local = np.unique(rec["sim"].astype(np.int64) * 10**7 + rec["serie"], return_inverse=True)
    d["id_serie"] = rep(id_serie0 + serie_local)
    d["fecha"] = rep(np.datetime_as_string(fecha, unit="D").astype(object))
    d["temporada"] = np.full(filas, esc.anio)
    d["pais"] = rep(eventos_txt("pais")); d["ciudad"] = rep(eventos_txt("ciudad"))
    d["torneo"] = rep(np.char.add(eventos_txt("titulo").astype(str), f" {esc.anio}").astype(object))
    d["liga"] = rep(eventos_txt("liga_nombre")); d["region"] = rep(eventos_txt("region"))
    d["tipo_torneo"] = rep(eventos_txt("tipo"))
    d["fase"] = rep(np.array(FASES, object)[rec["fase"]])
    d["ronda"] = rep(rec["ronda_txt"])
    d["formato_serie"] = rep(np.char.add("Bo", rec["bo"].astype(str)).astype(object))
    d["juego_en_serie"] = rep(rec["juego"])
    d["lado"] = np.tile(np.array(["Azul", "Rojo"], object), n)
    d["equipo"] = nom[eq]; d["rival"] = nom[riv]
    d["elo_equipo"] = np.round(esc.elo_pub[eq]).astype(int); d["elo_rival"] = np.round(esc.elo_pub[riv]).astype(int)

    # ---- jugadores y coach ----
    ev2 = rep(ev)
    u = rng.random((filas, 6))
    cnt = esc.jug_n[ev2, eq]; ini = esc.jug_ini[ev2, eq]
    idx = np.where(cnt > 0, ini + np.floor(u * np.maximum(cnt, 1)).astype(int), len(esc.jug_nombre) - 1)
    jug = esc.jug_nombre[idx]
    for s, col in enumerate(ROLES):
        d[col] = jug[:, s]
    d["coach"] = jug[:, 5]

    # ---- campeones del juego (sin repetir campeón en el mismo rol dentro de un juego) ----
    for col in ROLES:
        ca, cr = np.empty(n, object), np.empty(n, object)
        for i_e in np.unique(ev):
            m = np.flatnonzero(ev == i_e)
            champs, cum = esc.picks[i_e][col]
            x = np.minimum(np.searchsorted(cum, rng.random(len(m))), len(champs) - 1)
            y = np.minimum(np.searchsorted(cum, rng.random(len(m))), len(champs) - 1)
            for _ in range(6):
                rep_ = x == y
                if not rep_.any():
                    break
                y[rep_] = np.minimum(np.searchsorted(cum, rng.random(rep_.sum())), len(champs) - 1)
            ca[m], cr[m] = champs[x], champs[y]
        d["campeon_" + col] = dos(ca, cr)

    d["resultado"] = np.where(dos(az_g, ~az_g), "Victoria", "Derrota").astype(object)
    rol_mvp = rng.choice(5, size=n, p=PESO_MVP_ROL)
    del_ganador = rng.random(n) < 0.92
    fila_mvp = 2 * np.arange(n) + np.where(az_g == del_ganador, 0, 1)
    d["mvp"] = rep(jug[fila_mvp, rol_mvp])

    d["duracion_seg"] = rep(dur)
    oa, orr = np.where(az_g, oro_g, oro_p), np.where(az_g, oro_p, oro_g)
    d["oro_total"] = dos(oa, orr); d["diferencia_oro"] = dos(oa - orr, orr - oa)
    ka, kr = lado("kills_g", "kills_p")
    d["kills_equipo"] = dos(ka, kr).astype(int); d["kills_totales"] = rep(ka + kr).astype(int)
    for col, base in (("dragones", "drag"), ("barones", "baron"), ("torres", "torre")):
        a, b = lado(base + "_g", base + "_p"); d[col] = dos(a, b).astype(int)
    for col, base in (("heraldos", "heraldo"), ("larvas_vacio", "larvas"), ("atakhan", "atakhan")):
        a, b = lado(base + "_g", base + "_p")
        d[col] = pd.array(np.where(np.isnan(dos(a, b).astype(float)), np.nan, dos(a, b).astype(float)), dtype="Float64").astype("Int64")
    return pd.DataFrame(d)[COLUMNAS]


# =============================================================================
# 4. PROGRAMA PRINCIPAL
# =============================================================================
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--filas", type=int, default=15_000_000, help="Filas mínimas a generar (def. 15,000,000)")
    ap.add_argument("--base", default="base_real")
    ap.add_argument("--salida", default="salida")
    ap.add_argument("--lote", type=int, default=50, help="Simulaciones por lote (memoria). Def. 50")
    ap.add_argument("--limpio", action="store_true", help="No inyectar errores")
    ap.add_argument("--semilla", type=int, default=2026)
    args = ap.parse_args()

    base = preparar(Path(args.base))
    esc = [Escenario("backtest_2026", 2026, 2025, base), Escenario("pronostico_2027", 2027, 2026, base)]
    for e in esc:
        print(f"  {e.nombre}: {len(e.equipos)} equipos, sigma={e.sigma:.0f}, sin historial: {len(e.sin_historial)}")

    out = Path(args.salida); out.mkdir(parents=True, exist_ok=True)
    rutas = {k: out / v for k, v in {"csv": "lol_esports_simulado.csv", "log": "errores_inyectados.csv",
                                     "camp": "campeones_simulados.csv"}.items()}
    for r in rutas.values():
        if r.exists():
            r.unlink()

    # archivos de apoyo
    pd.DataFrame([{"titulo": e["titulo"], "liga": e["liga"], "campeon_real_2026": e["campeon_real_2026"]}
                  for e in base["eventos"]]).to_csv(out / "campeones_reales_2026.csv", index=False, encoding="utf-8")
    pd.DataFrame({"equipo": esc[0].equipos, "liga": esc[0].liga_eq, "elo_inicio_2026": np.round(esc[0].elo_pub),
                  "elo_inicio_2027": np.round([esc[1].elo_pub[esc[1].idx[t]] for t in esc[0].equipos])}
                 ).sort_values("elo_inicio_2026", ascending=False).to_csv(out / "elo_inicio_temporada.csv", index=False, encoding="utf-8")

    tasa_dup = 0 if args.limpio else TASAS["duplicado_exacto"] + TASAS["casi_duplicado"]
    ens = Ensuciador(np.random.default_rng([args.semilla, 999]))
    escritas, lote_i, id_juego, id_serie, id_sim = 0, 0, 1, 1, 1
    conteo_sims = {e.nombre: 0 for e in esc}
    t0 = time.time()
    # se alternan escenarios para que ambos tengan el mismo número de simulaciones
    while escritas < args.filas or lote_i % 2 == 1:
        e = esc[lote_i % 2]
        rng = np.random.default_rng([args.semilla, lote_i])
        rec, camp = Lote(e, args.lote, rng, id_sim).temporada()
        df = a_filas(rec, e, rng, id_juego, id_serie, id_sim)
        id_juego += len(df) // 2; id_serie = int(df["id_serie"].max()) + 1; id_sim += args.lote
        conteo_sims[e.nombre] += args.lote
        if not args.limpio:
            ens.rng = rng
            n_dup = int(round(len(df) * tasa_dup))
            df = ens.aplicar(df)
            df = ens.duplicar(df, n_dup)
            ens.sacar_log().to_csv(rutas["log"], mode="a", header=lote_i == 0, index=False, encoding="utf-8")
        df.to_csv(rutas["csv"], mode="a", header=lote_i == 0, index=False, encoding="utf-8")
        camp.to_csv(rutas["camp"], mode="a", header=lote_i == 0, index=False, encoding="utf-8")
        escritas += len(df); lote_i += 1
        vel = escritas / (time.time() - t0)
        print(f"  {escritas:>12,} filas | simulaciones {conteo_sims} | {vel:,.0f} filas/s", end="\r")
    print()

    resumen = {"filas": escritas, "simulaciones": conteo_sims, "segundos": round(time.time() - t0, 1),
               "elo": base["param"], "sigma_por_escenario": {e.nombre: e.sigma for e in esc},
               "sigma_por_anio": base["sigma_anio"],
               "equipos_sin_historial": {e.nombre: e.sin_historial for e in esc},
               "titulos": [{k: (str(v) if k in ("inicio", "fin") else v) for k, v in ev.items() if k != "paginas"}
                           for ev in base["eventos"]],
               "errores_inyectados": {} if args.limpio else ens.conteo, "parametros": vars(args)}
    (out / "parametros_modelo.json").write_text(json.dumps(resumen, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    print(f"Listo: {rutas['csv']} ({rutas['csv'].stat().st_size / 1e9:.2f} GB, {escritas:,} filas) "
          f"en {resumen['segundos'] / 60:.1f} min")


if __name__ == "__main__":
    main()
