"""Energoterma – krok 1: řízení podlahového topení podle energetické bilance.

Přepínač v okně Ekviterma „Pro podlahové vytápění" (switch.mar_energoterma),
vylučuje se s R-Ekvitermou. Jen pod strategií Ekviterma a v Typu regulace Standard.
Bilanci počítá energo.py (krok 0) pod všemi strategiemi – tady se z ní jen řídí.

JAK (Pavle 9.–11. 12. 2026, simulace dvou testovacích domů)
-------------------------------------------------------------------------------
- Výkon, který Energoterma chce: P = TZ + k × (0 − E), k = 0,5 kW/kWh. Klid = výkon
  na TZ, energie na nule (obě oka ve zdi zelená).
- Výkon se drží STROPEM 40014: á 5 min strop += (P − skutečný) / (kW na jednotku),
  mezi minimem rozsahu a Max. výkonem (number.mar_energo_strop). 40008 = návnada (skutečná zpátečka + 2 K, nejvýš Strop
  zpátečky) -> Acond tlačí do stropu a na +2 °C sám nevypne.
- E nad prahem stop (a běh aspoň 2 h) -> pauza KAMENEM NETOPIT (podle Režimu
  vypínání – uživatel si volí TUV a protáčení). E pod prahem start (a pauza aspoň
  1 h) -> kámen Topit, strop z minima. Pauzu, kterou přebil jiný kámen (uživatel,
  Zebra, Den/noc), Energoterma sama neukončí. Zebra pod Energotermou funguje
  (zatím) – pro bilanci je její pauza jako TUV.
- TUV a odmraz: nic nepíše (ani slider), bilance běží dál; po TUV 3 min žádaná
  na Strop zpátečky (zbytek z bojleru), pak zase návnada. Řadě PRO strop na TUV
  uvolní tuv_strop.py – Energoterma do něj během TUV nesahá (15. 12.): pauza
  během TUV trvá a o startu se rozhodne až po TUV; zapnutí/návrat ze zálohy
  během TUV počká na konec TUV a za strop uživatele vezme hodnotu uloženou
  tuv_strop (ne uvolněné maximum); odchod během TUV předá originál tuv_strop.
- Pauzu přerušenou probuzením na TUV (cizí kámen START během pauzy, pak TUV –
  plán TUV / automatizace při Režimu VYP) po TUV Energoterma převezme zpět:
  energie ≤ start -> start (po min. pauze od začátku PŮVODNÍ pauzy), jinak pauzu
  obnoví (Pavle 14. 12.). Uživatelův Netopit nebo START bez TUV = pauza není naše.
- Výpadek čidla místnosti / Modbusu / neznámá TZ -> dočasně klasická Ekviterma
  (slider vrácen, 40008 píše coordinator) + věta ve Stavu regulace.
- Zapnutí vynuluje dluh (přepnutí na Ekvitermu a zpět = nulování, např. po krbu).
- Odchod (vypínač, jiná strategie, Bez MaR, mimo Standard) vrátí slider uživateli.

ŽÁDNÁ DÍRA (b49, Pavle 16. 12.: „ať TČ nemůže zůstat v díře a nic nedělat“)
- Pauza Energotermy (kámen Netopit s origin "e") je VŽDY buď její, nebo ukončená:
  převzetí s naším Netopit (po výpadku, po restartu) = pauzu si vezme zpět;
  odchod uprostřed vlastní pauzy (vypínač, jiná strategie, Bez MaR, záloha) útlum
  zruší a TČ předá Ekvitermě (při VYP/Léto kámen Topit, pod Bez MaR jen zruší útlum
  a jednou zapíše ekvitermní žádanou).
- Krátký výpadek dat (do E_VYPADEK_S) Energotermu neuvolní – jen počká.
- Restart HA: pauza, útlum a „náš kámen“ se obnoví ze Store; e_owns se nastaví už
  při načtení, takže Ekviterma nestihne zapsat svou žádanou dřív, než Energoterma převezme.
- Pojistka: dům dluží (E ≤ start), návnada visí 30 min a kompresor nenaskočil ->
  kámen Topit (nejvýš 1× za hodinu).
- Návnada zespodu: strop na minimu rozsahu a dům chce méně, než stroj dává -> 40008 =
  zpátečka − 1,2 K (pásmo ±0,5, jako strategie Minimum); TČ se samo stáhne na své
  skutečné minimum. Jakmile dům chce víc, zpátky návnada +2 K.

PŘEDNOSTI jako u R: kámen (suspend_write), útlum Netopit, FVE Topení (topeni_owns),
léto, vypnutý zápis -> Energoterma mlčí. Coordinator pod ní nezapisuje 40008 (e_owns).
"""

