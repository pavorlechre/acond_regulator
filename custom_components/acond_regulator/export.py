"""Export dat po minutách do CSV (okno Statistika).

Na stisk tlačítka vezme z historie HA (recorder) hlavní veličiny čerpadla, MaR
a R-Ekvitermy za zvolenou délku, převzorkuje je po minutách (poslední známá
hodnota) a uloží jako CSV do `config/www/mar_export/`. Odkaz `/local/…` se ukáže
v okně Statistika – tester soubor stáhne v telefonu a pošle dál.

CSV je pro český Excel: oddělovač středník, desetinná čárka. Jméno souboru nese
náhodný kousek, protože `/local/` je v HA přístupné bez přihlášení.

Selhání (recorder, disk) NENÍ chyba integrace – jen se zapíše do stavu exportu.
"""

from __future__ import annotations

import datetime as dt
import logging
import os
import secrets

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.util import dt as dt_util

from .const import (
    ACOND_BIT_DEFROST,
    ACOND_BIT_TUV,
    ACOND_CAPACITY,
    ACOND_COMP_BIT,
    ACOND_HP_ON,
    ACOND_INDOOR,
    ACOND_OUTLET,
    ACOND_OUTDOOR,
    ACOND_POWER,
    ACOND_PUMP_BIT,
    ACOND_RETURN_ACT,
    ACOND_RETURN_READBACK,
    ACOND_ROOM_SET,
    ACOND_RPM,
    ACOND_TEPELNY_VYKON,
    DOMAIN,
    EXPORT_DELKA_DEFAULT,
    EXPORT_DELKY,
    EXPORT_KEEP,
    EXPORT_SUBDIR,
    FVE_MIRROR_PV_KEY,
    POZADOVANA_MISTNOST_KEY,
    R_SWITCH_KEY,
    E_SWITCH_KEY,
    E_ENERGIE_KEY,
    E_TZ_KEY,
    E_DODANO_KEY,
    signal_export_updated,
)

_LOGGER = logging.getLogger(__name__)

ACOND_SEK_CERPADLO = "binary_sensor.acond_30007_tc_status_bit_4"   # čerpadlo okruh 1 (sekundár)
ACOND_PORUCHA = "binary_sensor.acond_30007_tc_status_bit_2"        # Porucha TČ
ACOND_BIVALENCE = "binary_sensor.acond_30007_tc_status_bit_9"      # Bivalence (běží)
ACOND_CHYBA = "sensor.acond_30021_err_number"                      # popis chyby TČ
ACOND_CHYBA_DRIVER = "sensor.acond_30023_err_number_driver"        # popis chyby driveru


# (sloupec, zdroj, převod) – zdroj = entity_id nebo ("mar", doména, klíč[, atribut])
_SLOUPCE = [
    ("venku", ACOND_OUTDOOR, "num"),
    ("mistnost", ACOND_INDOOR, "num"),
    ("cil_mistnosti", ("mar", "number", POZADOVANA_MISTNOST_KEY), "num"),
    ("cil_mistnosti_registr", ACOND_ROOM_SET, "num"),
    ("zpatecka", ACOND_RETURN_ACT, "num"),
    ("zadana_zpatecka", ACOND_RETURN_READBACK, "num"),
    ("zpatecka_z_ekvitermy", ("mar", "sensor", "vypoctena_zpatecka"), "num"),
    ("topna_voda", ACOND_OUTLET, "num"),
    ("otacky", ACOND_RPM, "num"),
    ("strop_40014", ACOND_CAPACITY, "num"),
    ("prikon_W", ACOND_POWER, "num"),
    ("vykon_W", ACOND_TEPELNY_VYKON, "num"),
    ("kompresor", ACOND_COMP_BIT, "bit"),
    ("tc_zapnuto", ACOND_HP_ON, "bit"),
    ("sek_cerpadlo", ACOND_SEK_CERPADLO, "bit"),
    ("prim_cerpadlo", ACOND_PUMP_BIT, "bit"),
    ("tuv", ACOND_BIT_TUV, "bit"),
    ("odmraz", ACOND_BIT_DEFROST, "bit"),
    ("strategie", ("mar", "select", "strategie"), "text"),
    ("r_zapnuto", ("mar", "switch", R_SWITCH_KEY), "bit"),
    ("r_stav", ("mar", "switch", R_SWITCH_KEY, "stav"), "text"),
    ("r_brzda", ("mar", "switch", R_SWITCH_KEY, "brzda"), "text"),
    ("r_posun", ("mar", "switch", R_SWITCH_KEY, "posun"), "num"),
    # 0.18.0b29 – na konec, ať nerozbijí čtení podle pořadí sloupců
    ("t_ekv", ("mar", "sensor", "ekvitermni_teplota"), "num"),   # ekvitermní (modelová) teplota
    ("fve_W", ("mar", "sensor", FVE_MIRROR_PV_KEY), "num"),      # výroba FVE (prázdné bez FVE)
    ("r_pridavek", ("mar", "switch", R_SWITCH_KEY, "pridavek"), "num"),  # 0.18.0b44 dočasný přídavek k posunu
    # 0.18.0b46 – Energoterma (bilance domu běží pod všemi strategiemi)
    ("energoterma", ("mar", "switch", E_SWITCH_KEY), "bit"),
    ("e_stav", ("mar", "switch", E_SWITCH_KEY, "stav"), "text"),
    ("e_chce_kW", ("mar", "switch", E_SWITCH_KEY, "chce"), "num"),
    ("e_energie_kWh", ("mar", "sensor", E_ENERGIE_KEY), "num"),
    ("e_dluh_kWh", ("mar", "sensor", E_ENERGIE_KEY, "dluh"), "num"),
    ("e_tz_kW", ("mar", "sensor", E_TZ_KEY), "num"),
    ("e_dodano_kW", ("mar", "sensor", E_DODANO_KEY), "num"),   # do domu, v odmrazu kalorimetricky
    # 0.18.0b46 – poruchy a bivalence (Topí AI nesmí být slepá – porucha 7. 12. u testera)
    ("porucha", ACOND_PORUCHA, "bit"),
    ("chyba", ACOND_CHYBA, "text"),
    ("chyba_driver", ACOND_CHYBA_DRIVER, "text"),
    ("bivalence", ACOND_BIVALENCE, "bit"),
]


