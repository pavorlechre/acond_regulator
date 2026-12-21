"""Průkaz domu – kreslení do PNG (stejné ladění jako tabulka Statistiky).

Bez HA závislostí: dostane slovník z prukaz_vypocet.spocitej() (+ datum,
výzdoba, penb_zadano) a vrátí PNG. Jde zavolat i z testu.
"""

from __future__ import annotations

import random
from io import BytesIO

from PIL import Image, ImageDraw

from .statistics.table_png import (
    C_BG, C_GROUP, C_HEAD_BG, C_HEAD_TXT, C_LABEL, C_MUTED, C_RULE, C_SUM_BG,
    C_TEXT, C_TITLE, C_ZEBRA, _font,
)

S = 2
W = 560
PAD = 18
C_ODHAD = (150, 150, 150)
C_ZELENA = (46, 125, 50)
C_CERVENA = (198, 40, 40)
C_ZLATA = (240, 190, 40)
C_JEDLE = (30, 110, 55)


def _n(v: float | None, nd: int = 0) -> str:
    """Česky: mezera tisíců, desetinná čárka, skutečné minus."""
    if v is None:
        return "–"
    s = f"{v:,.{nd}f}".replace(",", " ").replace(".", ",")
    return s.replace("-", "−")


def _t(v: float) -> str:
    s = _n(v, 0) if float(v).is_integer() else _n(v, 1)
    return ("+" + s) if v > 0 else s


class _Platno:
    def __init__(self) -> None:
        self.img = Image.new("RGB", (W * S, 2400 * S), C_BG)
        self.d = ImageDraw.Draw(self.img)
        self.y = 0

    def text(self, x, y, t, size, fill=C_TEXT, anchor="la", tucne=False) -> None:
        self.d.text((x * S, y * S), t, font=_font(size * S),
                    fill=fill, anchor=anchor,
                    stroke_width=(1 if tucne else 0), stroke_fill=fill)

    def rect(self, x0, y0, x1, y1, fill) -> None:
        self.d.rectangle((x0 * S, y0 * S, x1 * S, y1 * S), fill=fill)

    def line(self, x0, y0, x1, y1, fill=C_RULE, w=1) -> None:
        self.d.line((x0 * S, y0 * S, x1 * S, y1 * S), fill=fill, width=w * S)

    def zalom(self, t: str, size: int, sirka: int) -> list[str]:
        f = _font(size * S)
        slova, radky, r = t.split(), [], ""
        for s in slova:
            zk = (r + " " + s).strip()
            if f.getlength(zk) / S <= sirka:
                r = zk
            else:
                if r:
                    radky.append(r)
                r = s
        if r:
            radky.append(r)
        return radky

    def odstavec(self, x, t, size, sirka, fill=C_TEXT, radek=None) -> None:
        radek = radek or int(size * 1.45)
        for r in self.zalom(t, size, sirka):
            self.text(x, self.y, r, size, fill=fill)
            self.y += radek

    def nadpis(self, cislo: str, t: str) -> None:
        self.y += 14
        self.d.ellipse(((PAD) * S, (self.y) * S, (PAD + 22) * S, (self.y + 22) * S), fill=C_GROUP)
        self.text(PAD + 11, self.y + 11, cislo, 13, fill=C_HEAD_TXT, anchor="mm", tucne=True)
        self.text(PAD + 32, self.y + 11, t, 15, fill=C_GROUP, anchor="lm", tucne=True)
        self.y += 32

    def tabulka(self, sloupce: list[tuple[str, int, str]], radky: list[dict]) -> None:
        """sloupce: (nadpis, šířka, zarovnání l/r). radky: {'h': [..], 'styl': ...}"""
        x0, x1 = PAD, W - PAD
        h = 22
        self.rect(x0, self.y, x1, self.y + h, C_HEAD_BG)
        x = x0
        for nad, sir, zar in sloupce:
            if zar == "r":
                self.text(x + sir - 8, self.y + h / 2, nad, 11, fill=C_HEAD_TXT, anchor="rm")
            else:
                self.text(x + 8, self.y + h / 2, nad, 11, fill=C_HEAD_TXT, anchor="lm")
            x += sir
        self.y += h
        for i, r in enumerate(radky):
            styl = r.get("styl")
            rh = 21
            if styl == "soucet":
                self.rect(x0, self.y, x1, self.y + rh, C_SUM_BG)
            elif styl == "celkem":
                self.rect(x0, self.y, x1, self.y + rh + 4, C_GROUP)
                rh += 4
            elif styl == "zvyrazni":
                self.rect(x0, self.y, x1, self.y + rh, (255, 243, 205))
            elif i % 2:
                self.rect(x0, self.y, x1, self.y + rh, C_ZEBRA)
            barva = {"odhad": C_TEXT, "nula": C_ODHAD, "celkem": C_HEAD_TXT}.get(styl, C_TEXT)
            tucne = styl in ("soucet", "celkem", "zvyrazni")
            x = x0
            for (nad, sir, zar), hodn in zip(sloupce, r["h"]):
                b = barva
                if isinstance(hodn, tuple):
                    hodn, b = hodn
                if zar == "r":
                    self.text(x + sir - 8, self.y + rh / 2, hodn, 12, fill=b, anchor="rm", tucne=tucne)
                else:
                    self.text(x + 8, self.y + rh / 2, hodn, 12, fill=b, anchor="lm", tucne=tucne)
                x += sir
            self.y += rh
        self.line(x0, self.y, x1, self.y)
        self.y += 6

    def hotovo(self) -> bytes:
        img = self.img.crop((0, 0, W * S, int(self.y * S)))
        buf = BytesIO()
        img.save(buf, format="PNG")
        return buf.getvalue()


