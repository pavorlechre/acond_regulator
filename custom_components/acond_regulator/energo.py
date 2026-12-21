"""Energetická bilance domu – krok 0 Energotermy (Pavle 9.–11. 12. 2026).

Běží pod VŠEMI strategiemi a nic neřídí: jen počítá, kolik tepla dům ztrácí
(TZ), kolik ho dostal a kolik mu chybí nebo přebývá. Z toho žije Energoterma
(energoterma.py), okno ve zdi „Energie v domě", export dat i balík Topí AI.

PRINCIP
-------
- TZ = UA × (cíl − venku teď) [kW]. UA (W/K) nastaví AI do number.mar_energo_ua;
  0 = automat z denních bodů (denní teplo do domu / průměr ΔT za den, 14 dní).
  TZ leží na ose ΔT – jedna křivka platí pro každý cíl (útlum, Okna, Den/noc).
- Dodáno do domu = okamžitý tepelný výkon (30028). Při TUV 0 (teplo jde do bojleru).
  Při odmrazu kalorimetricky: K × (výstup − zpátečka − offset), kde K a offset jsou
  z běhu PŘED odmrazem (průtok primáru, otáčky čerpadla nezměněné). Hlášený výkon
  je při odmrazu kladný a falešný – fyzikálně se teplo z vody bere.
- Dluh = ∫(TZ − dodáno) dt, plynule zapomíná (τ 4 h ≈ podlaha): co je starší než
  podlaha, už musí ukázat teploměr. Pevné okno („karusel") má ozvěnu – splacený
  dluh by po vypadnutí z okna vylezl jako přebytek.
- Energie v domě E = −(dluh + C × (cíl − místnost)), C = UA × 200 h. Nahoru
  přebytek, dolů dluh. Místnost je jediná skutečná míra – kotví bilanci, ať neujede
  (kamna, slunce, lidé, chybná TZ).
- Bilance je vždy reálná: předpověď do ní nikdy nevstupuje (Pavle 11. 12.).
- Nulování: zapnutí Energotermy (přepnutí na Ekvitermu a zpět) – např. po krbu.

Selhání čidel = díra v bilanci (úsek > 5 min se nepřipíše), ne vymyšlená energie.
"""

from __future__ import annotations

import logging
import time
from datetime import timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import (
    ACOND_BIT_DEFROST,
    ACOND_BIT_TUV,
    ACOND_COMP_BIT,
    ACOND_INDOOR,
    ACOND_OUTDOOR,
    ACOND_OUTLET,
    ACOND_RETURN_ACT,
    ACOND_TEPELNY_VYKON,
    DOMAIN,
    E_BOD_HODIN_MIN,
    E_BOD_BEH_HODIN_MIN,
    E_C_HODIN,
    E_DLUH_MAX,
    E_MEZERA_S,
    E_MISTNOST_HNED,
    E_MISTNOST_POTVRZENI_S,
    E_PRUTOK_MIN_VZORKU,
    E_PRUTOK_POLOCAS_MIN,
    E_START_DEFAULT,
    E_STOP_DEFAULT,
    E_STORE_VERSION,
    E_TIK_S,
    E_UA_DNU,
    E_UA_DNU_MIN,
    E_ZAPOMINANI_S,
    signal_e_updated,
)

_LOGGER = logging.getLogger(__name__)
_UNKNOWN = ("unknown", "unavailable", "", None)


class Prutok:
    """Konstanta průtoku primáru z běhu: ΔT = a × P + b (lineární regrese s
    exponenciálním zapomínáním). K = 1/a [kW/K], offset čidel = b [K]."""

    def __init__(self) -> None:
        self.n = self.sx = self.sy = self.sxx = self.sxy = 0.0

    def pridej(self, p_kw: float, dt_k: float) -> None:
        f = 0.5 ** (1.0 / E_PRUTOK_POLOCAS_MIN)
        self.n = self.n * f + 1
        self.sx = self.sx * f + p_kw
        self.sy = self.sy * f + dt_k
        self.sxx = self.sxx * f + p_kw * p_kw
        self.sxy = self.sxy * f + p_kw * dt_k

    def konstanta(self) -> tuple[float, float] | None:
        if self.n < E_PRUTOK_MIN_VZORKU:
            return None
        d = self.n * self.sxx - self.sx * self.sx
        if d <= 1e-6:
            return None
        a = (self.n * self.sxy - self.sx * self.sy) / d
        b = (self.sy - a * self.sx) / self.n
        if not 0.05 <= a <= 5.0 or abs(b) > 3.0:
            return None
        return 1.0 / a, b

    def as_dict(self) -> list:
        return [self.n, self.sx, self.sy, self.sxx, self.sxy]

    def z_dict(self, v) -> None:
        try:
            self.n, self.sx, self.sy, self.sxx, self.sxy = (float(x) for x in v)
        except (TypeError, ValueError):
            pass


