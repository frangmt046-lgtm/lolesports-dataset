"""
Estructura de la temporada que se simula: qué títulos hay, quién participa y con qué formato.

Se toma de las páginas REALES de Leaguepedia de 2026:
  - participantes: equipos que jugaron en esas páginas
  - formato de temporada regular: Bo1/Bo3 y cuántas vueltas (se deduce de las series reales)
  - cuántos equipos van a playoffs
  - fechas, país y región del torneo

Para el pronóstico de 2027 se SUPONE la misma estructura que 2026 (mismos equipos por liga,
mismos formatos, fechas +1 año). Es una limitación que hay que declarar.

Cada título se define con:
  liga        nombre corto
  titulo      nombre del título
  regular     páginas de la fase regular (de aquí salen participantes y formato)
  playoffs    página de playoffs (de aquí sale cuántos clasifican). None = no hay página aparte
  final_real  página cuyo ÚLTIMO juego decide al campeón real (para evaluar el backtest)
"""

import pandas as pd

T26 = "2026 Season"
TITULOS_LIGA = [
    # LPL (China)
    ("LPL", "LPL Split 1", ["LPL/2026 Season/Split 1"], "LPL/2026 Season/Split 1 Playoffs"),
    ("LPL", "LPL Split 2", ["LPL/2026 Season/Split 2"], "LPL/2026 Season/Split 2 Playoffs"),
    ("LPL", "LPL Split 3", ["LPL/2026 Season/Split 3"], "LPL/2026 Season/Grand Finals"),
    # LCK (Corea): en 2026 tiene 2 títulos (Cup y la temporada). "Road to MSI" es clasificatoria, no título.
    ("LCK", "LCK Cup", ["LCK/2026 Season/Cup"], None),
    ("LCK", "LCK Season", ["LCK/2026 Season/Rounds 1-2", "LCK/2026 Season/Rounds 3-4"], "LCK/2026 Season/Season Playoffs"),
    # LEC (Europa)
    ("LEC", "LEC Versus", ["LEC/2026 Season/Versus Season"], "LEC/2026 Season/Versus Playoffs"),
    ("LEC", "LEC Spring", ["LEC/2026 Season/Spring Season"], "LEC/2026 Season/Spring Playoffs"),
    ("LEC", "LEC Summer", ["LEC/2026 Season/Summer Season"], "LEC/2026 Season/Summer Playoffs"),
    # LCS (Norteamérica)
    ("LCS", "LCS Lock-In", ["LCS/2026 Season/Lock-In"], None),
    ("LCS", "LCS Spring", ["LCS/2026 Season/Spring Season"], "LCS/2026 Season/Spring Playoffs"),
    ("LCS", "LCS Summer", ["LCS/2026 Season/Summer Season"], "LCS/2026 Season/Summer Playoffs"),
    # CBLOL (Brasil)
    ("CBLOL", "CBLOL Cup", ["CBLOL/2026 Season/Cup"], None),
    ("CBLOL", "CBLOL Split 1", ["CBLOL/2026 Season/Split 1"], "CBLOL/2026 Season/Split 1 Playoffs"),
    ("CBLOL", "CBLOL Split 2", ["CBLOL/2026 Season/Split 2"], "CBLOL/2026 Season/Split 2 Playoffs"),
    # LCP (Asia-Pacífico)
    ("LCP", "LCP Split 1", ["LCP/2026 Season/Split 1"], "LCP/2026 Season/Split 1 Playoffs"),
    ("LCP", "LCP Split 2", ["LCP/2026 Season/Split 2"], "LCP/2026 Season/Split 2 Playoffs"),
    ("LCP", "LCP Split 3", ["LCP/2026 Season/Split 3"], None),
]

# Internacionales: participantes REALES de 2026 solo se usan para saber CUÁNTOS cupos tuvo
# cada liga. En la simulación los cupos se llenan con los mejores de cada liga SIMULADA,
# así el backtest no usa información de 2026.
TITULOS_INTER = [
    ("INT", "First Stand", ["2026 First Stand"], None),
    ("INT", "MSI", ["2026 Mid-Season Invitational"], None),
    ("INT", "Esports World Cup", ["Esports World Cup 2026"], None),
    ("INT", "Worlds", ["2026 Season World Championship/Play-In", "2026 Season World Championship/Main Event"], None),
]

REGION_LIGA = {"LPL": "China", "LCK": "Korea", "LEC": "EMEA", "LCS": "North America",
               "CBLOL": "Brazil", "LCP": "Asia Pacific", "INT": "International"}
NOMBRE_LIGA = {"LPL": "Tencent LoL Pro League", "LCK": "LoL Champions Korea", "LEC": "LoL EMEA Championship",
               "LCS": "League of Legends Championship Series", "CBLOL": "Circuit Brazilian League of Legends",
               "LCP": "League of Legends Championship Pacific"}
