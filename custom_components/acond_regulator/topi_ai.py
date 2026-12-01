"""Topí AI – etapa 1: denní balík dat do soukromého úložiště (GitHub repo).

Návrh: projekt „Regulace“, `claude/TOPI_AI_NAVRH.md` + `TOPI_AI_ETAPA1.md` (Pavle 1. 12. 2026).

- Deklarace: odesílá se JEN MaR – data topení, nastavení MaR/Aconda, AI kontext
  „jen acond“ a varování/chyby MaR a Aconda. Nic jiného z HA.
- MaR je vždy aktivní strana (jen odchozí spojení na api.github.com).
- Každý den v 18:00 (okno 24 h: včera 18:00 → dnes 18:00) JEDEN commit do složky
  `denni/RRRR-MM-DD/`: data.csv, nastaveni.csv, ai_kontext.md, log.txt, stav.json.
- Tlačítko `button.mar_ai_odeslat` pošle totéž hned (posledních 24 h).
- Selhání (síť, GitHub, token) NIKDY neovlivní regulaci: jen stav v `sensor.mar_ai_stav`
  a nový pokus za 15 min (z plánu nejpozději do půlnoci).

Nastavení (repo, token, vypínač) je v MaR › Konfigurovat → Topí AI (entry.data).
Bez nových knihoven: aiohttp session z HA.
"""
from __future__ import annotations

import base64
import datetime as dt
import importlib
import json
import logging
from collections import deque

import aiohttp

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import async_call_later, async_track_time_change
from homeassistant.util import dt as dt_util

from . import nacteni
from .const import (
    CONF_AI_ODESILAT,
    CONF_AI_REPO,
    CONF_AI_TOKEN,
    TOPI_AI_HODINA,
    TOPI_AI_LOG_MAX,
    TOPI_AI_OPAKOVANI_S,
    signal_topi_ai_updated,
)

_LOGGER = logging.getLogger(__name__)

API = "https://api.github.com"
_LOGGERY = ("custom_components.acond_regulator", "custom_components.acond")
_AI_KONTEXT_MODUL = "custom_components.acond.ai_context"


class ChybaGitHub(Exception):
    """Srozumitelná chyba pro uživatele (text jde rovnou do stavu)."""


# --------------------------------------------------------------------------- #
# Sběrač varování a chyb MaR + Acond (kruhový, jen naše loggery)
# --------------------------------------------------------------------------- #
class LogSbirac(logging.Handler):
    def __init__(self, kapacita: int = TOPI_AI_LOG_MAX) -> None:
        super().__init__(level=logging.WARNING)
        self.radky: deque = deque(maxlen=kapacita)
        self.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))

    def emit(self, record: logging.LogRecord) -> None:
        try:
            self.radky.append((record.created, self.format(record)))
        except Exception:  # noqa: BLE001 – sběr logu nesmí nic shodit
            pass

    def od(self, ts: float) -> list[str]:
        return [r for t, r in list(self.radky) if t >= ts]

    def zapoj(self) -> None:
        for jm in _LOGGERY:
            logging.getLogger(jm).addHandler(self)

    def odpoj(self) -> None:
        for jm in _LOGGERY:
            logging.getLogger(jm).removeHandler(self)