def _stromek(p: _Platno, cx: float, y0: float, v: float) -> None:
    """Malý stromek se světýlky a hvězdou (hlavička průkazu ve vánočním období)."""
    d = p.d
    for i, (sir, vy) in enumerate(((0.36, 0.42), (0.48, 0.66), (0.6, 0.9))):
        top = y0 + v * (0.08 + i * 0.2)
        d.polygon([((cx) * S, top * S), ((cx - v * sir) * S, (y0 + v * vy) * S),
                   ((cx + v * sir) * S, (y0 + v * vy) * S)], fill=C_JEDLE)
    d.rectangle(((cx - v * 0.07) * S, (y0 + v * 0.9) * S, (cx + v * 0.07) * S,
                 (y0 + v) * S), fill=(110, 70, 40))
    rng = random.Random(24)
    for _ in range(9):
        yy = y0 + v * rng.uniform(0.25, 0.85)
        sir = v * 0.6 * (yy - y0) / v * 0.85
        xx = cx + rng.uniform(-sir, sir) * 0.8
        c = rng.choice([C_ZLATA, (230, 60, 60), (90, 160, 255), (255, 255, 255)])
        d.ellipse(((xx - 2.2) * S, (yy - 2.2) * S, (xx + 2.2) * S, (yy + 2.2) * S), fill=c)
    p.text(cx, y0 + 2, "★", int(v * 0.26), fill=C_ZLATA, anchor="mm")


def _hlavicka(p: _Platno, r: dict) -> None:
    h = 74
    p.rect(0, 0, W, h, C_HEAD_BG)
    vanoce = bool(r.get("vyzdoba"))
    if vanoce:
        rng = random.Random(2026)
        n = 0
        while n < 30:
            x, y = rng.uniform(4, W - 4), rng.uniform(4, h - 4)
            # vločky jen mimo nápisy a stromek
            if (x < 290 and 8 < y < 66) or x > W - 190:
                continue
            n += 1
            s = rng.choice((7, 8, 9, 11))
            p.text(x, y, "❄", s, fill=(120, 140, 220), anchor="mm")
    p.text(PAD, 14, "Průkaz domu", 24, fill=C_HEAD_TXT, tucne=True)
    p.text(PAD, 48, "Změřeno z dat, ne odhadnuto z papíru", 12, fill=(215, 220, 245))
    if vanoce:
        _stromek(p, W - PAD - 22, 11, 58)
        p.text(W - PAD - 52, 22, "Veselé Vánoce", 12, fill=C_HEAD_TXT, anchor="rm", tucne=True)
        p.text(W - PAD - 52, 40, "a teplý domov", 11, fill=(215, 220, 245), anchor="rm")
        p.text(W - PAD - 52, 57, r.get("datum", ""), 10, fill=(215, 220, 245), anchor="rm")
    else:
        p.text(W - PAD, 22, r.get("datum", ""), 11, fill=(215, 220, 245), anchor="rm")
    p.y = h


