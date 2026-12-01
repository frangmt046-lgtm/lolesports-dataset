"""
Elo para equipos de LoL profesional.

Idea: cada equipo tiene un número (rating). Antes de una partida, la probabilidad de que
A le gane a B es
        P(A gana) = 1 / (1 + 10 ** (-(R_A - R_B + ventaja_azul_si_A_es_azul) / 400))
Después de la partida, el ganador sube y el perdedor baja K * (resultado - probabilidad).
Ganarle a un equipo fuerte da muchos puntos; ganarle a uno débil, pocos.

Entre temporadas cada rating "regresa" una parte hacia 1500, porque los rosters cambian.
"""

import numpy as np
import pandas as pd

BASE = 1500.0


def cargar_partidas(ruta_csv):
    p = pd.read_csv(ruta_csv, low_memory=False)
    p["Fecha"] = pd.to_datetime(p["Fecha"], errors="coerce")
    p = p.dropna(subset=["Fecha", "Azul", "Rojo", "Ganador"])
    p = p[(p["Ganador"] == p["Azul"]) | (p["Ganador"] == p["Rojo"])]
    p = p.sort_values(["Fecha", "IdSerie", "JuegoEnSerie"]).reset_index(drop=True)
    p["anio"] = p["Fecha"].dt.year
    p["azul_gana"] = (p["Ganador"] == p["Azul"]).astype(int)
    return p


def prob(ra, rb, ventaja):
    return 1.0 / (1.0 + 10.0 ** (-(ra - rb + ventaja) / 400.0))


def correr_elo(p, K=32.0, regresion=0.3, ventaja=20.0, hasta_anio=None):
    """Recorre las partidas en orden. Devuelve:
       - elo_azul, elo_rojo: rating ANTES de cada partida (lo que se sabía al momento)
       - p_azul: probabilidad que el Elo le daba al azul
       - fin: {anio: {equipo: rating al terminar ese año}}"""
    azul, rojo, gana, anios = p["Azul"].to_numpy(), p["Rojo"].to_numpy(), p["azul_gana"].to_numpy(), p["anio"].to_numpy()
    r = {}
    n = len(p)
    ea, er, pa = np.empty(n), np.empty(n), np.empty(n)
    fin = {}
    anio_actual = anios[0] if n else None
    for i in range(n):
        if anios[i] != anio_actual:                      # cambio de temporada
            fin[int(anio_actual)] = dict(r)
            for k in r:
                r[k] = BASE + (1 - regresion) * (r[k] - BASE)
            anio_actual = anios[i]
            if hasta_anio is not None and anio_actual > hasta_anio:
                break
        a, b = azul[i], rojo[i]
        ra, rb = r.get(a, BASE), r.get(b, BASE)
        q = prob(ra, rb, ventaja)
        ea[i], er[i], pa[i] = ra, rb, q
        delta = K * (gana[i] - q)
        r[a] = ra + delta
        r[b] = rb - delta
    else:
        if n:
            fin[int(anio_actual)] = dict(r)
    return ea, er, pa, fin


def log_loss(y, q):
    q = np.clip(q, 1e-6, 1 - 1e-6)
    return float(-np.mean(y * np.log(q) + (1 - y) * np.log(1 - q)))


def ajustar(p, anios_eval=(2023, 2024, 2025), rejilla=None):
    """Busca K, regresión y ventaja azul que minimizan el log loss en los años de evaluación.
    Solo usa partidas hasta el último año de evaluación (no ve el futuro)."""
    rejilla = rejilla or {"K": [16, 24, 32, 40, 48], "regresion": [0.2, 0.35, 0.5], "ventaja": [10, 20, 30, 40, 50]}
    sub = p[p["anio"] <= max(anios_eval)]
    mask = sub["anio"].isin(anios_eval).to_numpy()
    y = sub["azul_gana"].to_numpy()[mask]
    mejor, filas = None, []
    for K in rejilla["K"]:
        for rg in rejilla["regresion"]:
            for v in rejilla["ventaja"]:
                _, _, q, _ = correr_elo(sub, K, rg, v)
                ll = log_loss(y, q[mask])
                acc = float(np.mean((q[mask] > 0.5) == y))
                filas.append({"K": K, "regresion": rg, "ventaja": v, "log_loss": ll, "acierto": acc})
                if mejor is None or ll < mejor["log_loss"]:
                    mejor = filas[-1]
    return mejor, pd.DataFrame(filas)