# --------------------------------------------------------------------------- #
# GitHub – jeden commit s více soubory (Git Data API)
# --------------------------------------------------------------------------- #
class GitHub:
    def __init__(self, session, repo: str, token: str) -> None:
        self._s = session
        self.repo = repo.strip().strip("/")
        self._h = {
            "Authorization": f"Bearer {token.strip()}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "acond_regulator-topi-ai",
        }

    async def _api(self, metoda: str, cesta: str, data: dict | None = None) -> dict:
        url = f"{API}/repos/{self.repo}{cesta}"
        try:
            async with self._s.request(metoda, url, headers=self._h, json=data,
                                       timeout=aiohttp.ClientTimeout(total=60)) as r:
                stav = r.status
                try:
                    telo = await r.json(content_type=None)
                except Exception:  # noqa: BLE001
                    telo = {}
        except Exception as err:  # noqa: BLE001 – síť, DNS, timeout
            raise ChybaGitHub(f"GitHub nedostupný ({type(err).__name__})") from err
        if stav in (200, 201):
            return telo or {}
        if stav == 401:
            raise ChybaGitHub("token neplatí (vypršel nebo byl zrušen) – vytvořte nový")
        if stav == 403:
            raise ChybaGitHub("token nemá právo zapisovat (Contents: Read and write)")
        if stav == 404:
            raise ChybaGitHub("úložiště nenalezeno nebo k němu token nemá přístup")
        if stav == 409:
            raise ChybaGitHub("úložiště je prázdné – založte ho s README")
        zprava = (telo or {}).get("message", "") if isinstance(telo, dict) else ""
        raise ChybaGitHub(f"GitHub odpověděl {stav} {zprava}".strip(), stav)

    async def vyzkousej(self) -> None:
        """Repo vidím a smím zapisovat (blob nic nemění na větvi)."""
        await self._api("GET", "")
        await self._api("POST", "/git/blobs", {"content": "MaR – zkouška spojení", "encoding": "utf-8"})

    async def commit(self, soubory: dict[str, bytes], zprava: str) -> str:
        """Jeden commit se všemi soubory na výchozí větev. Vrací sha commitu."""
        info = await self._api("GET", "")
        vetev = info.get("default_branch") or "main"
        for pokus in range(2):
            ref = await self._api("GET", f"/git/ref/heads/{vetev}")
            rodic = ref["object"]["sha"]
            strom_rodice = (await self._api("GET", f"/git/commits/{rodic}"))["tree"]["sha"]
            polozky = []
            for cesta, obsah in soubory.items():
                blob = await self._api("POST", "/git/blobs", {
                    "content": base64.b64encode(obsah).decode(), "encoding": "base64"})
                polozky.append({"path": cesta, "mode": "100644", "type": "blob", "sha": blob["sha"]})
            strom = await self._api("POST", "/git/trees", {"base_tree": strom_rodice, "tree": polozky})
            novy = await self._api("POST", "/git/commits", {
                "message": zprava, "tree": strom["sha"], "parents": [rodic]})
            try:
                await self._api("PATCH", f"/git/refs/heads/{vetev}", {"sha": novy["sha"], "force": False})
                return novy["sha"]
            except ChybaGitHub as err:
                # 422 = mezitím někdo zapsal (např. Claude rozbor) → znovu od nového vrcholu
                if pokus == 0 and err.args[1:] == (422,):
                    continue
                raise
        raise ChybaGitHub("zápis se nepovedl ani napodruhé")