class ExportManager:
    """Drží zvolenou délku a výsledek posledního exportu."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self.delka = EXPORT_DELKA_DEFAULT
        self.bezi = False
        self.vysledek: dict = {}

    def set_delka(self, value: str) -> None:
        if value in EXPORT_DELKY:
            self.delka = value
            self._notify()

    def _notify(self) -> None:
        async_dispatcher_send(self.hass, signal_export_updated(self.entry.entry_id))

    def _eid(self, zdroj) -> tuple[str | None, str | None]:
        if isinstance(zdroj, str):
            return zdroj, None
        _m, domena, klic, *attr = zdroj
        eid = er.async_get(self.hass).async_get_entity_id(
            domena, DOMAIN, f"{self.entry.entry_id}_{klic}")
        return eid, (attr[0] if attr else None)

    async def async_export(self) -> None:
        if self.bezi:
            return
        self.bezi = True
        self._notify()
        try:
            await self._export()
        except Exception as err:  # noqa: BLE001 — export je nadstavba
            _LOGGER.warning("Export dat selhal", exc_info=True)
            self.vysledek = {"chyba": str(err), "cas": dt_util.now().isoformat()}
        finally:
            self.bezi = False
            self._notify()

    async def _nacti_historii(self, start, konec):
        """(zdroje, hist, hist_a) z recorderu pro okno start–konec (UTC)."""
        zdroje = [(nazev, *self._eid(z), prevod) for nazev, z, prevod in _SLOUPCE]
        ids_bez = sorted({e for _n, e, a, _p in zdroje if e and a is None})
        ids_s = sorted({e for _n, e, a, _p in zdroje if e and a is not None})

        from homeassistant.components.recorder import get_instance, history

        def nacti(ids, attrs):
            if not ids:
                return {}
            return history.get_significant_states(
                self.hass, start - dt.timedelta(hours=1), konec, ids,
                include_start_time_state=True,
                significant_changes_only=False,
                minimal_response=False,
                no_attributes=not attrs,
            )

        rec = get_instance(self.hass)
        hist = await rec.async_add_executor_job(nacti, ids_bez, False)
        hist_a = await rec.async_add_executor_job(nacti, ids_s, True)
        return zdroje, hist, hist_a

    async def async_csv_text(self, start, konec) -> tuple[str, int]:
        """CSV (stejné sloupce jako Export) jako text – pro Topí AI. (text, řádků)"""
        zdroje, hist, hist_a = await self._nacti_historii(start, konec)
        from homeassistant.components.recorder import get_instance

        return await get_instance(self.hass).async_add_executor_job(
            _csv_text, start, konec, zdroje, hist, hist_a)

    async def async_ulozit(self, text: str, radku: int, start, konec, popis: str) -> None:
        """Topí AI: hotové CSV (denní balík) uložit jako běžný export → poslední export
        ve Statistice a v prohlížeči dat. Stejný úklid (posledních EXPORT_KEEP)."""
        directory = self.hass.config.path("www", EXPORT_SUBDIR)
        stamp = dt_util.now().strftime("%Y%m%d-%H%M")
        name = f"mar_{stamp}_1d_ai_{secrets.token_hex(3)}.csv"
        await self.hass.async_add_executor_job(_zapis_text, directory, name, text)
        self.vysledek = {
            "url": f"/local/{EXPORT_SUBDIR}/{name}",
            "soubor": name,
            "radku": radku,
            "od": dt_util.as_local(start).isoformat(timespec="minutes"),
            "do": dt_util.as_local(konec).isoformat(timespec="minutes"),
            "delka": popis,
            "cas": dt_util.now().isoformat(timespec="seconds"),
        }
        self._notify()

    def aktualni_radek(self) -> dict:
        """Současné hodnoty sloupců exportu (živé sledování Topí AI)."""
        out = {}
        for nazev, z, prevod in _SLOUPCE:
            eid, attr = self._eid(z)
            st = self.hass.states.get(eid) if eid else None
            out[nazev] = _hodnota(st, attr, prevod)
        return out

    async def _export(self) -> None:
        dni = EXPORT_DELKY.get(self.delka, 1)
        konec = dt_util.utcnow().replace(second=0, microsecond=0)
        start = konec - dt.timedelta(days=dni)
        zdroje, hist, hist_a = await self._nacti_historii(start, konec)

        directory = self.hass.config.path("www", EXPORT_SUBDIR)
        stamp = dt_util.now().strftime("%Y%m%d-%H%M")
        name = f"mar_{stamp}_{dni}d_{secrets.token_hex(3)}.csv"
        radku = await self.hass.async_add_executor_job(
            _zapis_csv, directory, name, start, konec, zdroje, hist, hist_a)
        self.vysledek = {
            "url": f"/local/{EXPORT_SUBDIR}/{name}",
            "soubor": name,
            "radku": radku,
            "od": dt_util.as_local(start).isoformat(timespec="minutes"),
            "do": dt_util.as_local(konec).isoformat(timespec="minutes"),
            "delka": self.delka,
            "cas": dt_util.now().isoformat(timespec="seconds"),
        }
        _LOGGER.debug("Export dat: %s (%s řádků)", name, radku)


# ---------------------------------------------------------------------- #
# Čisté funkce (executor) – bez HA, testovatelné
# ---------------------------------------------------------------------- #
def _hodnota(stav, attr, prevod):
    if stav is None:
        return None
    if attr is not None:
        v = (stav.attributes or {}).get(attr)
    else:
        v = stav.state
    if v in (None, "unknown", "unavailable", ""):
        return None
    if prevod == "bit":
        return 1 if v == "on" else 0 if v == "off" else None
    if prevod == "num":
        try:
            return float(v)
        except (TypeError, ValueError):
            return None
    return str(v)


def _rada(stavy: list, casy: list, attr, prevod) -> list:
    """Hodnota platná v každé minutě (poslední známý stav ≤ čas)."""
    stavy = sorted(stavy, key=lambda s: s.last_updated)
    out, j, posledni = [], 0, None
    for t in casy:
        while j < len(stavy) and stavy[j].last_updated <= t:
            posledni = _hodnota(stavy[j], attr, prevod)
            j += 1
        out.append(posledni)
    return out


def _bunka(v) -> str:
    if v is None:
        return ""
    if isinstance(v, float):
        return f"{v:.2f}".rstrip("0").rstrip(".").replace(".", ",")
    return str(v).replace(";", ",")


def _csv_text(start, konec, zdroje, hist, hist_a) -> tuple[str, int]:
    kroku = int((konec - start).total_seconds() // 60)
    casy = [start + dt.timedelta(minutes=i) for i in range(kroku + 1)]
    sloupce = []
    for nazev, eid, attr, prevod in zdroje:
        zdroj = hist_a if attr is not None else hist
        sloupce.append(_rada(zdroj.get(eid, []) if eid else [], casy, attr, prevod))
    radky = [";".join(["cas"] + [z[0] for z in zdroje])]
    for i, t in enumerate(casy):
        radek = [dt_util.as_local(t).strftime("%Y-%m-%d %H:%M")]
        radek += [_bunka(s[i]) for s in sloupce]
        radky.append(";".join(radek))
    return "\r\n".join(radky) + "\r\n", len(casy)


def _zapis_csv(directory, name, start, konec, zdroje, hist, hist_a) -> int:
    text, radku = _csv_text(start, konec, zdroje, hist, hist_a)
    _zapis_text(directory, name, text)
    return radku


def _zapis_text(directory, name, text) -> None:
    os.makedirs(directory, exist_ok=True)
    cesta = os.path.join(directory, name)
    with open(cesta, "w", encoding="utf-8-sig", newline="") as f:
        f.write(text)
    # úklid: nech posledních EXPORT_KEEP souborů
    stare = sorted(
        (n for n in os.listdir(directory) if n.startswith("mar_") and n.endswith(".csv")),
        key=lambda n: os.path.getmtime(os.path.join(directory, n)),
    )
    for n in stare[:-EXPORT_KEEP]:
        try:
            os.remove(os.path.join(directory, n))
        except OSError:
            pass
    return None
