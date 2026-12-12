"""Energie v domě — „okno ve zdi“ Energotermy (Pavle 10. 12. 2026). Stejné ladění jako mini_teploty_png.

Kreslí se místo malých Teplot, když je zapnutá Energoterma (image.mar_teploty_mini).

Nahoře ENERGIE V DOMĚ: bilance za 6 h (nahoru přebytek, dolů dluh), pásma podle prahů stop/start,
nula plnou čarou. Vpravo oko energie (sloupec, stejná pásma, stupnice kWh, hodnota teď) a oko VÝKON:
střed = TZ (tenká čárka), skutečný výkon proti TZ (zelená = rovnováha, červená = dům se nabíjí,
modrá = vybíjí) = rychlost změny oka energie; tučně skutečný výkon, pod ním (chce) v závorce,
náznak stupnice v kW. V TUV žluté, v odmrazu šedé (i odmraz uvnitř TUV).
Dole TEPLOTA MÍSTNOSTI: cíl čárkovaně zeleně, odchylka červeně nad / modře pod (jako Teploty).
"""
from __future__ import annotations
import math
from dataclasses import dataclass, field
from datetime import datetime
from io import BytesIO
from PIL import Image, ImageDraw
from .teploty_png import BLU, INK, MUT, PAS, PAS_TUV, RED, ROOM, TGT, TUV_RGB, _fmt, _font, useky_barev
from .mini_teploty_png import W, H, S, VYSTUP, POZADI

L, R = 2, W - 90            # graf; vpravo dvě oka s hodnotami
OKO1 = (R + 2, R + 9)
OKO2 = (R + 40, R + 47)
P1 = (16, 112)              # energie
P2 = (132, 184)             # místnost
ROZESTUP = 10
TOL, ROZ = 0.3, 3.0         # oko výkonu: zelené ±0,3 kW kolem TZ, rozsah ±3 kW (ideálně slider max − TZ)

@dataclass
class EnergieData:
    casy: list[datetime]
    bilance: list[float | None]     # kWh, + přebytek / − dluh
    mistnost: list[float | None]
    cil: list[float | None]
    pas: list[bool]                 # TUV
    vykon: float | None = None      # kW teď (skutečný)
    chce: float | None = None       # kW teď (Energoterma; 0 = pauza)
    tz: float | None = None         # kW teď — tepelná ztráta domu
    odmraz: list[bool] = field(default_factory=list)
    stop: float = 1.5
    start: float = -0.5

def _k(v): return (f"{v:+.1f}").replace(".", ",").replace("-", "−")
def _c(v): return (f"{v:.1f}").replace(".", ",").replace("-", "−")