LIGA_PICKS_INTER = {"First Stand": "First Stand", "MSI": "Mid-Season Invitational",
                    "Esports World Cup": "Esports World Cup", "Worlds": "World Championship"}

# Ciudad sede por defecto cuando Leaguepedia solo registra el país (SUPUESTO)
CIUDAD_POR_PAIS = {"South Korea": "Seoul", "Korea": "Seoul", "China": "Shanghai", "United States": "Los Angeles",
                   "Germany": "Berlin", "France": "Paris", "United Kingdom": "London", "Saudi Arabia": "Riyadh",
                   "Brazil": "São Paulo", "Taiwan": "Taipei", "Vietnam": "Ho Chi Minh City", "Japan": "Tokyo",
                   "Canada": "Vancouver", "Spain": "Madrid", "Mexico": "Mexico City", "Hong Kong": "Hong Kong"}
PAIS_POR_LIGA = {"LPL": "China", "LCK": "South Korea", "LEC": "Germany", "LCS": "United States",
                 "CBLOL": "Brazil", "LCP": "Taiwan"}


def _formato_series(juegos, cuantil=0.9):
    """Bo1/Bo3/Bo5 según el juego más alto de las series de una página.
    Para la fase regular se usa la mediana (cuantil 0.5): así los playoffs Bo5 que vienen
    en la misma página no "contaminan" el formato de la fase de grupos."""
    if len(juegos) == 0:
        return 1
    m = juegos.groupby("IdSerie")["JuegoEnSerie"].max()
    q = m.quantile(cuantil)
    return 1 if q <= 1 else 3 if q <= 3 else 5


def construir(partidas: pd.DataFrame, torneos: pd.DataFrame):
    """Devuelve una lista de diccionarios (uno por título), en orden cronológico."""
    tor = torneos.set_index("OverviewPage")
    eventos = []
    for liga, titulo, regular, playoffs in TITULOS_LIGA + TITULOS_INTER:
        g = partidas[partidas["OverviewPage"].isin(regular)]
        if g.empty:
            raise SystemExit(f"No hay partidas reales para {titulo}: {regular}")
        equipos = sorted(set(g["Azul"]) | set(g["Rojo"]))
        n = len(equipos)
        bo = _formato_series(g, 0.5 if playoffs is None else 0.9)
        series = g["IdSerie"].nunique()
        vueltas = max(1, int(round(series / (n * (n - 1) / 2))))
        if playoffs is not None:
            gp = partidas[partidas["OverviewPage"] == playoffs]
            k_po = len(set(gp["Azul"]) | set(gp["Rojo"]))
            bo_po = _formato_series(gp)
            fin = gp["Fecha"].max()
        else:
            k_po = (8 if n >= 10 else 4) if liga == "INT" else min(6, n)
            bo_po = 5
            fin = g["Fecha"].max()
        inicio = g["Fecha"].min()
        pagina = regular[-1]
        pais = tor["Pais"].get(pagina) if pagina in tor.index else None
        pais = pais if isinstance(pais, str) else PAIS_POR_LIGA.get(liga)
        pagina_final = playoffs or regular[-1]
        ultimo = partidas[partidas["OverviewPage"] == pagina_final].sort_values("Fecha").iloc[-1]
        eventos.append({
            "liga": liga, "titulo": titulo, "liga_nombre": NOMBRE_LIGA.get(liga, LIGA_PICKS_INTER.get(titulo, titulo)),
            "region": REGION_LIGA[liga], "tipo": "Internacional" if liga == "INT" else "Liga tier 1",
            "equipos": equipos, "n": n, "bo_regular": bo, "vueltas": vueltas,
            "k_playoffs": max(2, min(k_po, n)), "bo_playoffs": bo_po,
            "inicio": inicio.normalize(), "fin": fin.normalize(),
            "pais": pais, "ciudad": CIUDAD_POR_PAIS.get(pais), "campeon_real_2026": ultimo["Ganador"],
            "paginas": regular + ([playoffs] if playoffs else []),
        })
    eventos.sort(key=lambda e: e["inicio"])
    return eventos


def liga_de_equipo(eventos):
    """Liga de origen de cada equipo (según en qué liga jugó en 2026)."""
    m = {}
    for e in eventos:
        if e["liga"] != "INT":
            for t in e["equipos"]:
                m[t] = e["liga"]
    return m


def cupos_internacionales(eventos):
    """Cuántos equipos de cada liga fueron a cada internacional en 2026.
    Equipos que no son de ligas tier 1 (invitados) se guardan aparte con su nombre."""
    origen = liga_de_equipo(eventos)
    for e in eventos:
        if e["liga"] == "INT":
            cupos, invitados = {}, []
            for t in e["equipos"]:
                lg = origen.get(t)
                if lg:
                    cupos[lg] = cupos.get(lg, 0) + 1
                else:
                    invitados.append(t)
            e["cupos"], e["invitados"] = cupos, invitados
    return eventos