# --------------------------------------------------------------------------- #
# Správce
# --------------------------------------------------------------------------- #
class TopiAiManager:
    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, export) -> None:
        self.hass = hass
        self.entry = entry
        self._export = export
        self.bezi = False
        self.vysledek: dict = {}
        self._log = LogSbirac()
        self._unsubs: list = []
        self._opakovani = None

    # --- nastavení ---------------------------------------------------------
    def _conf(self) -> tuple[str, str, bool]:
        d = self.entry.data
        return (d.get(CONF_AI_REPO) or "", d.get(CONF_AI_TOKEN) or "", bool(d.get(CONF_AI_ODESILAT)))

    @property
    def zapnuto(self) -> bool:
        repo, token, on = self._conf()
        return bool(on and repo and token)

    # --- životní cyklus ------------------------------------------------------
    def start(self) -> None:
        self._log.zapoj()
        self._unsubs.append(async_track_time_change(
            self.hass, self._plan, hour=TOPI_AI_HODINA, minute=0, second=0))

    def shutdown(self) -> None:
        self._log.odpoj()
        for u in self._unsubs:
            u()
        self._unsubs.clear()
        if self._opakovani is not None:
            self._opakovani()
            self._opakovani = None

    def _notify(self) -> None:
        async_dispatcher_send(self.hass, signal_topi_ai_updated(self.entry.entry_id))

    # --- spouštění -----------------------------------------------------------
    @callback
    def _plan(self, _now=None) -> None:
        if self.zapnuto:
            self.hass.async_create_task(self._odeslat(zdroj="plán"))

    async def async_odeslat_ted(self) -> None:
        if not self.zapnuto:
            self.vysledek = {"cas": dt_util.now().isoformat(timespec="seconds"),
                             "chyba": "Topí AI není nastavené (Konfigurovat → Topí AI)"}
            self._notify()
            return
        await self._odeslat(zdroj="ručně")

    def _naplanuj_opakovani(self) -> None:
        if self._opakovani is not None:
            return
        ted = dt_util.now()
        pulnoc = (ted + dt.timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
        if (pulnoc - ted).total_seconds() <= TOPI_AI_OPAKOVANI_S:
            return

        @callback
        def _znovu(_now) -> None:
            self._opakovani = None
            self._plan()

        self._opakovani = async_call_later(self.hass, TOPI_AI_OPAKOVANI_S, _znovu)

    async def _odeslat(self, zdroj: str) -> None:
        if self.bezi:
            return
        self.bezi = True
        self._notify()
        try:
            soubory, slozka, info = await self._balik(zdroj)
            repo, token, _on = self._conf()
            gh = GitHub(async_get_clientsession(self.hass), repo, token)
            sha = await gh.commit(soubory, f"MaR: data {slozka} ({zdroj})")
            self.vysledek = {
                "cas": dt_util.now().isoformat(timespec="seconds"),
                "vysledek": "odesláno" + (f" (bez: {', '.join(info['chybi'])})" if info["chybi"] else ""),
                "slozka": f"denni/{slozka}",
                "radku": info["radku"],
                "commit": f"https://github.com/{gh.repo}/commit/{sha}",
            }
            _LOGGER.info("Topí AI: odesláno denni/%s (%s)", slozka, zdroj)
        except ChybaGitHub as err:
            self.vysledek = {"cas": dt_util.now().isoformat(timespec="seconds"), "chyba": err.args[0]}
            _LOGGER.warning("Topí AI: odeslání se nepovedlo – %s", err.args[0])
            if zdroj == "plán":
                self._naplanuj_opakovani()
        except Exception as err:  # noqa: BLE001 – nadstavba nesmí nic shodit
            self.vysledek = {"cas": dt_util.now().isoformat(timespec="seconds"),
                             "chyba": f"chyba při přípravě dat ({type(err).__name__})"}
            _LOGGER.warning("Topí AI: příprava balíku selhala", exc_info=True)
            if zdroj == "plán":
                self._naplanuj_opakovani()
        finally:
            self.bezi = False
            self._notify()

    # --- balík ---------------------------------------------------------------
    async def _balik(self, zdroj: str) -> tuple[dict[str, bytes], str, dict]:
        konec = dt_util.utcnow().replace(second=0, microsecond=0)
        start = konec - dt.timedelta(days=1)
        slozka = dt_util.as_local(konec).strftime("%Y-%m-%d")
        chybi: list[str] = []
        soubory: dict[str, bytes] = {}

        data, radku = await self._export.async_csv_text(start, konec)
        soubory["data.csv"] = data.encode("utf-8-sig")

        nast, polozek = nacteni.stav_nastaveni_text(self.hass)
        soubory["nastaveni.csv"] = nast.encode("utf-8")

        ai = await self._ai_kontext()
        if ai is None:
            chybi.append("AI kontext")
        else:
            soubory["ai_kontext.md"] = ai.encode("utf-8")

        log = self._log.od(start.timestamp())
        soubory["log.txt"] = ("\n".join(log) + "\n" if log else "(žádná varování ani chyby)\n").encode("utf-8")

        stav = {
            "zdroj": zdroj,
            "vytvoreno": dt_util.now().isoformat(timespec="seconds"),
            "od": dt_util.as_local(start).isoformat(timespec="minutes"),
            "do": dt_util.as_local(konec).isoformat(timespec="minutes"),
            "radku_dat": radku,
            "polozek_nastaveni": polozek,
            "radku_logu": len(log),
            "chybi": chybi,
            "verze": await self._verze(),
        }
        soubory["stav.json"] = json.dumps(stav, ensure_ascii=False, indent=2).encode("utf-8")
        return ({f"denni/{slozka}/{k}": v for k, v in soubory.items()}, slozka,
                {"chybi": chybi, "radku": radku})

    async def _ai_kontext(self) -> str | None:
        """AI kontext „jen acond“ (+ MaR) přímo z integrace Acond – bez oznámení v HA."""
        try:
            imp = getattr(self.hass, "async_add_import_executor_job", None)
            if imp is not None:
                modul = await imp(importlib.import_module, _AI_KONTEXT_MODUL)
            else:
                modul = importlib.import_module(_AI_KONTEXT_MODUL)
            snimek = await modul.build_context(self.hass, "acond")
            return modul.format_as_markdown(snimek)
        except Exception:  # noqa: BLE001 – Acond chybí / starý → balík jde i tak
            _LOGGER.debug("Topí AI: AI kontext nejde vytvořit", exc_info=True)
            return None

    async def _verze(self) -> dict:
        from homeassistant.const import __version__ as ha_verze
        from homeassistant.loader import async_get_integration

        out = {"ha": ha_verze}
        for dom, klic in (("acond_regulator", "mar"), ("acond", "acond")):
            try:
                out[klic] = str((await async_get_integration(self.hass, dom)).version)
            except Exception:  # noqa: BLE001
                out[klic] = None
        return out


async def async_vyzkousej(hass: HomeAssistant, repo: str, token: str) -> str | None:
    """Pro Konfigurovat: None = OK, jinak text chyby."""
    try:
        await GitHub(async_get_clientsession(hass), repo, token).vyzkousej()
        return None
    except ChybaGitHub as err:
        return err.args[0]
