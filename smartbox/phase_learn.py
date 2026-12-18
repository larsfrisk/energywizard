"""#1025: vilken fas laddboxen laddar på, mätt ur huvudmätarens fasströmmar.

sensor_log har fasströmmar i A (avg_w_l1..3, trots namnet) och laddboxens effekt
(ev_power_kw, ev_carport_power_kw). Medelströmmen per fas när laddboxen laddar
(>= 1 kW) jämförs med när den står still (< 0,2 kW). Faserna som stiger är
laddfaserna. Bara ett förslag ("vi har sett att ... stämmer det?"); inget sparas.
"""
from __future__ import annotations

MIN_ROWS = 30
COLUMNS = ("ev_power_kw", "ev_carport_power_kw")


def analyze(rows) -> dict | None:
    """rows: [(l1_a, l2_a, l3_a, charger_kw)]. None när underlaget inte räcker."""
    on, off = [], []
    for row in rows or []:
        try:
            l1, l2, l3, p = (abs(float(row[0])), abs(float(row[1])), abs(float(row[2])), float(row[3]))
        except (TypeError, ValueError, IndexError):
            continue
        if p >= 1.0:
            on.append((l1, l2, l3, p))
        elif p < 0.2:
            off.append((l1, l2, l3))
    if len(on) < MIN_ROWS or len(off) < MIN_ROWS:
        return None
    mean = lambda xs, i: sum(x[i] for x in xs) / len(xs)
    delta = [mean(on, i) - mean(off, i) for i in range(3)]
    power_kw = mean(on, 3)
    top = max(delta)
    if top < 2.0:
        return None
    phases = [i + 1 for i, d in enumerate(delta) if d >= max(2.0, 0.35 * top)]
    return {"phases": len(phases), "on": [f"L{i}" for i in phases],
            "delta_a": [round(d, 1) for d in delta], "power_kw": round(power_kw, 1),
            "samples": len(on)}


def suggest(days: int = 14, get_db=None) -> list[dict]:
    if get_db is None:
        from logger import get_db
    out = []
    for col in COLUMNS:
        try:
            with get_db() as conn, conn.cursor() as cur:
                cur.execute(f"""SELECT avg_w_l1, avg_w_l2, avg_w_l3, {col} FROM sensor_log
                                WHERE timestamp > now() - make_interval(days => %s) AND {col} IS NOT NULL
                                  AND avg_w_l1 IS NOT NULL ORDER BY timestamp DESC LIMIT 20000""", (int(days),))
                res = analyze(cur.fetchall())
        except Exception:
            res = None
        if res:
            out.append({"source": col, **res})
    return out