def build_png(r: dict) -> bytes:
    p = _Platno()
    _hlavicka(p, r)
    sirka = W - 2 * PAD

    if not r.get("ua"):
        p.y += 30
        p.text(W / 2, p.y, "Ještě se učím tvůj dům", 20, fill=C_GROUP, anchor="mm", tucne=True)
        p.y += 30
        p.odstavec(PAD + 20, "Tepelnou ztrátu změřím z aspoň 3 celých dnů topení – kolik tepla "
                   "dům spotřeboval a jaký byl rozdíl mezi domem a venkem. Stačí nechat MaR "
                   "běžet (i jen sledovat, Bez MaR) a vrátit se za pár dní.", 13, sirka - 40,
                   fill=C_LABEL)
        p.y += 20
        return p.hotovo()

    ua = r["ua"]
    ti = r["ti"]

    # ---- 1) UA --------------------------------------------------------------
    p.nadpis("1", "Tepelná charakteristika domu")
    p.text(PAD + 4, p.y + 2, f"{_n(ua)} W/K", 34, fill=C_GROUP, tucne=True)
    x2 = PAD + 4 + _font(34 * S).getlength(f"{_n(ua)} W/K") / S + 18
    y0 = p.y
    p.y += 2
    p.odstavec(x2, f"Každý stupeň rozdílu mezi domem a venkem stojí tvůj dům {_n(ua)} W tepla.",
               13, W - PAD - x2)
    dni = r.get("ua_dni") or 0
    if "AI" in (r.get("ua_zdroj") or ""):
        puvod = "Nastaveno při ladění (AI) z naměřených dat"
    else:
        puvod = f"Změřeno automaticky z {dni} dní topení"
    presnost = "±10 %" if dni >= 10 else "±15 %"
    p.odstavec(x2, f"{puvod} · přesnost {presnost}", 11, W - PAD - x2, fill=C_MUTED)
    p.y = max(p.y, y0 + 48) + 4
    tv = r["tv"]
    if r.get("penb"):
        roz = r["penb_rozdil"]
        smer = "víc" if roz > 0 else "míň"
        barva = C_CERVENA if abs(roz) >= 15 else C_ZELENA
        p.rect(PAD, p.y, W - PAD, p.y + 44, (245, 246, 252))
        p.text(PAD + 10, p.y + 13, f"Podle PENB / projektu: {_n(r['penb'], 1)} kW při {_t(tv)} °C",
               12, fill=C_LABEL, anchor="lm")
        p.text(PAD + 10, p.y + 31, f"Změřeno: {_n(r['tz_vyp'], 1)} kW  →  papír počítá o "
               f"{_n(abs(roz))} % {smer}", 12, fill=barva, anchor="lm", tucne=True)
        p.y += 50
    else:
        p.odstavec(PAD + 4, "Máš PENB nebo projekt topení? Zadej pod průkazem jeho tepelnou ztrátu "
                   "a průkaz ji porovná se skutečností.", 11, sirka - 8, fill=C_MUTED)

    # ---- 2) tabulka TZ -------------------------------------------------------
    p.nadpis("2", f"Tepelná ztráta podle venkovní teploty · uvnitř {_n(ti, 1)} °C")
    sl = [("Venku", 160, "l"), ("Rozdíl ΔT", 120, "r"), ("Ztráta (kW)", 130, "r"),
          ("Za den (kWh)", sirka - 410, "r")]
    radky = []
    for x in r["tz"]:
        nazev = f"{_t(x['te'])} °C" + ("  výpočtová" if x["vypoctova"] else "")
        dt = max(0.0, ti - x["te"])
        radky.append({"h": [nazev, f"{_n(dt, 1)} K", _n(x["kw"], 1), _n(x["kwh"])],
                      "styl": "zvyrazni" if x["vypoctova"] else None})
    p.tabulka(sl, radky)
    p.odstavec(PAD + 4, "Ztráta závisí jen na rozdílu teplot uvnitř a venku (ΔT) – podle sloupce "
               "Rozdíl platí tabulka pro jakoukoli teplotu v domě. "
               f"Výpočtová teplota {_t(tv)} °C je odhad podle nadmořské výšky. "
               "Takhle tabulku uvádí projekt topení – tady je ale z měření.", 10, sirka - 8,
               fill=C_MUTED)

    # ---- 3) sezóna -------------------------------------------------------------
    p.nadpis("3", "Topná sezóna – běžný rok")
    sl = [("Měsíc", 112, "l"), ("Venku Ø", 88, "r"), ("Teplo (kWh)", 104, "r"),
          ("Elektřina (kWh)", 118, "r"), ("Kč", sirka - 422, "r")]
    radky = []
    for m in r["mesice"]:
        if m["el"] < 0.5:
            radky.append({"h": [m["m"], f"{_n(m['te'], 1)} °C", "–", "–", "–"], "styl": "nula"})
        else:
            radky.append({"h": [m["m"], f"{_n(m['te'], 1)} °C", _n(m["teplo"]), _n(m["el"]),
                                _n(m["kc"])]})
    radky.append({"h": ["Topení", "", _n(r["sum_teplo"]), _n(r["sum_el"]), _n(r["sum_kc"])],
                  "styl": "soucet"})
    if r.get("tuv_el"):
        radky.append({"h": ["Ohřev vody", "", _n(r["tuv_teplo"]), _n(r["tuv_el"]),
                            _n(r["tuv_kc"])], "styl": "soucet"})
    radky.append({"h": ["Za rok", "", "", _n(r["rok_el"]), f"{_n(r['rok_kc'])} Kč"],
                  "styl": "celkem"})
    p.tabulka(sl, radky)
    p.y += 2
    p.text(PAD + 4, p.y, f"Každý stupeň v domě navíc ≈ +{_n(r['stupen_kc'])} Kč za rok",
           13, fill=C_GROUP, tucne=True)
    p.y += 22
    vety = []
    if r.get("scop"):
        vety.append(f"Sezónní COP topení vychází asi {_n(r['scop'], 1)}.")
    if r.get("tuv_el"):
        vety.append(f"Ohřev vody je z posledních {r['tuv_dni']} dní přepočtený na rok.")
    vety.append(f"Cena {_n(r['cena'], 2)} Kč/kWh, uvnitř {_n(ti, 1)} °C. V létě (Ø nad 16 °C) "
                "se netopí.")
    p.odstavec(PAD + 4, " ".join(vety), 11, sirka - 8, fill=C_LABEL)
    k = r.get("kontrola")
    if k:
        roz = (k["el_model"] - k["el_mer"]) / k["el_mer"] * 100 if k["el_mer"] else 0
        p.y += 4
        p.odstavec(PAD + 4, f"Kontrola na posledních {k['dni']} dnech (Ø venku {_n(k['t_out'], 1)} °C, "
                   f"uvnitř {_n(k['t_in'], 1)} °C): naměřeno {_n(k['el_mer'])} kWh elektřiny na "
                   f"topení, model říká {_n(k['el_model'])} kWh ({'+' if roz >= 0 else '−'}"
                   f"{_n(abs(roz))} %).", 11, sirka - 8, fill=C_MUTED)

    # ---- 4) návrh křivky -------------------------------------------------------
    p.nadpis("4", f"Návrh křivky Ekvitermy · pro {_n(ti, 1)} °C v domě")
    kr = r.get("krivka")
    if kr:
        sl = [("Venku", 170, "l"), ("Teď (zpátečka)", 170, "r"), ("Návrh (zpátečka)", sirka - 340, "r")]
        radky = []
        for b in kr:
            navrh = f"{_n(b['navrh'], 1)} °C" + (" strop" if b["strop"] else "")
            ted = "–" if b["ted"] is None else f"{_n(b['ted'], 1)} °C"
            radky.append({"h": [f"{_t(b['te'])} °C", ted, (navrh, C_GROUP)]})
        p.tabulka(sl, radky)
        p.odstavec(PAD + 4, f"Spočteno ze ztráty domu a z toho, jak teplá voda dům ohřeje, "
                   f"když čerpadlo topí (naměřeno za {r['k_dni']} dní). Je to návrh pro inspiraci – sám nic "
                   "nemění; křivka se nastavuje v okně Ekviterma. Hodí se hlavně tomu, kdo "
                   "MaR zatím jen sleduje.", 11, sirka - 8, fill=C_LABEL)
    else:
        p.odstavec(PAD + 4, f"Ještě se učím, jak teplá voda tvůj dům ohřeje (mám {r.get('k_dni', 0)} "
                   "ze 3 potřebných dní). Návrh křivky se tu objeví sám.", 12, sirka - 8,
                   fill=C_LABEL)

    # ---- patička --------------------------------------------------------------
    p.y += 10
    p.line(PAD, p.y, W - PAD, p.y)
    p.y += 8
    vys = r.get("vyska")
    vys_t = f"{_n(vys)} m n. m." if vys is not None else "neznámou nadm. výšku."
    p.odstavec(PAD, f"Klima: normál ČR 1991–2020 přepočtený na {vys_t} Odhad z měření, ne "
               "revize ani energetický audit – počítej s chybou kolem ±15 %. "
               "MaR · Průkaz domu", 10, sirka, fill=C_MUTED)
    p.y += 6
    return p.hotovo()