from __future__ import annotations

import asyncio
import logging
import time
from datetime import timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import (
    async_track_state_change_event,
    async_track_time_interval,
)
from homeassistant.helpers.storage import Store

from . import slider
from .const import (
    ACOND_BIT_DEFROST,
    ACOND_BIT_TUV,
    ACOND_CAPACITY,
    ACOND_COMP_BIT,
    ACOND_HP_ON,
    ACOND_INDOOR,
    ACOND_RETURN_ACT,
    ACOND_RETURN_READBACK,
    ACOND_RPM,
    ACOND_SUMMER,
    ACOND_TARGET,
    BOOST,
    DOMAIN,
    E_CAP_PRAH_KW,
    E_CAP_ZISK,
    E_CIZI_TUV_OKNO_S,
    E_K_DOROVNANI,
    E_KW_NA_JEDNOTKU,
    E_LAKANI_OPAKUJ_S,
    E_LAKANI_S,
    E_MIN_BEH_S,
    E_MIN_PAUZA_S,
    E_NAVNADA,
    E_PERIODA_S,
    E_STORE_VERSION,
    E_TIK_S,
    E_KAMEN_CEKEJ_S,
    E_VYPADEK_S,
    MIN_BAND,
    OFFMODE_PZ,
    MIN_TARGET_DIFF,
    MIN_WRITE_BRAKE_S,
    PZ_TARGET,
    R_PO_TUV_DRZ_S,
    R_PO_TUV_OKNO_S,
    STRATEGY_BEZ_MAR,
    STRATEGY_EKVITERM,
    signal_e_updated,
)

_LOGGER = logging.getLogger(__name__)
_UNKNOWN = ("unknown", "unavailable", "", None)

STAV_VYP = "vypnuto"
STAV_JINA = "jiná strategie"
STAV_CEKA = "čeká"
STAV_BEH = "běh"
STAV_PAUZA = "pauza"
STAV_START = "start"
STAV_TUV = "TUV/odmraz"
STAV_FVE = "vede FVE Topení"
STAV_ZALOHA = "záloha – klasická Ekviterma"


def chce_vykon(tz: float, energie: float, e_cil: float = 0.0) -> float:
    """P = TZ + k × (E_cíl − E) [kW] – před omezením na minimum a slider."""
    return tz + E_K_DOROVNANI * (e_cil - energie)


