"""Okno Topí AI pod Schématem jako obrázek (image.mar_topi_ai).

Schválený náhled (Pavle 1. 12. 2026): lišta „Topí AI ›“ s režimem, nahoře velký rámeček
s tím, co je teď nejdůležitější (čekající návrh > nejnovější zpráva), dole menší šedý
rámeček s předchozí zprávou. Text se zalamuje; co se nevejde, končí „…“ a odkazem na
podokno Topí AI (celá zpráva a historie).

Čistý modul bez HA (testovatelný): `vykresli(nahore, dole, rezim, na_mistni)` → PNG.
"""
from __future__ import annotations

import io
import os
from typing import Callable

from PIL import Image, ImageDraw, ImageFont

SIRKA, VYSKA = 1200, 400
MERITKO = 2                      # kreslí se 2× větší kvůli ostrosti

C_LISTA = (30, 41, 59)
C_LISTA_TEXT = (255, 255, 255)
C_LISTA_TLUM = (203, 213, 225)
C_RAM = (203, 213, 225)
C_BILA = (255, 255, 255)
C_SEDA = (243, 244, 246)
C_TEXT = (17, 24, 39)
C_TLUM = (107, 114, 128)
C_ODKAZ = (37, 99, 235)

# typ -> (znak, barva kolečka, popisek)
TYPY = {
    "ok": ("✔", (22, 163, 74), ""),
    "zmena": ("⚙", (37, 99, 235), "Změna"),
    "navrh": ("★", (8, 145, 178), "Návrh"),
    "otazka": ("?", (217, 119, 6), "Otázka"),
    "info": ("i", (100, 116, 139), ""),
    "uzivatel": ("✎", (124, 58, 237), ""),
}

_FONT = os.path.join(os.path.dirname(__file__), "fonts", "DejaVuSans.ttf")


def _font(size: int, tucne: bool = False):
    kandidati = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if tucne else None,
        _FONT,
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/dejavu/DejaVuSans.ttf",
    ]
    for p in kandidati:
        if not p:
            continue
        try:
            return ImageFont.truetype(p, size)
        except OSError:
            continue
    return ImageFont.load_default()


def _zalom(d: ImageDraw.ImageDraw, text: str, font, sirka: float) -> list[str]:
    radky: list[str] = []
    for odst in (text or "").split("\n"):
        slova, akt = odst.split(), ""
        for s in slova:
            zkus = f"{akt} {s}".strip()
            if d.textlength(zkus, font=font) <= sirka:
                akt = zkus
            else:
                if akt:
                    radky.append(akt)
                akt = s
        radky.append(akt)
    return [r for r in radky if r is not None]


def _zkrat(d, radky: list[str], font, sirka: float, maxr: int) -> tuple[list[str], bool]:
    if len(radky) <= maxr:
        return radky, False
    out = radky[:maxr]
    posl = out[-1]
    while posl and d.textlength(posl + " …", font=font) > sirka:
        posl = posl[:-1]
    out[-1] = posl.rstrip() + " …"
    return out, True


def _hlavicka(z: dict, na_mistni: Callable) -> str:
    od = z.get("od") or "AI"
    t = na_mistni(z.get("cas")) if z.get("cas") else None
    cas = f" · {t.day}. {t.month}. {t:%H:%M}" if t else ""
    popis = TYPY.get(z.get("typ"), TYPY["info"])[2]
    return f"{od}{cas}" + (f" · {popis}" if popis else "")


def vykresli(nahore: dict | None, dole: dict | None, rezim: str,
             na_mistni: Callable[[str | None], object], topi: bool = True,
             plany: list[str] | None = None) -> bytes:
    m = MERITKO
    W, H = SIRKA * m, VYSKA * m
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    pad = 0

    # lišta
    lh = 56 * m
    d.rounded_rectangle((pad, 0, W - 1, lh), 14 * m, fill=C_LISTA)
    tecka = (34, 197, 94) if topi else (148, 163, 184)
    r0 = 8 * m
    d.ellipse((22 * m, lh / 2 - r0, 22 * m + 2 * r0, lh / 2 + r0), fill=tecka)
    d.text((22 * m + 2 * r0 + 12 * m, lh / 2), "Topí AI", font=_font(26 * m, True),
           fill=C_LISTA_TEXT, anchor="lm")
    otevrit = "Otevřít ›"
    f_ot = _font(20 * m, True)
    d.text((W - 22 * m, lh / 2), otevrit, font=f_ot, fill=C_LISTA_TEXT, anchor="rm")
    x_rez = W - 22 * m - d.textlength(otevrit, font=f_ot) - 24 * m
    d.text((x_rez, lh / 2), rezim, font=_font(19 * m), fill=C_LISTA_TLUM, anchor="rm")
    y = lh + 10 * m

    def ramecek(z: dict, y0: int, velky: bool, vyska: int) -> bool:
        bg = C_BILA if velky else C_SEDA
        d.rounded_rectangle((pad, y0, W - 1, y0 + vyska), 14 * m, fill=bg, outline=C_RAM, width=2 * m)
        znak, barva, _ = TYPY.get(z.get("typ"), TYPY["info"])
        r = (17 if velky else 14) * m
        cx, cy = 22 * m + r, y0 + 18 * m + r
        d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=barva)
        d.text((cx, cy), znak, font=_font(int(r * 1.15), True), fill=C_BILA, anchor="mm")
        d.text((cx + r + 14 * m, cy), _hlavicka(z, na_mistni),
               font=_font((20 if velky else 17) * m, True),
               fill=C_TEXT if velky else C_TLUM, anchor="lm")
        font = _font((28 if velky else 21) * m)
        sirka = W - 2 * pad - 44 * m
        radky = _zalom(d, str(z.get("text") or ""), font, sirka)
        rad_v = int((28 if velky else 21) * m * 1.35)
        prostor = vyska - (cy - y0) - r - 18 * m - (34 * m if velky else 0)
        maxr = max(1, prostor // rad_v)
        radky, zkraceno = _zkrat(d, radky, font, sirka, maxr)
        ty = cy + r + 12 * m
        for rr in radky:
            d.text((22 * m, ty), rr, font=font, fill=C_TEXT if velky else C_TLUM)
            ty += rad_v
        if velky:
            if z.get("typ") == "navrh":
                pozn = "Použít / Zahodit – tlačítka pod oknem"
            elif plany:
                pozn = "Naplánováno: " + " · ".join(plany)
            elif zkraceno:
                pozn = "Celá zpráva v Topí AI ›"
            else:
                pozn = ""
            if pozn:
                d.text((W - 22 * m, y0 + vyska - 14 * m), pozn, font=_font(18 * m, True),
                       fill=C_ODKAZ, anchor="rb")
        return zkraceno

    horni_v = 205 * m if dole else (VYSKA * m - y - 2)
    ramecek(nahore or {"typ": "info", "text": "—"}, y, True, horni_v)
    y += horni_v + 10 * m
    if dole:
        ramecek(dole, y, False, VYSKA * m - y - 2)

    img = img.resize((SIRKA, VYSKA), Image.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()
