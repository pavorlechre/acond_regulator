"""Průkaz domu – výpočet (čistá matematika, bez HA → testovatelné).

Vstupem je to, co MaR o domě skutečně naměřil:
- UA (W/K) z bilance domu (energo.py, denní body teplo / ΔT),
- denní body s teplem a Σ (zpátečka − místnost) za běhu kompresoru → charakteristika
  otopné soustavy (pauzy se nepočítají – zpátečka v nich chladne a návrh by vyšel nízko),
- Statistika posledních dní (COP, elektřina na topení a TUV, Ø teploty).

Klima: normál ČR 1991–2020 (celostátní průměr, ~430 m n. m.), přepočtený na
nadmořskou výšku z HA (−0,6 K / 100 m). Měsíc se nepočítá z průměru, ale přes
rozdělení denních teplot (normální rozdělení kolem průměru měsíce) – jinak by
duben a říjen vyšly skoro nulové a leden podhodnocený.

Vše jsou ODHADY; průkaz to říká nahlas (±15 %).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

# Normál ČR 1991–2020, Ø měsíce (°C), celostátní průměr ~430 m n. m.
KLIMA_T = [-1.6, -0.4, 3.1, 8.3, 12.9, 16.5, 18.2, 17.8, 13.1, 8.1, 3.5, -0.5]
# Rozptyl denních průměrů kolem měsíčního (K) – zima rozkolísanější
KLIMA_SIGMA = [4.6, 4.4, 3.8, 3.4, 3.2, 3.0, 2.8, 2.8, 3.0, 3.4, 3.8, 4.4]
KLIMA_VYSKA = 430.0
GRADIENT = 0.006           # K/m
DNY = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
MESICE = ["leden", "únor", "březen", "duben", "květen", "červen",
          "červenec", "srpen", "září", "říjen", "listopad", "prosinec"]

TZ_RADKY = [-20, -15, -10, -5, 0, 5, 10, 15]
MEZ_POD_CILEM = 8.0        # topí se, dokud je denní Ø venku pod (cíl − 8), u 21 °C = 13 °C
ETA_DEFAULT = 0.42         # Carnotova účinnost bez dat
ETA_MIN, ETA_MAX = 0.25, 0.60
COP_MIN, COP_MAX = 1.8, 7.0
LETO_OD = 16.0             # měsíc s Ø nad 16 °C = bez topení
K_MIN_BODU = 3             # dní s údajem za běhu („qb", „wb") pro návrh křivky


def vypoctova_teplota(vyska: float | None) -> int:
    """Výpočtová venkovní teplota – hrubý odhad z nadmořské výšky (ČSN EN 12831 v ČR)."""
    v = 300.0 if vyska is None else vyska
    if v < 400:
        return -12
    if v < 600:
        return -15
    return -18


def t_mesice(vyska: float | None) -> list[float]:
    d = 0.0 if vyska is None else (vyska - KLIMA_VYSKA) * GRADIENT
    return [round(t - d, 1) for t in KLIMA_T]


def ua_k(body: list[dict]) -> tuple[float | None, int]:
    """K otopné soustavy (kW/K) = Σ teplo za běhu / Σ (zpátečka − místnost)·h za běhu.

    Jen čas, kdy kompresor běží a dodává teplo (klíče „qb", „wb", „bh" denního bodu).
    Starší body s „w" (průměr i přes pauzy) se ignorují – v pauze zpátečka chladne
    na 17–20 °C a návrh křivky vycházel o 1,5–2 K nízko (Pavel 21. 12. 2026).
    """
    b = [x for x in body
         if isinstance(x.get("qb"), (int, float)) and isinstance(x.get("wb"), (int, float))
         and x["qb"] > 0 and x["wb"] > 0
         and x["wb"] / max(0.1, float(x.get("bh") or 0.0)) > 0.3]
    if len(b) < K_MIN_BODU:
        return None, len(b)
    q = sum(x["qb"] for x in b)
    w = sum(x["wb"] for x in b)
    return (q / w if w > 0 else None), len(b)


def _carnot(tw: float, te: float) -> float:
    return (tw + 273.15) / max(3.0, tw - te)


@dataclass
class Vstup:
    ua: float | None                 # W/K
    ua_dni: int = 0                  # z kolika dní (automat)
    ua_zdroj: str = ""
    ti: float = 21.0                 # teplota v domě (nastavitelná)
    cena: float = 5.0                # Kč/kWh
    penb_kw: float = 0.0             # podle PENB/projektu (0 = nevyplněno)
    vyska: float | None = None       # m n. m.
    body: list = field(default_factory=list)
    strop_zp: float = 40.0
    krivka_ted: list | None = None   # 5 bodů (zpátečka při −15/−5/0/+5/+15)
    # Statistika uzavřených dní (součty)
    st_dni: int = 0
    st_tep_top: float = 0.0
    st_el_top: float = 0.0
    st_tep_odm: float = 0.0
    st_el_odm: float = 0.0
    st_el_tuv: float = 0.0
    st_tep_tuv: float = 0.0
    st_t_out: float | None = None
    st_t_in: float | None = None


def spocitej(v: Vstup) -> dict:
    """Vrátí slovník pro kreslení. Bez UA: {'ua': None, …} a průkaz řekne „učím se"."""
    r: dict = {"ua": v.ua, "ti": v.ti, "cena": v.cena, "vyska": v.vyska,
               "ua_dni": v.ua_dni, "ua_zdroj": v.ua_zdroj}
    tv = vypoctova_teplota(v.vyska)
    r["tv"] = tv
    if not v.ua or v.ua <= 0:
        return r
    ua = v.ua / 1000.0                                   # kW/K

    # --- 2) tabulka TZ ------------------------------------------------------
    radky = sorted(set(TZ_RADKY + [tv]))
    r["tz"] = [{"te": te, "kw": max(0.0, ua * (v.ti - te)),
                "kwh": max(0.0, ua * (v.ti - te)) * 24.0, "vypoctova": te == tv}
               for te in radky]
    r["tz_vyp"] = ua * (v.ti - tv)
    if v.penb_kw > 0:
        r["penb"] = v.penb_kw
        r["penb_rozdil"] = (v.penb_kw - r["tz_vyp"]) / r["tz_vyp"] * 100.0

    # --- otopná soustava a návrh křivky -------------------------------------
    k, k_dni = ua_k(v.body)
    r["k"] = k
    r["k_dni"] = k_dni

    def zpatecka(te: float, ti: float) -> float | None:
        if k is None or k <= 0:
            return None
        return ti + ua * max(0.0, ti - te) / k

    # --- COP model: Carnot × účinnost kalibrovaná na Statistice ---------------
    def t_vody(te: float, ti: float) -> float:
        z = zpatecka(te, ti)
        if z is None:                 # bez dat: podlahová křivka 35 °C při −15
            z = ti + (35.0 - ti) * max(0.0, ti - te) / max(1.0, ti + 15.0)
        return min(z, v.strop_zp) + 3.0          # výstup ≈ zpátečka + 3 K

    eta = ETA_DEFAULT
    cop_mer = None
    if v.st_el_top + v.st_el_odm > 0.5 and v.st_tep_top > 0 and v.st_t_out is not None:
        cop_mer = (v.st_tep_top + v.st_tep_odm) / (v.st_el_top + v.st_el_odm)
        ti_m = v.st_t_in if v.st_t_in is not None else v.ti
        eta = cop_mer / _carnot(t_vody(v.st_t_out, ti_m), v.st_t_out)
        eta = max(ETA_MIN, min(ETA_MAX, eta))
    r["cop_mer"] = cop_mer
    r["eta"] = eta

    def cop(te: float, ti: float) -> float:
        return max(COP_MIN, min(COP_MAX, eta * _carnot(t_vody(te, ti), te)))

    # --- 3) sezóna po měsících ----------------------------------------------
    tm = t_mesice(v.vyska)

    def sezona(ti: float) -> list[dict]:
        mez = ti - MEZ_POD_CILEM
        out = []
        for m in range(12):
            mu, sg = tm[m], KLIMA_SIGMA[m]
            teplo = el = 0.0
            n = 0.0
            x = mu - 3.5 * sg
            krok = 0.25
            while x <= mu + 3.5 * sg:
                w = math.exp(-0.5 * ((x - mu) / sg) ** 2)
                n += w
                if x < mez:
                    q = ua * (ti - x) * 24.0            # kWh/den
                    teplo += w * q
                    el += w * q / cop(x, ti)
                x += krok
            if mu >= LETO_OD:             # v létě se netopí (slunce, lidé, okna)
                teplo = el = 0.0
            teplo = teplo / n * DNY[m]
            el = el / n * DNY[m]
            out.append({"m": MESICE[m], "te": mu, "teplo": teplo, "el": el,
                        "kc": el * v.cena})
        return out

    mes = sezona(v.ti)
    r["mesice"] = mes
    r["sum_teplo"] = sum(x["teplo"] for x in mes)
    r["sum_el"] = sum(x["el"] for x in mes)
    r["sum_kc"] = r["sum_el"] * v.cena
    r["scop"] = r["sum_teplo"] / r["sum_el"] if r["sum_el"] > 0 else None
    plus1 = sum(x["el"] for x in sezona(v.ti + 1.0)) * v.cena
    r["stupen_kc"] = plus1 - r["sum_kc"]

    # --- TUV z posledních dní -----------------------------------------------
    if v.st_dni > 0 and v.st_el_tuv > 0:
        r["tuv_dni"] = v.st_dni
        r["tuv_el"] = v.st_el_tuv / v.st_dni * 365.0
        r["tuv_teplo"] = v.st_tep_tuv / v.st_dni * 365.0
        r["tuv_kc"] = r["tuv_el"] * v.cena
    r["rok_el"] = r["sum_el"] + r.get("tuv_el", 0.0)
    r["rok_kc"] = r["rok_el"] * v.cena

    # --- kontrola modelu na posledních dnech ---------------------------------
    if (v.st_dni > 0 and v.st_t_out is not None and v.st_el_top > 0.5):
        ti_m = v.st_t_in if v.st_t_in is not None else v.ti
        q = ua * max(0.0, ti_m - v.st_t_out) * 24.0 * v.st_dni
        r["kontrola"] = {
            "dni": v.st_dni, "t_out": v.st_t_out, "t_in": ti_m,
            "teplo_mer": v.st_tep_top + v.st_tep_odm, "teplo_model": q,
            "el_mer": v.st_el_top + v.st_el_odm,
            "el_model": q / cop(v.st_t_out, ti_m),
        }

    # --- 4) návrh křivky ------------------------------------------------------
    if k is not None and k > 0:
        navrh = []
        for i, te in enumerate([-15, -5, 0, 5, 15]):
            z = zpatecka(te, v.ti)
            z = round(min(max(z, v.ti), v.strop_zp) * 2) / 2.0
            ted = None
            if v.krivka_ted and i < len(v.krivka_ted):
                ted = v.krivka_ted[i]
            navrh.append({"te": te, "navrh": z, "ted": ted,
                          "strop": zpatecka(te, v.ti) > v.strop_zp})
        r["krivka"] = navrh
    return r