class EnergotermaController:
    """Smyčka Energotermy. Zapíná ji switch.mar_energoterma."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, coordinator, run, seq,
                 bilance) -> None:
        self.hass = hass
        self.entry = entry
        self.coordinator = coordinator
        self.run = run
        self.seq = seq
        self.bilance = bilance
        self._store: Store = Store(hass, E_STORE_VERSION, f"{DOMAIN}_energoterma_{entry.entry_id}")

        self.enabled = False
        self._held = False
        self._orig_cap: float | None = None
        self._paused = False
        self._pause_since = 0.0
        self._run_since = 0.0
        self._last_step = 0.0
        self._frozen = False
        self._frozen_tuv = False
        self._tuv_konec = -1e9
        self._klid_do = 0.0                 # po TUV/odmrazu chvíli nebrat výkon do průměru
        self._navnada: float | None = None
        self._vykon: list[tuple[float, float]] = []   # (monotonic, kW) běhu bez TUV/odmrazu
        self._was_running = False
        self._cizi_t: float | None = None        # kdy pauzu přebil cizí START (čeká se, jestli na TUV)
        self._tuv_v_pauze = False                # pauza přerušena probuzením na TUV
        self._chybi_od: float | None = None      # od kdy chybí data (krátký výpadek neuvolní)
        self._lakani_od: float | None = None     # od kdy návnada láká start (dům dluží)
        self._lakani_kamen = -1e9                # kdy naposled pojistka pustila Topit
        self._zespodu = False                    # návnada zespodu (strop na minimu, chce méně)
        self.strop = 0.0                         # number.mar_energo_strop (0 = bez omezení)
        self.strop_pod_minimem = False
        self._zespodu_zapis = -1e9
        self._busy = False
        self._unsubs: list = []
        self.tuv_strop = None                    # TuvStropController (řada PRO), nastaví __init__

        self.stav = STAV_VYP
        self.duvod: str | None = None
        self.chce: float | None = None
        self.zadana: float | None = None

    # ------------------------------------------------------------------ #
    def as_attr(self) -> dict:
        r = lambda v: None if v is None else round(v, 2)  # noqa: E731
        return {
            "aktivni": self.enabled,
            "stav": self.stav,
            "duvod": self.duvod,
            "chce": r(self.chce),
            "vykon": r(self.bilance.dodano),
            "tz": r(self.bilance.tz),
            "energie": r(self.bilance.energie),
            "strop": self._num(ACOND_CAPACITY) if self._held else None,
            "zapsana_zadana": self.zadana,
            "zespodu": self._zespodu,
            "max_vykon": self.strop or None,
            "max_pod_minimem": self.strop_pod_minimem,
        }

    def veta(self) -> str | None:
        if not self.enabled or self.stav in (STAV_VYP, STAV_JINA):
            return None
        cz = lambda v: "—" if v is None else f"{float(v):+.1f}".replace(".", ",").replace("-", "−")  # noqa: E731
        kw = lambda v: "—" if v is None else f"{float(v):.1f}".replace(".", ",")  # noqa: E731
        e = self.bilance.energie
        if self.stav == STAV_PAUZA:
            return f"Energoterma · pauza, energie {cz(e)} kWh, start pod {cz(self.bilance.start)}"
        if self.stav == STAV_BEH:
            return (f"Energoterma · běh {kw(self.bilance.dodano)} kW (chce {kw(self.chce)}"
                    f"{', na minimu' if self._zespodu else ''}), "
                    f"energie {cz(e)} kWh, pauza nad {cz(self.bilance.stop)}")
        if self.stav == STAV_ZALOHA:
            return f"Energoterma · {self.stav}" + (f" ({self.duvod})" if self.duvod else "")
        return f"Energoterma · {self.stav}" + (f" – {self.duvod}" if self.duvod else "")

    async def async_set_enabled(self, value: bool) -> None:
        value = bool(value)
        if value and not self.enabled:
            self.bilance.nuluj()                     # zapnutí = nulování bilance
        self.enabled = value
        if not self.enabled:
            await self.async_release()
        await self._tick()

    async def async_load(self) -> None:
        """Obnova po restartu HA (běží PŘED platformami a prvním zápisem Ekvitermy)."""
        data = await self._store.async_load()
        if not data or not data.get("held"):
            return
        self._held = True
        self._orig_cap = data.get("orig")
        # zabrat 40008 hned – jinak by Ekviterma po obnově strategie stihla zapsat svou
        # žádanou dřív než první tik Energotermy a rozjela kompresor (b49)
        self.coordinator.e_owns = True
        self.coordinator.e_target = None
        if data.get("pauza"):
            self._paused = True
            uplynulo = max(0.0, time.time() - float(data.get("pauza_od") or time.time()))
            self._pause_since = time.monotonic() - uplynulo
            # náš kámen Netopit – jinak by ho kontrola „cizí kámen“ vzala za uživatelův
            if self.seq is not None and self.seq.last_kind is None:
                self.seq.last_origin = "e"
                self.seq.last_kind = "stop"
            if data.get("utlum"):
                self.coordinator.set_utlum(PZ_TARGET)

    async def _save(self) -> None:
        pauza = self._held and self._paused
        await self._store.async_save({
            "held": self._held,
            "orig": self._orig_cap,
            "pauza": pauza,
            "pauza_od": (time.time() - (time.monotonic() - self._pause_since)) if pauza else None,
            "utlum": pauza and self.coordinator.utlum_pz is not None,
        })

    def set_strop(self, value: float) -> None:
        """number.mar_energo_strop – projeví se nejpozději dalším krokem stropu."""
        self.strop = max(0.0, float(value))
        self._last_step = 0.0

    def stary_strop(self) -> float | None:
        """Přechod z ≤ b48: strop = slider uložený při převzetí (jen když Energoterma drží)."""
        return self._orig_cap if self._held and self._orig_cap else None

    def _nase_pauza(self) -> bool:
        """Poslední kámen byl náš Netopit (origin "e") – pauza patří Energotermě."""
        return (self.seq is not None and self.seq.last_origin == "e"
                and self.seq.last_kind == "stop")

    async def async_start(self) -> None:
        self._unsubs.append(async_track_time_interval(
            self.hass, self._on_time, timedelta(seconds=E_TIK_S)))
        self._unsubs.append(async_track_state_change_event(
            self.hass, [ACOND_COMP_BIT, ACOND_BIT_TUV, ACOND_BIT_DEFROST, ACOND_INDOOR],
            self._on_event))
        await self._tick()

    def shutdown(self) -> None:
        for u in self._unsubs:
            u()
        self._unsubs.clear()

    async def async_release(self, zaloha: str | None = None) -> None:
        """Odchod (nebo záloha): vrať slider, uvolni 40008 ekvitermě.
        Uprostřed vlastní pauzy ji ukonči – TČ nesmí zůstat v útlumu bez pána (b49)."""
        nase = self._held and self._paused and self._nase_pauza()
        self.coordinator.e_owns = False
        self.coordinator.e_target = None
        self._paused = False
        self._zespodu = False
        self._chybi_od = None
        self._lakani_od = None
        self.chce = None
        self._cizi_t = None
        self._tuv_v_pauze = False
        if self._held:
            self._held = False
            # během TUV drží tuv_strop slider na maximu -> originál mu předej, vrátí ho po TUV
            predano = (self._tuv_nebo_odmraz() and self.tuv_strop is not None
                       and await self.tuv_strop.async_predej(self._orig_cap))
            if not predano:
                await slider.async_vrat(self.hass, ACOND_CAPACITY, self._orig_cap, "Energoterma",
                                        nula_max=True)
            self._orig_cap = None
            await self._save()
        if nase:
            await self._predej_pauzu()
        await self.coordinator.async_request_refresh()
        if zaloha:
            self.stav, self.duvod = STAV_ZALOHA, zaloha
        else:
            self.stav = STAV_VYP if not self.enabled else STAV_JINA
            self.duvod = None
        self._notify()

    async def _predej_pauzu(self) -> None:
        """Odchod uprostřed naší pauzy: zruš útlum / probuď TČ a předej Ekvitermě.
        Běží-li ještě kámen (Netopit těsně před odchodem), počkej na jeho konec."""
        if self.seq is not None and self.seq.busy:
            self.hass.async_create_task(self._predej_po_kameni())
            return
        await self._predej_ted()

    async def _predej_po_kameni(self) -> None:
        for _ in range(E_KAMEN_CEKEJ_S):
            if not self.seq.busy:
                break
            await asyncio.sleep(1)
        if self._held:
            return                               # mezitím zase převzala – pauzu řeší sama
        await self._predej_ted()

    async def _predej_ted(self) -> None:
        c = self.coordinator
        if self.seq is not None:
            self.seq.last_origin = None          # pauza už není naše
        if c.utlum_pz is not None:
            c.set_utlum(None)                    # Ekviterma (coordinator) teď zapíše svou žádanou
            _LOGGER.info("Energoterma: odchod uprostřed pauzy – útlum zrušen, topí Ekviterma")
            if c.strategy == STRATEGY_BEZ_MAR or not c.write_enabled:
                # nikdo jiný nezapisuje -> v TČ by zůstalo 20 °C; jednou ekvitermní žádaná
                cil = getattr(getattr(c, "data", None), "return_final", None)
                if cil is not None and c.is_standard():
                    try:
                        await self._set(ACOND_TARGET, round(float(cil), 1))
                    except Exception as err:  # noqa: BLE001 – odchod nesmí spadnout
                        _LOGGER.warning("Energoterma: zápis žádané po pauze selhal: %s", err)
            await c.async_request_refresh()
            return
        # pauza VYP / Léto (TČ vypnuté nebo v létě) -> Topit; pod Bez MaR kámen nic nedělá
        rezim = getattr(self.seq, "offmode", None)
        if (c.strategy != STRATEGY_BEZ_MAR and c.is_standard() and self.seq is not None
                and (rezim != OFFMODE_PZ or self._off(ACOND_HP_ON) or self._on(ACOND_SUMMER))):
            if self.seq.busy:
                _LOGGER.warning("Energoterma: odchod z pauzy, ale běží jiný kámen – Topit nepouštím")
                return
            self.seq.fire_start(origin=None)
            _LOGGER.info("Energoterma: odchod uprostřed pauzy – Topit, dál Ekviterma")

    # ------------------------------------------------------------------ #
    @callback
    def _on_time(self, _now) -> None:  # noqa: ANN001
        self.hass.async_create_task(self._tick())

    @callback
    def _on_event(self, _event) -> None:  # noqa: ANN001
        self.hass.async_create_task(self._tick())

    def _drzi(self) -> bool:
        return (self.enabled and self.coordinator.strategy == STRATEGY_EKVITERM
                and self.coordinator.is_standard())

    async def _tick(self) -> None:
        if self._busy:
            return
        self._busy = True
        try:
            await self._krok()
        finally:
            self._busy = False
            self._notify()

    async def _krok(self) -> None:  # noqa: C901
        c = self.coordinator
        if not self._drzi():
            if self._held or c.e_owns:
                await self.async_release()
            else:
                self.stav = STAV_VYP if not self.enabled else STAV_JINA
            return
        if getattr(c, "topeni_owns", False):
            c.e_owns = False
            self.stav = STAV_FVE
            return

        b = self.bilance
        room = self._num(ACOND_INDOOR)
        ret = self._num(ACOND_RETURN_ACT)
        lo, hi = self._rozsah()
        chybi = []
        if room is None:
            chybi.append("chybí teplota místnosti")
        if ret is None or lo is None or hi is None:
            chybi.append("chybí data Aconda")
        if b.tz is None or b.energie is None:
            chybi.append("TZ zatím neznámá" if b.ua is None else "bilance bez dat")
        if chybi:
            if self._held or c.e_owns:
                ted = time.monotonic()
                if self._chybi_od is None:
                    self._chybi_od = ted
                if ted - self._chybi_od < E_VYPADEK_S:
                    # krátký výpadek (Modbus, restart Aconda): drž, nic nepiš, počkej (b49)
                    self.stav = STAV_CEKA
                    self.duvod = ", ".join(chybi) + " – čekám na data"
                    return
                await self.async_release(zaloha=", ".join(chybi))
            else:
                self.stav, self.duvod = STAV_ZALOHA, ", ".join(chybi)
            return
        self._chybi_od = None

        tuv = self._on(ACOND_BIT_TUV)
        odm = self._on(ACOND_BIT_DEFROST)
        # strop výkonu = number.mar_energo_strop (b49), nikdy pod minimem rozsahu
        self.strop_pod_minimem = 0 < self.strop < lo
        if self.strop > 0:
            hi = min(hi, max(lo, self.strop))
        if not self._held:
            if tuv or odm:
                # převzetí až po TUV/odmrazu – slider teď může být uvolněný na maximum
                self.stav, self.duvod = STAV_TUV, "převezme po TUV"
                return
            ulozeny = self.tuv_strop.ulozeny if self.tuv_strop is not None else None
            self._orig_cap = ulozeny if ulozeny is not None else self._num(ACOND_CAPACITY)
            self._held = True
            self._paused = False
            await self._save()
            akt = self._num(ACOND_RPM) if self.run.kompresor_bezi is True else None
            await self._set_cap(min(hi, max(lo, akt)) if akt is not None else lo)
            self._last_step = time.monotonic()
        c.e_owns = True
        # slider uživatele (_orig_cap) se jen vrací při odchodu; strop je number.mar_energo_strop

        now = time.monotonic()
        e = b.energie
        self.chce = chce_vykon(b.tz, e)

        # --- náš Netopit platí, ale pauzu jsme ztratili (převzetí po výpadku/restartu) -> vezmi
        #     si ji zpět; jinak by útlum visel a Energoterma „čekala“ navždy (16. 12.) ---
        if (not self._paused and self._nase_pauza() and not self.seq.busy
                and (c.utlum_pz is not None or self._off(ACOND_HP_ON) or self._on(ACOND_SUMMER))):
            self._paused = True
            if self._pause_since <= 0:
                self._pause_since = now
            self._zespodu = False
            await self._set_cap(lo)
            await self._save()
            _LOGGER.info("Energoterma: převzata vlastní pauza (Netopit z dřívějška)")

        # --- pauzu přebil cizí kámen? ---
        if self._paused and self.seq.last_origin != "e":
            if tuv or (self.seq.last_kind == "start" and not self._tuv_v_pauze):
                # cizí START (nebo rovnou TUV): možná probuzení na TUV – chvíli počkej
                if self._cizi_t is None:
                    self._cizi_t = now
                if tuv:
                    self._tuv_v_pauze = True
                elif now - self._cizi_t > E_CIZI_TUV_OKNO_S:
                    self._paused = False             # START bez TUV – uživatel/program, pauza není naše
                    self._cizi_t = None
            elif not self._tuv_v_pauze:
                self._paused = False                 # cizí Netopit – pauza patří jemu
                self._cizi_t = None

        # --- TUV a odmraz: nic nepiš, pauza i bilance běží dál (15. 12.) ---
        if tuv or odm:
            self._was_running = True                 # TUV/odmraz není nový start
            self._frozen = True
            self._frozen_tuv = self._frozen_tuv or tuv
            self.stav = STAV_TUV
            self.duvod = "pauza trvá" if self._paused else None
            self._vykon.clear()
            return
        if self._frozen:
            self._frozen = False
            # bilance tiká à 30 s – její „dodáno“ může ještě nést zápornou hodnotu
            # odmrazu; ta by strop vyhnala skoro na max (12. 12.)
            self._klid_do = now + 60
            if self._frozen_tuv:
                self._tuv_konec = now
                self._last_step = 0.0                # po TUV hned krok stropu podle dluhu
            self._frozen_tuv = False
            self._navnada = None

        # --- konec TUV, které přerušilo naši pauzu: jen start, nebo obnovit pauzu (Pavle 14. 12.) ---
        if self._tuv_v_pauze:
            if self.seq.busy or c.suspend_write:
                self.stav, self.duvod = STAV_PAUZA, "po TUV, čeká na kámen"
                return
            self._tuv_v_pauze = False
            self._cizi_t = None
            if (c.write_enabled and e <= b.start
                    and now - self._pause_since >= E_MIN_PAUZA_S):
                await self._set_cap(lo)
                self._paused = False
                self._last_step = now
                self.seq.fire_start(origin="e")
                self.stav, self.duvod = STAV_START, "po TUV"
                await self._save()
                return
            # pauza znovu naše; začátek pauzy původní (TUV ho nenuluje)
            self._paused = True
            self.seq.fire_stop(origin="e")
            self.stav, self.duvod = STAV_PAUZA, "po TUV obnovena"
            await self._save()
            return

        # --- vlastní pauza (kámen Netopit podle Režimu vypínání) ---
        if self._paused:
            self.duvod = None
            if (not c.suspend_write and c.write_enabled and e <= b.start
                    and now - self._pause_since >= E_MIN_PAUZA_S):
                await self._set_cap(lo)
                self._paused = False
                self._last_step = now
                self.seq.fire_start(origin="e")
                self.stav = STAV_START
                await self._save()
                return
            self.stav = STAV_PAUZA
            if self._cizi_t is not None:
                self.duvod = "cizí kámen, čeká na TUV"
            return

        # mlčí, drží půjčku
        if (not c.write_enabled or c.suspend_write or c.utlum_pz is not None
                or self._on(ACOND_SUMMER) or self._off(ACOND_HP_ON)):
            self.stav = STAV_CEKA
            self.duvod = ("zápis vypnutý" if not c.write_enabled
                          else "běží kámen" if c.suspend_write
                          else "útlum (Netopit)" if c.utlum_pz is not None
                          else "léto" if self._on(ACOND_SUMMER)
                          else "TČ vypnuté")
            return

        bezi = self.run.kompresor_bezi is True
        po_tuv = now - self._tuv_konec < R_PO_TUV_OKNO_S
        if bezi and not self._was_running:
            self._run_since = now
        self._was_running = bezi

        # --- energie nad stop -> pauza ---
        if e >= b.stop:
            if bezi and now - self._run_since >= E_MIN_BEH_S and not self.seq.busy:
                self._vykon.clear()
                self._was_running = False
                self._paused = True
                self._pause_since = now
                self.stav = STAV_PAUZA
                self.duvod = None
                await self._set_cap(lo)
                self._zespodu = False
                self.seq.fire_stop(origin="e")
                await self._save()
                return
            if not bezi and not po_tuv:
                # stojí (Acond sám, cizí kámen) a energie je navrchu: nelákej start
                self.stav = STAV_CEKA
                self.duvod = "energie nad stopem"
                return

        # --- kompresor stojí: start, když dům dluží ---
        if not bezi:
            self._vykon.clear()
            self._zespodu = False
            self.stav = STAV_START
            if po_tuv:
                self._lakani_od = None
                self.duvod = "po TUV, čeká na Acond"
            elif e > b.start:
                self._lakani_od = None
                self.stav = STAV_CEKA
                self.duvod = "energie v pásmu, stojí"
                return
            else:
                self.duvod = None
                await self._set_cap(lo)
                # pojistka proti díře: dům dluží, návnada visí a TČ pořád stojí -> Topit (b49)
                if self._lakani_od is None:
                    self._lakani_od = now
                elif (now - self._lakani_od >= E_LAKANI_S
                      and now - self._lakani_kamen >= E_LAKANI_OPAKUJ_S
                      and not self.seq.busy and not c.suspend_write):
                    self._lakani_kamen = now
                    self._lakani_od = now
                    self.seq.fire_start(origin="e")
                    self.duvod = "TČ nenaskočilo na návnadu – Topit"
                    _LOGGER.warning("Energoterma: dům dluží a TČ 30 min nenaskočilo – kámen Topit")
                    await self._save()
                    return
            await self._write_target(self._clamp(ret + BOOST))
            return
        self._lakani_od = None

        # --- 3 min po TUV: žádaná na strop zpátečky (zbytek z bojleru proteče) ---
        if now - self._tuv_konec < R_PO_TUV_DRZ_S:
            self.stav = STAV_BEH
            self.duvod = "po TUV"
            await self._write_target(self._clamp(c.strop_zp))
            return

        # --- běh: strop podle chtěného výkonu ---
        self.stav = STAV_BEH
        self.duvod = None
        if (b.dodano is not None and b.dodano >= 0 and b.odmraz_kw is None
                and now >= self._klid_do and not self._on(ACOND_BIT_DEFROST)):
            self._vykon.append((now, b.dodano))
        self._vykon = [v for v in self._vykon if now - v[0] <= E_PERIODA_S]
        tvrda = ret >= c.strop_zp - 1
        cap = self._num(ACOND_CAPACITY)
        if cap is not None and now - self._last_step >= E_PERIODA_S:
            self._last_step = now
            if cap > hi + 1:
                await self._set_cap(hi)          # strop snížen (number.mar_energo_strop)
                cap = hi
            if tvrda:
                self.duvod = "strop zpátečky"
                await self._set_cap(max(lo, cap - (hi - lo) * 0.1))
            elif self._vykon:
                p_akt = sum(v for _t, v in self._vykon) / len(self._vykon)
                krok = self._attr(ACOND_CAPACITY, "step") or 1.0
                na_minimu = cap <= lo + krok / 2
                # návnada zespodu: strop už nejde níž a dům pořád chce méně (Pavle 16. 12.)
                if na_minimu and self.chce < p_akt - E_CAP_PRAH_KW:
                    if not self._zespodu:
                        _LOGGER.debug("Energoterma: na minimu, chce %.2f < %.2f kW – návnada zespodu",
                                      self.chce, p_akt)
                    self._zespodu = True
                elif self._zespodu and self.chce > p_akt + E_CAP_PRAH_KW:
                    self._zespodu = False
                # malý rozdíl nech být – jinak strop kmitá ~230× denně (12. 12.)
                if abs(self.chce - p_akt) > E_CAP_PRAH_KW:
                    novy = cap + E_CAP_ZISK * (self.chce - p_akt) / E_KW_NA_JEDNOTKU
                    await self._set_cap(min(hi, max(lo, novy)))
            self._navnada = None
        if self._zespodu:
            # jako strategie Minimum: 40008 kousek POD skutečnou zpátečkou, přepis jen
            # mimo pásmo ⟨−1,7 ; −0,7⟩ a nejdřív po 15 s -> TČ se stáhne na své minimum
            self.duvod = self.duvod or "na minimu"
            rozdil = (self.zadana - ret) if self.zadana is not None else None
            if ((rozdil is None or abs(rozdil - MIN_TARGET_DIFF) > MIN_BAND)
                    and now - self._zespodu_zapis >= MIN_WRITE_BRAKE_S):
                self._zespodu_zapis = now
                await self._write_target(self._clamp(ret + MIN_TARGET_DIFF))
            return
        if self._navnada is None:
            self._navnada = round(ret + E_NAVNADA, 1)
        await self._write_target(self._clamp(self._navnada))

    # ------------------------------------------------------------------ #
    def _rozsah(self) -> tuple[float | None, float | None]:
        return self._attr(ACOND_CAPACITY, "min"), self._attr(ACOND_CAPACITY, "max")

    def _clamp(self, v: float) -> float:
        lo = self._attr(ACOND_TARGET, "min")
        hi = self._attr(ACOND_TARGET, "max")
        v = min(v, self.coordinator.strop_zp)
        if hi is not None:
            v = min(v, hi)
        if lo is not None:
            v = max(v, lo)
        return round(v, 1)

    async def _set_cap(self, value: float) -> None:
        if self._tuv_nebo_odmraz():
            return            # během TUV/odmrazu slider patří tuv_strop / Acondu (15. 12.)
        step = self._attr(ACOND_CAPACITY, "step") or 1.0
        v = round(round(value / step) * step, 1)
        cur = self._num(ACOND_CAPACITY)
        if cur is not None and abs(cur - v) < step / 2:
            return
        await self._set(ACOND_CAPACITY, v)

    async def _write_target(self, value: float) -> None:
        self.zadana = value
        self.coordinator.e_target = value
        readback = self._num(ACOND_RETURN_READBACK)
        if readback is not None and round(readback, 1) == round(value, 1):
            return
        if self.coordinator.suspend_write:
            return
        await self._set(ACOND_TARGET, value)

    async def _set(self, entity_id: str, value: float) -> None:
        await self.hass.services.async_call(
            "number", "set_value", {"entity_id": entity_id, "value": value}, blocking=True)

    def _notify(self) -> None:
        async_dispatcher_send(self.hass, signal_e_updated(self.entry.entry_id))

    def _tuv_nebo_odmraz(self) -> bool:
        return self._on(ACOND_BIT_TUV) or self._on(ACOND_BIT_DEFROST)

    def _off(self, entity_id: str) -> bool:
        st = self.hass.states.get(entity_id)
        return st is not None and st.state == "off"

    def _on(self, entity_id: str) -> bool:
        st = self.hass.states.get(entity_id)
        return st is not None and st.state == "on"

    def _num(self, entity_id: str) -> float | None:
        st = self.hass.states.get(entity_id)
        if st is None or st.state in _UNKNOWN:
            return None
        try:
            return float(st.state)
        except (ValueError, TypeError):
            return None

    def _attr(self, entity_id: str, attr: str) -> float | None:
        st = self.hass.states.get(entity_id)
        if st is None:
            return None
        try:
            return float(st.attributes.get(attr))
        except (ValueError, TypeError):
            return None
