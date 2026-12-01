"""
PASO 1 - Extraer la base REAL desde Leaguepedia (lol.fandom.com)
=================================================================

Descarga, usando la API pública de Leaguepedia (tablas "Cargo"):

  1. Torneos        -> nombre, liga, región, país, sede, fechas, nivel, split, si es oficial
  2. Rosters        -> qué jugadores (y coaches) estuvieron en cada equipo, en cada torneo
  3. Partidas reales-> cada juego real: equipos, ganador, serie, duración, kills, dragones...
                       Con ellas se calcula el Elo de cada equipo y se entrena el modelo.
  4. Picks          -> cuántas veces se usó cada campeón del juego por rol, año y liga

Resultado (carpeta base_real/):
  torneos.csv, rosters.csv, partidas_reales.csv, picks_campeones.csv, calibracion.json

Uso:
  python 01_extraer_base_real.py                      # todo desde 2011
  python 01_extraer_base_real.py --desde 2018         # solo desde 2018 (más rápido)
  python 01_extraer_base_real.py --oracle 2024_LoL_esports_match_data_from_OraclesElixir.csv

Notas:
  * Tarda (de 10 a 40 min) porque la API entrega 500 filas por consulta y hay que
    esperar entre consultas para no saturar el sitio. Si se corta, vuelve a correrlo:
    las páginas ya descargadas quedan en base_real/_cache y no se vuelven a pedir.
  * Si Leaguepedia te bloquea por exceso de consultas ("ratelimited"), el script espera
    y reintenta solo. Si pasa mucho, puedes crear un "bot password" en
    https://lol.fandom.com/wiki/Special:BotPasswords y ponerlo en las variables de
    entorno LP_USUARIO y LP_PASSWORD; con sesión iniciada los límites son más altos.

Requisitos: pip install requests pandas
"""

import argparse
import hashlib
import json
import os
import sys
import time
from pathlib import Path

import pandas as pd
import requests

API = "https://lol.fandom.com/api.php"
UA = "BigData-Escuela-ProyectoFinal/1.0 (script educativo; extraccion de catalogos)"
LIMITE = 500           # máximo de filas por consulta que permite la API
PAUSA = 1.5            # segundos entre consultas (sé amable con el sitio)

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


# ----------------------------------------------------------------------------
# Cliente mínimo de la API Cargo
# ----------------------------------------------------------------------------
class Leaguepedia:
    def __init__(self, cache_dir: Path):
        self.s = requests.Session()
        self.s.headers["User-Agent"] = UA
        self.cache = cache_dir
        self.cache.mkdir(parents=True, exist_ok=True)
        usuario, pwd = os.environ.get("LP_USUARIO"), os.environ.get("LP_PASSWORD")
        if usuario and pwd:
            self._login(usuario, pwd)

    def _login(self, usuario, pwd):
        r = self.s.get(API, params={"action": "query", "meta": "tokens",
                                    "type": "login", "format": "json"}, timeout=60)
        token = r.json()["query"]["tokens"]["logintoken"]
        r = self.s.post(API, data={"action": "login", "lgname": usuario, "lgpassword": pwd,
                                   "lgtoken": token, "format": "json"}, timeout=60)
        print("Login:", r.json().get("login", {}).get("result"))

    def _pedir(self, params):
        """Hace una consulta con reintentos y espera progresiva."""
        espera = 10
        for intento in range(12):
            try:
                r = self.s.get(API, params=params, timeout=90)
                data = r.json()
            except Exception as e:  # red caída, JSON inválido, etc.
                print(f"   error de red ({e}); reintento en {espera}s")
                time.sleep(espera); espera = min(espera * 2, 300); continue
            if "error" in data:
                codigo = data["error"].get("code", "")
                if "ratelimit" in codigo:
                    print(f"   Leaguepedia pidió esperar (ratelimited); reintento en {espera}s")
                    time.sleep(espera); espera = min(espera * 2, 300); continue
                raise RuntimeError(f"Error de la API: {data['error']}")
            return [fila["title"] for fila in data.get("cargoquery", [])]
        raise RuntimeError("Demasiados reintentos; corre el script más tarde (se reanuda).")

    def consulta(self, nombre, tables, fields, where="", join_on="", order_by="", group_by=""):
        """Descarga TODAS las páginas de una consulta, guardando cada página en caché.
        El nombre del caché incluye una huella de la consulta: si cambias los campos,
        no se mezclan páginas viejas con nuevas."""
        huella = hashlib.md5(f"{tables}|{fields}|{where}|{join_on}|{order_by}|{group_by}".encode()).hexdigest()[:8]
        filas, offset = [], 0
        while True:
            archivo = self.cache / f"{nombre}_{huella}_{offset:07d}.json"
            if archivo.exists():
                pagina = json.loads(archivo.read_text(encoding="utf-8"))
            else:
                params = {"action": "cargoquery", "format": "json", "tables": tables,
                          "fields": fields, "where": where, "join_on": join_on,
                          "order_by": order_by, "group_by": group_by, "limit": LIMITE, "offset": offset}
                pagina = self._pedir({k: v for k, v in params.items() if v != ""})
                archivo.write_text(json.dumps(pagina, ensure_ascii=False), encoding="utf-8")
                time.sleep(PAUSA)
            filas.extend(pagina)
            print(f"   {nombre}: {len(filas):,} filas", end="\r")
            if len(pagina) < LIMITE:
                print()
                return pd.DataFrame(filas)
            offset += LIMITE

    def campo_existe(self, tabla, campo):
        """Prueba si un campo existe (algunos, como las larvas, solo existen en versiones nuevas)."""
        try:
            self._pedir({"action": "cargoquery", "format": "json", "tables": tabla,
                         "fields": f"{campo}=x", "limit": 1})
            return True
        except RuntimeError:
            return False