def energie_v_dome(dluh: float, ua_kw: float, cil: float, mistnost: float) -> float:
    """E = −(dluh + C × (cíl − místnost)), C = UA × 200 h. Nahoru přebytek."""
    return -(dluh + ua_kw * E_C_HODIN * (cil - mistnost))


class EnergoBilance:
    """Bilance domu. Tik á E_TIK_S, Store přežije restart."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, coordinator) -> None:
        self.hass = hass
        self.entry = entry
        self.coordinator = coordinator
        self._store: Store = Store(hass, E_STORE_VERSION, f"{DOMAIN}_energo_{entry.entry_id}")
        self._unsubs: list = []

        self.ua_nastaveno = 0.0            # W/K z number.mar_energo_ua (0 = automat)
        self.start = E_START_DEFAULT       # prahy Energotermy (kWh), sem kvůli oknu a exportu
        self.stop = E_STOP_DEFAULT
        self.dluh = 0.0                    # kWh, + = dům dluží
        self.prutok = Prutok()
        self.body: list[dict] = []         # denní body TZ: {d, q, dt, h[, w]}
        self._den: str | None = None       # rozpracovaný den
        self._den_q = 0.0                  # kWh do domu dnes
        self._den_dt = 0.0                 # Σ ΔT·h
        self._den_h = 0.0                  # h dat dnes
        self._den_qb = 0.0                 # kWh do domu za běhu kompresoru (Průkaz domu)
        self._den_wb = 0.0                 # Σ (zpátečka − místnost)·h za běhu, mimo TUV/odmraz
        self._den_bh = 0.0                 # h běhu k tomu
        self.odmraz_dnes = 0.0             # kWh (záporné = ztráta)
        self._t: float | None = None       # monotonic posledního tiku

        # živé hodnoty (pro okno, export, řízení)
        self.tz: float | None = None       # kW
        self.dodano: float | None = None   # kW do domu
        self.odmraz_kw: float | None = None
        self.energie: float | None = None  # kWh
        self.mistnost_clen: float | None = None
        self.mistnost: float | None = None   # potvrzená místnost (bez blikání čidla)
        self._kand: float | None = None
        self._kand_od = 0.0

    # ------------------------------------------------------------------ #
    @property
    def ua_auto(self) -> float | None:
        """W/K z denních bodů: Σ teplo / Σ (ΔT × 24 h)."""
        b = self.body[-E_UA_DNU:]
        if len(b) < E_UA_DNU_MIN:
            return None
        q = sum(x["q"] for x in b)
        dth = sum(x["dt"] for x in b)
        if dth <= 0 or q <= 0:
            return None
        return round(q / dth * 1000.0, 0)

    @property
    def ua(self) -> float | None:
        """Platné UA (W/K): nastavené AI, jinak automat, jinak None."""
        if self.ua_nastaveno > 0:
            return self.ua_nastaveno
        return self.ua_auto

    @property
    def ua_zdroj(self) -> str:
        if self.ua_nastaveno > 0:
            return "nastaveno (AI)"
        return "automat z dat" if self.ua_auto is not None else "zatím nezměřeno"

    def odmraz_vykon_w(self) -> float | None:
        """Kalorimetrický výkon při odmrazu (W, záporný = bere z vody). Pro Statistiku."""
        return None if self.odmraz_kw is None else self.odmraz_kw * 1000.0

    def as_attr(self) -> dict:
        r1 = lambda v: None if v is None else round(v, 2)  # noqa: E731
        k = self.prutok.konstanta()
        return {
            "dluh": r1(self.dluh),
            "mistnost_clen": r1(self.mistnost_clen),
            "mistnost": self.mistnost,
            "tz": r1(self.tz),
            "dodano": r1(self.dodano),
            "ua": self.ua,
            "ua_zdroj": self.ua_zdroj,
            "ua_auto": self.ua_auto,
            "c_dom": None if self.ua is None else round(self.ua * E_C_HODIN / 1000.0, 1),
            "start": self.start,
            "stop": self.stop,
            "odmraz_dnes": round(self.odmraz_dnes, 2),
            "teplo_dnes": round(self._den_q, 1),
            "prutok_kw_k": None if k is None else round(k[0], 2),
            "offset_cidel": None if k is None else round(k[1], 2),
            "body": self.body[-E_UA_DNU:],
        }

    def nuluj(self) -> None:
        """Zapnutí Energotermy: dluh od nuly (po krbu apod.). UA a body zůstávají."""
        _LOGGER.info("Energoterma: bilance vynulována (dluh %.2f kWh)", self.dluh)
        self.dluh = 0.0
        self._prepocti_energii()
        self.hass.async_create_task(self._save())
        self._notify()

    def set_ua(self, value: float) -> None:
        self.ua_nastaveno = max(0.0, float(value))

    def set_start(self, value: float) -> None:
        self.start = float(value)

    def set_stop(self, value: float) -> None:
        self.stop = float(value)

    async def async_apply_config(self) -> None:
        self._prepocti_energii()
        self._notify()

    # ------------------------------------------------------------------ #
    async def async_load(self) -> None:
        data = await self._store.async_load()
        if not isinstance(data, dict):
            return
        try:
            self.dluh = float(data.get("dluh") or 0.0)
        except (TypeError, ValueError):
            self.dluh = 0.0
        self.prutok.z_dict(data.get("prutok"))
        self.body = [b for b in (data.get("body") or []) if isinstance(b, dict)][-60:]
        den = data.get("den") or {}
        if den.get("d") == dt_util.now().date().isoformat():
            self._den = den.get("d")
            self._den_q = float(den.get("q") or 0.0)
            self._den_dt = float(den.get("dt") or 0.0)
            self._den_h = float(den.get("h") or 0.0)
            self._den_qb = float(den.get("qb") or 0.0)
            self._den_wb = float(den.get("wb") or 0.0)
            self._den_bh = float(den.get("bh") or 0.0)
            self.odmraz_dnes = float(den.get("o") or 0.0)

    async def _save(self) -> None:
        await self._store.async_save({
            "dluh": round(self.dluh, 4),
            "prutok": self.prutok.as_dict(),
            "body": self.body[-60:],
            "den": {"d": self._den, "q": round(self._den_q, 3), "dt": round(self._den_dt, 3),
                    "h": round(self._den_h, 4), "o": round(self.odmraz_dnes, 3),
                    "qb": round(self._den_qb, 3), "wb": round(self._den_wb, 3),
                    "bh": round(self._den_bh, 4)},
        })

    async def async_start(self) -> None:
        self._unsubs.append(async_track_time_interval(
            self.hass, self._on_time, timedelta(seconds=E_TIK_S)))
        self._tik()

    def shutdown(self) -> None:
        for u in self._unsubs:
            u()
        self._unsubs.clear()

    @callback
    def _on_time(self, _now) -> None:  # noqa: ANN001
        self._tik()

    # ------------------------------------------------------------------ #
    def _tik(self) -> None:
        now = time.monotonic()
        dt_s = None if self._t is None else now - self._t
        self._t = now
        self._prepni_den()

        te = self._num(ACOND_OUTDOOR)
        room = self._num(ACOND_INDOOR)
        cil = self.coordinator.room_set()
        ret = self._num(ACOND_RETURN_ACT)
        out = self._num(ACOND_OUTLET)
        vykon = self._vykon_kw()
        tuv = self._on(ACOND_BIT_TUV)
        odm = self._on(ACOND_BIT_DEFROST)
        bezi = self._on(ACOND_COMP_BIT)

        # konstanta průtoku: běh na dům bez TUV/odmrazu, rozumný výkon (á minutu)
        if (bezi and not tuv and not odm and vykon is not None and vykon > 0.5
                and ret is not None and out is not None and dt_s is not None):
            self._vzorek_s = getattr(self, "_vzorek_s", 0.0) + dt_s
            if self._vzorek_s >= 60:
                self._vzorek_s = 0.0
                self.prutok.pridej(vykon, out - ret)

        # dodáno do domu
        self.odmraz_kw = None
        if odm:
            # teplo odmrazu kalorimetricky – i když běží TUV (pro Statistiku, 12. 12.)
            k = self.prutok.konstanta()
            if k is not None and ret is not None and out is not None:
                self.odmraz_kw = k[0] * (out - ret - k[1])
        if tuv:
            q = 0.0                              # odmraz v TUV bere z bojleru, ne z domu
        elif odm:
            q = self.odmraz_kw if self.odmraz_kw is not None else 0.0   # neznáme průtok -> 0
        elif bezi and vykon is not None:
            q = max(0.0, vykon)
        elif bezi:
            q = None
        else:
            q = 0.0
        self.dodano = q

        ua = self.ua
        self.tz = (max(0.0, ua / 1000.0 * (cil - te))
                   if None not in (ua, cil, te) else None)

        if dt_s is not None and 0 < dt_s <= E_MEZERA_S and q is not None:
            h = dt_s / 3600.0
            self._den_q += q * h
            if odm and self.odmraz_kw is not None:
                self.odmraz_dnes += self.odmraz_kw * h
            if room is not None and te is not None:
                self._den_dt += (room - te) * h
                self._den_h += h
            # Průkaz domu: jak teplá voda (zpátečka) dům ohřeje – charakteristika otopné
            # soustavy pro návrh křivky. JEN když kompresor běží a dodává teplo domu:
            # v pauze zpátečka chladne (17–20 °C) a průměr by návrh křivky stáhl o 1,5–2 K
            # dolů (Pavel 21. 12. 2026). Mimo TUV a odmraz (tam zpátečka nepatří domu).
            if (room is not None and ret is not None and not tuv and not odm
                    and bezi and q is not None and q > 0):
                self._den_qb += q * h
                self._den_wb += (ret - room) * h
                self._den_bh += h
            if self.tz is not None:
                self.dluh += (self.tz - q) * h
                self.dluh -= self.dluh * dt_s / E_ZAPOMINANI_S
                self.dluh = max(-E_DLUH_MAX, min(E_DLUH_MAX, self.dluh))
        self._prepocti_energii(room, cil)
        if getattr(self, "_ulozeno", 0.0) + 300 < now:
            self._ulozeno = now
            self.hass.async_create_task(self._save())
        self._notify()

    def _prepocti_energii(self, room: float | None = None, cil: float | None = None) -> None:
        if room is None:
            room = self._num(ACOND_INDOOR)
        room = self._potvrd_mistnost(room)
        if cil is None:
            cil = self.coordinator.room_set()
        ua = self.ua
        if None in (ua, room, cil):
            self.energie = None
            self.mistnost_clen = None
            return
        self.mistnost_clen = -(ua / 1000.0) * E_C_HODIN * (cil - room)
        self.energie = energie_v_dome(self.dluh, ua / 1000.0, cil, room)

    def _potvrd_mistnost(self, room: float | None) -> float | None:
        """Místnost pro bilanci bez blikání čidla (Pavle 12. 12. 2026).

        Změna o 0,1 °C platí, až vydrží 10 min beze změny (vrátí-li se, nic se
        nestalo); změna o víc než 0,1 °C (větrání) platí hned.
        """
        if room is None:
            return None
        p = self.mistnost
        if p is None or abs(room - p) > E_MISTNOST_HNED:
            self.mistnost, self._kand = room, None
        elif abs(room - p) < 0.005:
            self._kand = None
        else:
            now = time.monotonic()
            if self._kand is None or abs(room - self._kand) >= 0.005:
                self._kand, self._kand_od = room, now
            elif now - self._kand_od >= E_MISTNOST_POTVRZENI_S:
                self.mistnost, self._kand = room, None
        return self.mistnost

    def _prepni_den(self) -> None:
        dnes = dt_util.now().date().isoformat()
        if self._den is None:
            self._den = dnes
            return
        if dnes == self._den:
            return
        if self._den_h >= E_BOD_HODIN_MIN and self._den_q > 0:
            # bod přepočtený na celý den (ΔT·24 h), ať chybějící hodiny nezkreslí UA
            bod = {"d": self._den, "q": round(self._den_q * 24 / self._den_h, 2),
                   "dt": round(self._den_dt / self._den_h * 24, 2),
                   "h": round(self._den_h, 1)}
            if self._den_bh >= E_BOD_BEH_HODIN_MIN and self._den_wb > 0:
                # teplo za běhu (kWh) a Σ (zpátečka − místnost) × h za běhu (K·h)
                bod["qb"] = round(self._den_qb, 2)
                bod["wb"] = round(self._den_wb, 2)
                bod["bh"] = round(self._den_bh, 1)
            self.body.append(bod)
            self.body = self.body[-60:]
            _LOGGER.info("Energoterma: denní bod %s – %.1f kWh, ΔT Ø %.1f K -> UA automat %s W/K",
                         self._den, self._den_q, self._den_dt / self._den_h, self.ua_auto)
        self._den = dnes
        self._den_q = self._den_dt = self._den_h = 0.0
        self._den_qb = self._den_wb = self._den_bh = 0.0
        self.odmraz_dnes = 0.0
        self.hass.async_create_task(self._save())

    def _vykon_kw(self) -> float | None:
        st = self.hass.states.get(ACOND_TEPELNY_VYKON)
        if st is None or st.state in _UNKNOWN:
            return None
        try:
            v = float(st.state)
        except (TypeError, ValueError):
            return None
        unit = str(st.attributes.get("unit_of_measurement") or "").strip().lower()
        return v if unit == "kw" else v / 1000.0

    def _notify(self) -> None:
        async_dispatcher_send(self.hass, signal_e_updated(self.entry.entry_id))

    def _on(self, entity_id: str) -> bool:
        st = self.hass.states.get(entity_id)
        return st is not None and st.state == "on"

    def _num(self, entity_id: str) -> float | None:
        st = self.hass.states.get(entity_id)
        if st is None or st.state in _UNKNOWN:
            return None
        try:
            return float(st.state)
        except (TypeError, ValueError):
            return None
