"""
Ensuciar el dataset con errores que tienen explicación de negocio.

Cada error inyectado se registra (id_partida, lado, columna, tipo, valor original, valor sucio)
para que después puedas medir qué tan bien los detectó tu limpieza.

Importante: aplicar() espera las filas en pares (2i = azul, 2i+1 = rojo de la misma partida).
"""

import numpy as np
import pandas as pd

ROLES = ["top", "jungla", "mid", "adc", "support"]
CAMPEONES = ["campeon_top", "campeon_jungla", "campeon_mid", "campeon_adc", "campeon_support"]
ESTADISTICAS = ["oro_total", "diferencia_oro", "kills_equipo", "kills_totales",
                "dragones", "heraldos", "larvas_vacio", "barones", "atakhan", "torres"]

CATALOGO_ERRORES = {
    "partida_cancelada": "Remake o partida cancelada en los primeros minutos (bug, desconexión); no hay ganador.",
    "ambos_ganadores": "El resultado se corrigió por decisión arbitral y la corrección no se propagó a los dos registros.",
    "caida_feed": "Se cayó el sistema de captura de estadísticas: la partida existe pero sin estadísticas.",
    "pausa_tecnica": "Se registró el tiempo real (incluye pausas por fallas de periféricos/red) y no el reloj del juego.",
    "duracion_en_minutos": "Un proveedor reporta la duración en minutos en lugar de segundos.",
    "kills_desincronizadas": "kills_totales se tomó de un snapshot anterior al final de la partida.",
    "centinela_-1": "El sistema usa -1 como valor centinela para 'sin dato'.",
    "oro_formato_regional": "Exportado desde una hoja de cálculo con separador de miles regional.",
    "resultado_variante": "Integración de varias fuentes: cada una escribe el resultado distinto.",
    "fecha_formato_regional": "Cada liga regional reporta la fecha en su formato local.",
    "texto_sucio": "Captura manual: espacios extra o mayúsculas/minúsculas inconsistentes.",
    "vacio": "Registro manual incompleto (celda vacía).",
    "marcador_nulo": "Cada operador marca 'sin dato' distinto (N/A, -, ?, null, desconocido).",
    "duplicado_exacto": "El feed reenvió el registro y se ingirió dos veces.",
    "casi_duplicado": "El mismo registro llegó de otro proveedor con la fecha en otro formato.",
}

TASAS = {  # proporción de partidas / filas / celdas afectadas
    "partida_cancelada": 0.0010, "ambos_ganadores": 0.0005, "caida_feed": 0.0040,
    "pausa_tecnica": 0.0015, "duracion_en_minutos": 0.0050, "kills_desincronizadas": 0.0040,
    "centinela_-1": 0.0030, "oro_formato_regional": 0.0050, "resultado_variante": 0.0600,
    "fecha_formato_regional": 0.0800, "texto_sucio": 0.0200, "vacio": 0.0100,
    "marcador_nulo": 0.0050, "duplicado_exacto": 0.0200, "casi_duplicado": 0.0050,
}
MESES = np.array(["", "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"], object)