# ----------------------------------------------------------------------------
# Descargas
# ----------------------------------------------------------------------------
def bajar_torneos(lp, desde):
    print("1/4 Torneos...")
    deseados = ["T.Name=Nombre", "T.League=Liga", "T.Region=Region", "T.Country=Pais",
                "T.DateStart=Inicio", "T.Date=Fin", "T.Year=Anio", "T.TournamentLevel=Nivel",
                "T.IsOfficial=Oficial", "T.IsQualifier=EsClasificatoria", "T.IsPlayoffs=EsPlayoffs",
                "T.EventType=TipoEvento", "T.Venue=Sede", "T.City=Ciudad", "T.Split=Split",
                "T.SplitNumber=NumSplit"]
    # Se verifica cada campo: si Leaguepedia no lo tiene, se omite en lugar de fallar
    campos = ["T.OverviewPage=OverviewPage"]
    for c in deseados:
        if lp.campo_existe("Tournaments=T", c.split("=")[0]):
            campos.append(c)
        else:
            print(f"   (campo {c.split('=')[0]} no disponible; se omite)")
    df = lp.consulta("torneos", "Tournaments=T", ",".join(campos),
                     where=f"T.DateStart >= '{desde}-01-01'" if "T.DateStart=Inicio" in campos else "",
                     order_by="T.OverviewPage")
    return df


def bajar_rosters(lp, desde):
    print("2/4 Rosters (jugadores y coaches por torneo)...")
    return lp.consulta(
        "rosters", "TournamentPlayers=TP,Tournaments=T",
        "TP.OverviewPage=OverviewPage,TP.Team=Equipo,TP.Player=Jugador,TP.Role=Rol",
        join_on="TP.OverviewPage=T.OverviewPage",
        where=f"T.DateStart >= '{desde}-01-01'",
        order_by="TP.OverviewPage,TP.Team,TP.N_PlayerInTeam")


def bajar_partidas(lp, desde):
    print("3/4 Partidas reales...")
    # En Leaguepedia, Team1 es el lado AZUL y Team2 el lado ROJO.
    campos = ["SG.OverviewPage=OverviewPage", "SG.DateTime_UTC=Fecha", "SG.Team1=Azul",
              "SG.Team2=Rojo", "SG.WinTeam=Ganador", "SG.Gamelength_Number=Duracion",
              "SG.Team1Kills=KillsAzul", "SG.Team2Kills=KillsRojo",
              "SG.Team1Gold=OroAzul", "SG.Team2Gold=OroRojo",
              "SG.Team1Dragons=DragAzul", "SG.Team2Dragons=DragRojo",
              "SG.Team1Barons=BaronAzul", "SG.Team2Barons=BaronRojo",
              "SG.Team1Towers=TorreAzul", "SG.Team2Towers=TorreRojo",
              "SG.Team1RiftHeralds=HeraldoAzul", "SG.Team2RiftHeralds=HeraldoRojo"]
    for campo, alias in [("Team1VoidGrubs", "LarvasAzul"), ("Team2VoidGrubs", "LarvasRojo"),
                         ("Team1Atakhans", "AtakhanAzul"), ("Team2Atakhans", "AtakhanRojo"),
                         # identificador de la serie (Bo1/Bo3/Bo5) y número de juego dentro de ella
                         ("MatchId", "IdSerie"), ("N_GameInMatch", "JuegoEnSerie"), ("Patch", "Parche")]:
        if lp.campo_existe("ScoreboardGames=SG", f"SG.{campo}"):
            campos.append(f"SG.{campo}={alias}")
    return lp.consulta("partidas", "ScoreboardGames=SG", ",".join(campos),
                       where=f"SG.DateTime_UTC >= '{desde}-01-01'", order_by="SG.DateTime_UTC")


def bajar_picks(lp, desde):
    """Campeones del juego usados por rol, YA AGREGADOS por año y liga.
    Pedir cada pick por separado serían millones de filas; agregando en el servidor
    (group_by) son unas decenas de miles."""
    print("4/4 Campeones del juego por rol (conteos por año y liga)...")
    try:
        return lp.consulta(
            "picks", "ScoreboardPlayers=SP,Tournaments=T",
            "T.Year=Anio,T.League=Liga,SP.Role=Rol,SP.Champion=Campeon,COUNT(*)=Partidas",
            join_on="SP.OverviewPage=T.OverviewPage",
            where=f"T.DateStart >= '{desde}-01-01' AND SP.Champion IS NOT NULL",
            group_by="T.Year,T.League,SP.Role,SP.Champion",
            order_by="T.Year,T.League,SP.Role,SP.Champion")
    except RuntimeError as e:
        print(f"   No se pudieron bajar los picks ({e}); se continúa sin ellos.")
        return pd.DataFrame(columns=["Anio", "Liga", "Rol", "Campeon", "Partidas"])


