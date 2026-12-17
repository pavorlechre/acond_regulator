"""Průkaz domu – sběr vstupů z MaR a vánoční výzdoba (Vánoce 2026).

Nic neřídí. Drží tři čísla z okna (teplota v domě, cena kWh, ztráta podle
PENB) a volbu výzdoby, sbírá naměřené hodnoty z bilance domu (energo.py) a
Statistiky a předává je čistému výpočtu (prukaz_vypocet.py).

Výzdoba schématu: Automaticky = 24. 12. – 6. 1., Zapnuto / Vypnuto ručně.
Tlačítko Průkaz domu v podmenu Statistiky se objeví od Štědrého dne (nebo
hned, když je výzdoba Zapnuto – na vyzkoušení).
"""

from __future__ import annotations

import datetime as dt

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import async_track_time_change
from homeassistant.util import dt as dt_util

from .const import (
    CURVE_Y_DEFAULT,
    MODE_DEFROST,
    MODE_HEAT,
    MODE_TUV,
    PERIOD_DAY_PREFIX,
    PRUKAZ_CENA_DEFAULT,
    PRUKAZ_OD,
    PRUKAZ_TEPLOTA_DEFAULT,
    RING_DAYS,
    VANOCE_AUTO,
    VANOCE_VYP,
    VANOCE_ZAP,
    signal_prukaz_updated,
)
from .prukaz_vypocet import Vstup, spocitej


class Prukaz:
    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, coordinator, energo, stats) -> None:
        self.hass = hass
        self.entry = entry
        self.coordinator = coordinator
        self.energo = energo
        self.stats = stats
        self.teplota = PRUKAZ_TEPLOTA_DEFAULT
        self.cena = PRUKAZ_CENA_DEFAULT
        self.penb = 0.0
        self.vanoce = VANOCE_AUTO
        self._unsub = None

    # ---- nastavení z entit ----------------------------------------------- #
    def set_teplota(self, v: float) -> None:
        self.teplota = float(v)

    def set_cena(self, v: float) -> None:
        self.cena = float(v)

    def set_penb(self, v: float) -> None:
        self.penb = float(v)

    def set_vanoce(self, v: str) -> None:
        self.vanoce = v if v in (VANOCE_AUTO, VANOCE_ZAP, VANOCE_VYP) else VANOCE_AUTO
        self._notify()

    async def async_apply_config(self) -> None:   # volá FveNumber po změně
        self._notify()

    # ---- kalendář ---------------------------------------------------------- #
    @staticmethod
    def je_vanocni_obdobi(d: dt.date) -> bool:
        return (d.month == 12 and d.day >= 24) or (d.month == 1 and d.day <= 6)

    @property
    def vyzdoba(self) -> bool:
        if self.vanoce == VANOCE_ZAP:
            return True
        if self.vanoce == VANOCE_VYP:
            return False
        return self.je_vanocni_obdobi(dt_util.now().date())

    @property
    def odemceno(self) -> bool:
        return self.vanoce == VANOCE_ZAP or dt_util.now().date() >= dt.date(*PRUKAZ_OD)

    def start(self) -> None:
        # o půlnoci se může změnit výzdoba i odemčení
        self._unsub = async_track_time_change(self.hass, self._pulnoc, hour=0, minute=0, second=5)

    def shutdown(self) -> None:
        if self._unsub:
            self._unsub()
            self._unsub = None

    @callback
    def _pulnoc(self, _now) -> None:  # noqa: ANN001
        self._notify()

    def _notify(self) -> None:
        async_dispatcher_send(self.hass, signal_prukaz_updated(self.entry.entry_id))

    # ---- výpočet ----------------------------------------------------------- #
    def vstup(self) -> Vstup:
        e = self.energo
        body = list(getattr(e, "body", []) or [])
        st = self.stats
        sum_ = {"tt": 0.0, "et": 0.0, "to": 0.0, "eo": 0.0, "eu": 0.0, "tu": 0.0}
        dni = 0
        tout_s = tin_s = 0.0
        tout_n = tin_n = 0
        for back in range(1, RING_DAYS):            # uzavřené dny (bez dneška)
            per = f"{PERIOD_DAY_PREFIX}{back}"
            el_t = st.energy("el", MODE_HEAT, per)
            if el_t is None:
                break
            dni += 1
            sum_["tt"] += st.energy("tep", MODE_HEAT, per) or 0.0
            sum_["et"] += el_t
            sum_["to"] += st.energy("tep", MODE_DEFROST, per) or 0.0
            sum_["eo"] += st.energy("el", MODE_DEFROST, per) or 0.0
            sum_["eu"] += st.energy("el", MODE_TUV, per) or 0.0
            sum_["tu"] += st.energy("tep", MODE_TUV, per) or 0.0
            to = st.avg_temp("out", per)
            ti = st.avg_temp("in", per)
            if to is not None:
                tout_s += to
                tout_n += 1
            if ti is not None:
                tin_s += ti
                tin_n += 1
        c = self.coordinator
        return Vstup(
            ua=e.ua,
            ua_dni=min(len(body), 14),
            ua_zdroj=e.ua_zdroj,
            ti=self.teplota,
            cena=self.cena,
            penb_kw=self.penb,
            vyska=getattr(self.hass.config, "elevation", None),
            body=body[-14:],
            strop_zp=float(getattr(c, "strop_zp", 40.0)),
            krivka_ted=list(getattr(c, "curve_y", CURVE_Y_DEFAULT)),
            st_dni=dni,
            st_tep_top=sum_["tt"], st_el_top=sum_["et"],
            st_tep_odm=sum_["to"], st_el_odm=sum_["eo"],
            st_el_tuv=sum_["eu"], st_tep_tuv=sum_["tu"],
            st_t_out=(tout_s / tout_n) if tout_n else None,
            st_t_in=(tin_s / tin_n) if tin_n else None,
        )

    def spocitej(self) -> dict:
        r = spocitej(self.vstup())
        r["penb_zadano"] = self.penb
        r["vyzdoba"] = self.vyzdoba
        r["datum"] = dt_util.now().strftime("%-d. %-m. %Y")
        return r