class Ensuciador:
    def __init__(self, rng):
        self.rng = rng
        self.log = []
        self.conteo = {k: 0 for k in CATALOGO_ERRORES}

    def _registrar(self, df, filas, columna, tipo, original, nuevo):
        if len(filas) == 0:
            return
        self.conteo[tipo] += len(filas)
        self.log.append(pd.DataFrame({
            "id_partida": df["id_partida"].to_numpy()[filas], "lado": df["lado"].to_numpy()[filas],
            "columna": columna, "tipo_error": tipo,
            "valor_original": pd.Series(original, dtype=object).astype(str).to_numpy(),
            "valor_sucio": pd.Series(nuevo, dtype=object).astype(str).to_numpy()}))

    def _juegos(self, df, tasa):
        """Filas (ambos lados) de una muestra de partidas."""
        n = len(df) // 2
        juegos = np.flatnonzero(self.rng.random(n) < tasa)
        return juegos, np.sort(np.concatenate([2 * juegos, 2 * juegos + 1]))

    def _filas(self, n, tasa):
        return np.flatnonzero(self.rng.random(n) < tasa)

    def _set(self, df, filas, col, valores, tipo):
        orig = df[col].to_numpy(dtype=object, copy=True)[filas]
        vals = np.broadcast_to(np.asarray(valores, dtype=object), (len(filas),)) if np.ndim(valores) == 0 else valores
        arr = df[col].to_numpy(dtype=object, copy=True)
        arr[filas] = vals
        df[col] = arr
        self._registrar(df, filas, col, tipo, orig, vals)

    def aplicar(self, df: pd.DataFrame) -> pd.DataFrame:
        rng, T = self.rng, TASAS
        # todo pasa a texto/objeto para poder meter valores "sucios"
        df = df.astype(object).where(df.notna(), None)
        n = len(df)

        # --- eventos a nivel partida (afectan a los dos lados) ---
        _, f = self._juegos(df, T["partida_cancelada"])
        self._set(df, f, "resultado", np.where(rng.random(len(f)) < 0.5, None, "Remake").astype(object), "partida_cancelada")
        dur = np.repeat(rng.integers(60, 300, len(f) // 2), 2).astype(object)
        arr = df["duracion_seg"].to_numpy(object, copy=True); arr[f] = dur; df["duracion_seg"] = arr
        for col in ESTADISTICAS + ["mvp"]:
            arr = df[col].to_numpy(object, copy=True)
            arr[f] = [None if (v is None or col == "mvp") else 0 for v in arr[f]]
            df[col] = arr
        cancel = set(f.tolist())

        juegos, _ = self._juegos(df, T["ambos_ganadores"])
        f = np.array([2 * j + (df["resultado"].iat[2 * j] == "Victoria") for j in juegos], dtype=int)
        f = f[[x not in cancel for x in f]] if len(f) else f
        self._set(df, f, "resultado", "Victoria", "ambos_ganadores")

        _, f = self._juegos(df, T["caida_feed"])
        f = f[[x not in cancel for x in f]] if len(f) else f
        for col in ESTADISTICAS:
            arr = df[col].to_numpy(object, copy=True); arr[f] = None; df[col] = arr
        self._registrar(df, f, "[estadisticas]", "caida_feed", [""] * len(f), [""] * len(f))

        _, f = self._juegos(df, T["pausa_tecnica"])
        f = f[[x not in cancel for x in f]] if len(f) else f
        pausa = np.repeat(rng.integers(20 * 60, 70 * 60, len(f) // 2 + 1), 2)[:len(f)]
        self._set(df, f, "duracion_seg", (df["duracion_seg"].to_numpy(object, copy=True)[f].astype(int) + pausa).astype(object), "pausa_tecnica")

        _, f = self._juegos(df, T["duracion_en_minutos"])
        f = f[[x not in cancel for x in f]] if len(f) else f
        mins = np.array([f"{int(v) / 60:.1f}" for v in df["duracion_seg"].to_numpy(object, copy=True)[f]], dtype=object)
        self._set(df, f, "duracion_seg", mins, "duracion_en_minutos")

        # --- errores por fila ---
        kt = df["kills_totales"].to_numpy(object, copy=True)
        f = np.array([x for x in self._filas(n, T["kills_desincronizadas"]) if kt[x] not in (None, 0)], dtype=int)
        self._set(df, f, "kills_totales", np.array([max(0, int(kt[x]) - int(rng.integers(1, 6))) for x in f], dtype=object), "kills_desincronizadas")

        for col in ["kills_equipo", "dragones", "barones", "torres", "oro_total"]:
            v = df[col].to_numpy(object, copy=True)
            f = np.array([x for x in self._filas(n, T["centinela_-1"] / 5) if v[x] is not None], dtype=int)
            self._set(df, f, col, -1, "centinela_-1")

        v = df["oro_total"].to_numpy(object, copy=True)
        f = np.array([x for x in self._filas(n, T["oro_formato_regional"]) if v[x] not in (None, -1)], dtype=int)
        sep = np.where(rng.random(len(f)) < 0.5, ",", ".")
        self._set(df, f, "oro_total", np.array([f"{int(v[x]):,}".replace(",", s) for x, s in zip(f, sep)], dtype=object), "oro_formato_regional")

        r = df["resultado"].to_numpy(object, copy=True)
        f = np.array([x for x in self._filas(n, T["resultado_variante"]) if r[x] in ("Victoria", "Derrota")], dtype=int)
        var_v = np.array(["victoria", "VICTORIA", "W", "Win", "1", "Victoria "], object)
        var_d = np.array(["derrota", "DERROTA", "L", "Loss", "0", "Derrota "], object)
        k = rng.integers(0, 6, len(f))
        self._set(df, f, "resultado", np.where(r[f] == "Victoria", var_v[k], var_d[k]), "resultado_variante")

        f = self._filas(n, T["fecha_formato_regional"])
        orig = df["fecha"].to_numpy(object, copy=True)[f]
        nuevas = formatear_fecha(orig, df["region"].to_numpy(object, copy=True)[f])
        cambia = nuevas != orig            # regiones sin formato propio se quedan en ISO
        self._set(df, f[cambia], "fecha", nuevas[cambia], "fecha_formato_regional")

        for col in ["equipo", "rival", "torneo", "coach", *ROLES, *CAMPEONES]:
            v = df[col].to_numpy(object, copy=True)
            f = np.array([x for x in self._filas(n, T["texto_sucio"] / 3) if isinstance(v[x], str)], dtype=int)
            modo = rng.integers(0, 4, len(f))
            nuevo = [s + "  " if m == 0 else " " + s if m == 1 else s.upper() if m == 2 else s.lower()
                     for s, m in zip(v[f], modo)]
            self._set(df, f, col, np.array(nuevo, dtype=object), "texto_sucio")

        for col in ["pais", "ciudad", "coach", "mvp", "fecha", "duracion_seg", "kills_equipo", "fase", *ROLES]:
            v = df[col].to_numpy(object, copy=True)
            f = np.array([x for x in self._filas(n, T["vacio"] / 4) if v[x] is not None], dtype=int)
            self._set(df, f, col, "", "vacio")
            v = df[col].to_numpy(object, copy=True)
            f = np.array([x for x in self._filas(n, T["marcador_nulo"] / 4) if v[x] not in (None, "")], dtype=int)
            marca = np.array(["N/A", "-", "?", "null", "desconocido"], object)[rng.integers(0, 5, len(f))]
            self._set(df, f, col, marca, "marcador_nulo")

        # --- duplicados (se agregan al final del bloque) ---
        return df

    def duplicar(self, df, n_dup):
        rng = self.rng
        n_casi = int(round(n_dup * TASAS["casi_duplicado"] / (TASAS["casi_duplicado"] + TASAS["duplicado_exacto"])))
        idx = rng.integers(0, len(df), n_dup)
        dup = df.iloc[idx].copy()
        casi = np.arange(n_casi)
        fechas = dup["fecha"].to_numpy(object, copy=True)
        nuevas = formatear_fecha(fechas[casi], dup["region"].to_numpy(object, copy=True)[casi], forzar=True)
        fechas[casi] = nuevas; dup["fecha"] = fechas
        dup = dup.reset_index(drop=True)
        self._registrar(dup, np.arange(n_casi, n_dup), "*", "duplicado_exacto",
                        [""] * (n_dup - n_casi), [""] * (n_dup - n_casi))
        self._registrar(dup, casi, "fecha", "casi_duplicado", df["fecha"].to_numpy(object, copy=True)[idx[casi]], nuevas)
        out = pd.concat([df, dup], ignore_index=True)
        return out.iloc[rng.permutation(len(out))].reset_index(drop=True)

    def sacar_log(self):
        log = pd.concat(self.log, ignore_index=True) if self.log else pd.DataFrame()
        self.log = []
        return log


def formatear_fecha(fechas, regiones, forzar=False):
    """ISO 'YYYY-MM-DD' -> formato según la región. Valores no ISO se dejan igual."""
    out = np.array(fechas, dtype=object)
    for i, (f, r) in enumerate(zip(fechas, regiones)):
        if not (isinstance(f, str) and len(f) == 10 and f[4] == "-"):
            continue
        a, m, d = f[:4], f[5:7], f[8:10]
        rr = (r or "").lower()
        if any(k in rr for k in ("europe", "emea", "brazil", "latin", "turkey", "cis", "oceania")):
            out[i] = f"{d}/{m}/{a}"
        elif "north america" in rr:
            out[i] = f"{m}/{d}/{a}"
        elif any(k in rr for k in ("korea", "china", "japan", "pcs", "vietnam", "taiwan", "asia")):
            out[i] = f"{a}/{m}/{d}"
        elif "international" in rr or forzar:
            out[i] = f"{int(d)} {MESES[int(m)]} {a}"
    return out