def vykresli(d: EnergieData) -> bytes:
    n = len(d.casy)
    img = Image.new("RGB", (W * S, H * S), POZADI)
    g = ImageDraw.Draw(img, "RGBA")
    X = lambda i: (L + (R - L) * i / max(n - 1, 1)) * S
    def Yf(panel, lo, hi):
        t, b = panel
        return lambda v: (b - (b - t) * (min(hi, max(lo, v)) - lo) / (hi - lo)) * S
    def schody(rada, Y):
        u = []
        for i in range(n):
            v = rada[i]
            if v is None: continue
            if u: u.append((X(i), u[-1][1]))
            u.append((X(i), Y(v)))
        return u
    def carkovane(pts, col, w, on=4, off=3):
        for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
            dl = math.hypot(x1 - x0, y1 - y0); pos, k = 0.0, True
            while pos < dl:
                kus = min((on if k else off) * S, dl - pos)
                if k:
                    a, b = pos / dl, (pos + kus) / dl
                    g.line([(x0+(x1-x0)*a, y0+(y1-y0)*a), (x0+(x1-x0)*b, y0+(y1-y0)*b)], fill=col, width=int(w*S))
                pos += kus; k = not k
    def predel(y, napis):                    # nadpis uprostřed dělicí čáry, tenčí písmo
        f = _font(8.5, False); sir = g.textlength(napis, font=f) / S; xm = (L + R) / 2
        g.line([(L*S, y*S), ((xm - sir/2 - 4)*S, y*S)], fill=MUT + (90,), width=S)
        g.line([((xm + sir/2 + 4)*S, y*S), (R*S, y*S)], fill=MUT + (90,), width=S)
        g.text((xm*S, y*S), napis, fill=MUT, font=f, anchor="mm")
    def oko(x01, t, b, hranice, barva_teckou=None):
        x0, x1 = x01[0]*S, x01[1]*S
        maska = Image.new("L", img.size, 0)
        ImageDraw.Draw(maska).rounded_rectangle([x0, t, x1, b], radius=(x1-x0)//2, fill=255)
        vrstva = Image.new("RGB", img.size, POZADI); gv = ImageDraw.Draw(vrstva)
        if barva_teckou: gv.rectangle([x0, t, x1, b], fill=barva_teckou)
        else:
            ys, yt = hranice
            gv.rectangle([x0, t, x1, ys], fill=RED); gv.rectangle([x0, ys, x1, yt], fill=TGT); gv.rectangle([x0, yt, x1, b], fill=BLU)
        img.paste(vrstva, (0, 0), maska)
    posl = lambda r: next((v for v in reversed(r) if v is not None), None)
    t, b = P1[0] * S, P1[1] * S

    # ── energie ──
    vals = [v for v in d.bilance if v is not None] or [0.0]
    m = max(2.5, max(abs(v) for v in vals) + 0.5, d.stop + 1, -d.start + 1)
    Y1 = Yf(P1, -m, m)
    ys, yt = Y1(d.stop), Y1(d.start)
    g.rectangle([L*S, t, R*S, ys], fill=RED + (22,))
    g.rectangle([L*S, ys, R*S, yt], fill=TGT + (22,))
    g.rectangle([L*S, yt, R*S, b], fill=BLU + (22,))
    for od, do, je_odm in useky_barev(d.pas, d.odmraz):
        if od >= n - 1: continue
        g.rectangle([round(X(od)), t, round(X(min(do, n-1))) - 1, P2[1]*S], fill=PAS if je_odm else PAS_TUV[:3] + (40,))
    g.line([(L*S, Y1(0)), (R*S, Y1(0))], fill=MUT + (140,), width=S)
    carkovane([(L*S, ys), (R*S, ys)], RED + (200,), 1.0)
    carkovane([(L*S, yt), (R*S, yt)], BLU + (200,), 1.0)
    f7 = _font(7, True)
    g.text(((L+3)*S, ys - 2*S), f"stop {_k(d.stop)}", fill=RED, font=f7, anchor="ls")
    g.text(((L+3)*S, yt + 2*S), f"start {_k(d.start)}", fill=BLU, font=f7, anchor="lt")
    predel(8, "Energie v domě · 6 h")
    pts = [(X(i), Y1(v)) for i, v in enumerate(d.bilance) if v is not None]
    if len(pts) > 1: g.line(pts, fill=INK, width=int(1.7*S), joint="curve")

    # oko energie
    oko(OKO1, t, b, (ys, yt))
    ted = posl(d.bilance); x1 = OKO1[1]*S; xs = (OKO1[1] + 3) * S; f6 = _font(7, False)
    if ted is not None:
        g.line([(X(n-1), Y1(ted)), (x1 + 2*S, Y1(ted))], fill=INK, width=int(2.2*S))
    krok = next((k for k in (1, 2, 5, 10, 20, 50) if 2 * m / k <= 8), 100)   # nejvýš ~8 čísel (12. 12.)
    for v in range(-int(m)//krok*krok, int(m)+1, krok):
        y = Y1(v); g.line([(x1, y), (x1 + 2*S, y)], fill=MUT, width=S)
        if ted is None or abs(y - Y1(ted)) > 8*S:
            g.text((xs, y), "0" if v == 0 else _k(v).replace(",0", ""), fill=MUT, font=f6, anchor="lm")
    g.text((OKO1[0]*S, (P1[1]+6)*S), "kWh", fill=MUT, font=f6, anchor="lm")
    if ted is not None:
        g.text((xs, Y1(ted)), _k(ted), fill=INK, font=_font(9, True), anchor="lm")

    # oko výkonu — skutečný výkon proti TZ
    tuv_ted = bool(d.pas and d.pas[-1]); odm_ted = bool(d.odmraz and d.odmraz[-1])
    roz = ROZ
    if d.vykon is not None and d.tz is not None:
        roz = max(ROZ, abs(d.vykon - d.tz) + 0.2)
    Yv = Yf(P1, -roz, roz); vs, vt = Yv(TOL), Yv(-TOL)
    x2 = OKO2[1]*S; xv = (OKO2[1] + 3) * S
    if tuv_ted or odm_ted:                   # odmraz má přednost i uvnitř TUV (12. 12.)
        oko(OKO2, t, b, None, (200, 200, 202) if odm_ted else TUV_RGB)
    else:
        oko(OKO2, t, b, (vs, vt))
    tz_popis = True
    if d.tz is not None and not (tuv_ted or odm_ted):
        yv_ted = Yv(d.vykon - d.tz) if d.vykon is not None else None
        g.line([(OKO2[0]*S - 1*S, Yv(0)), (x2 + 3*S, Yv(0))], fill=INK + (170,), width=S)   # TZ tenkou čárkou
        if yv_ted is None or abs(Yv(0) - yv_ted) > 9*S:
            g.text((xv, Yv(0)), f"TZ {_c(d.tz)}", fill=MUT, font=f6, anchor="lm"); tz_popis = False
        for v in range(int(math.ceil((d.tz - roz) / 2)) * 2, int(d.tz + roz) + 1, 2):   # náznak stupnice v kW
            y = Yv(v - d.tz)
            if abs(y - Yv(0)) < 7*S: continue
            g.line([(x2, y), (x2 + 2*S, y)], fill=MUT, width=S)
            if yv_ted is None or abs(y - yv_ted) > 9*S:
                g.text((xv, y), str(v), fill=MUT, font=f6, anchor="lm")
    g.text((OKO2[0]*S, (P1[1]+6)*S), (f"TZ {_c(d.tz)} kW" if (d.tz is not None and tz_popis) else "kW"), fill=MUT, font=f6, anchor="lm")
    g.text(((OKO2[0]+OKO2[1])/2*S, (P1[0]-8)*S), "Výkon", fill=MUT, font=_font(8.5, False), anchor="mm")
    if tuv_ted or odm_ted:
        g.text((xv, Yv(0)), "odm." if odm_ted else "TUV", fill=MUT, font=_font(8, True), anchor="lm")
    elif d.vykon is not None and d.chce is not None and d.tz is not None:
        dv = d.vykon - d.tz; y = Yv(dv); yt_ = min(max(y, (P1[0]+9)*S), (P1[1]-9)*S)
        g.line([(OKO2[0]*S - 2*S, y), (x2 + 2*S, y)], fill=INK, width=int(2.2*S))
        g.text((xv, yt_ - 1*S), _c(d.vykon), fill=INK, font=_font(9, True), anchor="ls")
        g.text((xv, yt_ + 1*S), "(pauza)" if d.chce <= 0 else f"({_c(d.chce)})", fill=MUT, font=_font(8, True), anchor="lt")

    # ── místnost ──
    cil = posl(d.cil)
    if cil is None:
        cil = 22.0
    odch = [abs(a - c) for a, c in zip(d.mistnost, d.cil) if a is not None and c is not None]
    pul = max(0.4, (max(odch) if odch else 0) + 0.1)
    Y2 = Yf(P2, cil - pul, cil + pul)
    for i in range(n - 1):
        a, c = d.mistnost[i], d.cil[i]
        if a is None or c is None or a == c: continue
        y0, y1 = sorted((Y2(a), Y2(c)))
        if y1 - y0 >= 1: g.rectangle([round(X(i)), y0, round(X(i+1)) - 1, y1], fill=(RED if a > c else BLU) + (60,))
    carkovane(schody(d.cil, Y2), TGT + (200,), 1.1)
    p = schody(d.mistnost, Y2)
    if len(p) > 1: g.line(p, fill=ROOM, width=int(1.7*S), joint="curve")
    predel((P1[1] + P2[0]) / 2 + 3, "Teplota místnosti")
    hod = [(Y2(cil)/S, _fmt(cil), TGT)]
    if posl(d.mistnost) is not None:
        hod.append((Y2(posl(d.mistnost))/S, _fmt(posl(d.mistnost)), ROOM))
    hod.sort(key=lambda q: q[0]); yy = []
    for y, _, _ in hod: yy.append(min(max(y, (yy[-1] + ROZESTUP) if yy else P2[0] - 2), H - 5))
    for i in range(len(yy) - 2, -1, -1): yy[i] = min(yy[i], yy[i+1] - ROZESTUP)
    for (_, tx, c), y in zip(hod, yy): g.text(((OKO1[0]) * S, y*S), tx, fill=c, font=_font(9, True), anchor="lm")

    out = img.resize(VYSTUP, Image.LANCZOS); buf = BytesIO(); out.save(buf, format="PNG", optimize=True)
    return buf.getvalue()