# ----------------------------------------------------------------------------
# Calibración: estadísticas resumidas por temporada
# ----------------------------------------------------------------------------
def calibrar(partidas: pd.DataFrame, oracle_csv: str | None):
    p = partidas.copy()
    num = [c for c in p.columns if c not in ("OverviewPage", "Fecha", "Azul", "Rojo", "Ganador", "IdSerie", "Parche")]
    for c in num:
        p[c] = pd.to_numeric(p[c], errors="coerce")
    p["anio"] = pd.to_datetime(p["Fecha"], errors="coerce").dt.year
    p = p.dropna(subset=["anio", "Duracion"])
    if p["Duracion"].median() > 200:           # por si viniera en segundos
        p["Duracion"] = p["Duracion"] / 60
    p = p[(p["Duracion"] > 12) & (p["Duracion"] < 90)]

    cal = {}
    for anio, g in p.groupby("anio"):
        if len(g) < 200:
            continue
        dur = g["Duracion"]
        kills = g["KillsAzul"] + g["KillsRojo"]
        azul_gana = (g["Ganador"] == g["Azul"]).mean()
        cal[str(int(anio))] = {
            "partidas_reales": int(len(g)),
            "duracion_media_min": round(float(dur.mean()), 2),
            "duracion_std_min": round(float(dur.std()), 2),
            "kills_por_min": round(float((kills / dur).mean()), 3),
            "dragones_por_min": round(float(((g["DragAzul"] + g["DragRojo"]) / dur).mean()), 4),
            "torres_por_partida": round(float((g["TorreAzul"] + g["TorreRojo"]).mean()), 2),
            "oro_por_min_equipo": round(float(((g["OroAzul"] + g["OroRojo"]) / 2 / dur).mean()), 1),
            "winrate_azul": round(float(azul_gana), 4),
        }

    # Opcional: Oracle's Elixir trae la diferencia de oro al minuto 15
    if oracle_csv:
        try:
            oe = pd.read_csv(oracle_csv, low_memory=False)
            oe = oe[oe["position"] == "team"]
            ganadores = oe[oe["result"] == 1]["golddiffat15"].dropna()
            for anio in cal:
                cal[anio]["oro15_media_ganador"] = round(float(ganadores.mean()), 1)
                cal[anio]["oro15_std"] = round(float(oe["golddiffat15"].dropna().std()), 1)
            print(f"Oracle's Elixir: {len(ganadores):,} registros usados para el oro al min 15")
        except Exception as e:
            print(f"No se pudo usar Oracle's Elixir ({e}); se usan valores por defecto.")
    return cal


# ----------------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--desde", type=int, default=2011, help="Primer año a descargar (def. 2011, inicio del competitivo)")
    ap.add_argument("--salida", default="base_real", help="Carpeta de salida")
    ap.add_argument("--oracle", default=None, help="(Opcional) CSV de Oracle's Elixir")
    args = ap.parse_args()

    out = Path(args.salida)
    lp = Leaguepedia(out / "_cache")

    torneos = bajar_torneos(lp, args.desde)
    rosters = bajar_rosters(lp, args.desde)
    partidas = bajar_partidas(lp, args.desde)
    picks = bajar_picks(lp, args.desde)

    # Cuántas partidas reales tuvo cada torneo (sirve como "peso" en el generador)
    conteo = partidas.groupby("OverviewPage").size().rename("PartidasReales")
    torneos = torneos.merge(conteo, left_on="OverviewPage", right_index=True, how="left")
    torneos["PartidasReales"] = torneos["PartidasReales"].fillna(0).astype(int)

    torneos.to_csv(out / "torneos.csv", index=False, encoding="utf-8")
    rosters.to_csv(out / "rosters.csv", index=False, encoding="utf-8")
    partidas.to_csv(out / "partidas_reales.csv", index=False, encoding="utf-8")
    picks.to_csv(out / "picks_campeones.csv", index=False, encoding="utf-8")

    cal = calibrar(partidas, args.oracle)
    (out / "calibracion.json").write_text(json.dumps(cal, indent=2, ensure_ascii=False), encoding="utf-8")

    print("\nListo:")
    print(f"  torneos.csv          {len(torneos):>9,} torneos ({(torneos.PartidasReales > 0).sum():,} con partidas registradas)")
    print(f"  rosters.csv          {len(rosters):>9,} jugadores/coaches-torneo")
    print(f"  partidas_reales.csv  {len(partidas):>9,} juegos reales")
    print(f"  picks_campeones.csv  {len(picks):>9,} combinaciones año-liga-rol-campeón")
    print(f"  calibracion.json     {len(cal):>9} temporadas calibradas")


if __name__ == "__main__":
    main()
