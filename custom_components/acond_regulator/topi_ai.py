"""Topí AI – etapa 1: denní balík dat do soukromého úložiště (GitHub repo).

Návrh: projekt „Regulace“, `claude/TOPI_AI_NAVRH.md` + `TOPI_AI_ETAPA1.md` (Pavle 1. 12. 2026).

- Deklarace: odesílá se JEN MaR – data topení, nastavení MaR/Aconda, AI kontext
  „jen acond“ a varování/chyby MaR a Aconda. Nic jiného z HA.
- MaR je vždy aktivní strana (jen odchozí spojení na api.github.com).
- Každý den v 18:00 (okno 24 h: včera 18:00 → dnes 18:00) JEDEN commit do složky
  `denni/RRRR-MM-DD/`: data.csv, nastaveni.csv, predpoved.csv, ai_kontext.md, log.txt, stav.json.
- Tlačítko `button.mar_ai_odeslat` pošle totéž hned (posledních 24 h).
- Selhání (síť, GitHub, token) NIKDY neovlivní regulaci: jen stav v `sensor.mar_ai_stav`
  a nový pokus za 15 min (z plánu nejpozději do půlnoci).

Nastavení (repo, token, vypínač) je v MaR › Konfigurovat → Topí AI (entry.data).
Bez nových knihoven: aiohttp session z HA.

Etapa 2 (Pavle 1. 12. 2026, `claude/TOPI_AI_ETAPA2.md`):
- Zvonek á 2 min: podmíněný dotaz na vrchol větve (ETag, 304 = nic nového). Změna →
  `pro_mar/zprava.json` (zpráva do okna) + `pro_mar/zmena.csv` (formát Načtení nastavení,
  hlavička `# id:`, `# platnost_do:`, `# zprava:`).
- Změna: přepínač `switch.mar_ai_hned` → hned načíst, jinak Návrh (Použít / Zahodit),
  prošlá platnost → propadl. Výsledek MaR zapíše do `od_mar/potvrzeni.json`.
- Okno Topí AI (`image.mar_topi_ai`, `sensor.mar_ai_zprava`): nahoře nejdůležitější
  (čekající návrh > nejnovější zpráva), dole předchozí, historie.
- Oznámení všem: `oznameni/oznameni.json` ve veřejném repu MaR, á 1 h, bez tokenu.

Etapa 3 (Pavle 1. 12. 2026, `claude/TOPI_AI_ETAPA3.md`):
- Zpráva uživatele (`text.mar_ai_zprava_pro` + `button.mar_ai_poslat`) → Issue `uzivatel`
  se stavem topení a `@pavorlechre`; je-li v okně nezodpovězená otázka AI (≤ 48 h), připojí se
  jako komentář k jejímu Issue. Otázku AI (zprava.json typu `otazka`) MaR založí jako Issue.
- Komentáře správce (bez značky `<!-- mar -->`) → okno jako „Správce“.
- Hlídač (`hlidac.py`): 6 událostí → Issue `hlidac`, max 1× za 6 h, věta v okně.
- Upozornění správci: MaR jedná jeho tokenem, GitHub na vlastní akce nepípne → e-mail
  („Include your own updates“, rozhodnutí Pavla).

Etapa 4 (Pavle 1. 12. 2026, `claude/TOPI_AI_ETAPA4.md`):
- Hlavní přepínač `switch.mar_topi_ai`: zapnuto = AI smí měnit (topíme), vypnuto = jen čteme
  (data, zprávy, hlídač dál; změny se odmítnou, AI plány stojí). Vypnout smí i povel AI,
  zapnout jen uživatel. Výchozí vypnuto.
- Časované změny: řádky `# plan: <kdy>;<entity_id>;<hodnota>;<popis>` v zmena.csv → jednorázové
  plány v Scheduleru (repeat_type single, štítek `ai`, název „AI <id> <n>“). Vrátit je smaže.
- Denní (opakovaný) plán (Pavle 6. 12. 2026): řádky `# denne: HH:MM;<entity_id>;<hodnota>;<popis>`
  + `# denni_plan: <název>` (+ volitelně `# podminka: ne_bez_mar`) → JEDEN opakovaný plán
  „MaR · <název>“ (každý den, štítek `mar`, okno Plánovač). Stejný název = náhrada; Vrátit ho
  smaže a obnoví předchozí verzi. Max TOPI_AI_DENNI_MAX časů; jeden vadný krok = plán se nezaloží.
- Povely `pro_mar/povel.json`: posli_data, vratit, vypnout (pauza), sledovani, konec_sledovani.
- Živé sledování `switch.mar_ai_sledovani`: á 30 s `live/stav.json` ve větvi `live`,
  pojistka 60 min, po konci se větev smaže.
- Denní balík uloží data.csv i mezi exporty Statistiky (poslední export, prohlížeč dat).
"""
from __future__ import annotations

import base64
import datetime as dt
import importlib
import json
import logging
from collections import deque
from types import SimpleNamespace

import aiohttp

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import (
    async_call_later,
    async_track_time_change,
    async_track_time_interval,
)
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from . import nacteni
from .hlidac import TEXTY as HLIDAC_TEXTY, Hlidac, Snimek
from .const import (
    ACOND_BIT_DEFROST,
    ACOND_BIT_TUV,
    ACOND_COMP_BIT,
    ACOND_INDOOR,
    ACOND_OUTDOOR,
    ACOND_RETURN_ACT,
    STRATEGY_BEZ_MAR,
    CONF_AI_ODESILAT,
    CONF_AI_REPO,
    CONF_AI_TOKEN,
    DOMAIN,
    PREDPOVED_BALIK_HODIN,
    TOPI_AI_DENNI_MAX,
    TOPI_AI_HISTORIE,
    TOPI_AI_HODINA,
    TOPI_AI_NASTAVENO_DNI,
    TOPI_AI_OZNAMENI_S,
    TOPI_AI_OZNAMENI_URL,
    TOPI_AI_SLEDOVANI_MIN,
    TOPI_AI_SLEDOVANI_S,
    TOPI_AI_ZVONEK_S,
    TOPI_AI_LOG_MAX,
    TOPI_AI_OPAKOVANI_S,
    signal_topi_ai_updated,
)

_LOGGER = logging.getLogger(__name__)

API = "https://api.github.com"
ZNACKA = "<!-- mar -->"                 # vše, co píše MaR (rozliší od komentářů správce)
SPRAVCE = "@pavorlechre"
OTAZKA_PLATI_S = 48 * 3600
ACOND_PORUCHA = "binary_sensor.acond_30007_tc_status_bit_2"
DNY = ("po", "út", "st", "čt", "pá", "so", "ne")
DNY_SCHEDULER = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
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

    async def _api(self, metoda: str, cesta: str, data: dict | None = None) -> dict:  # noqa: C901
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
        if stav in (200, 201, 204):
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

    async def vychozi_vetev(self) -> str:
        return (await self._api("GET", "")).get("default_branch") or "main"

    async def vrchol(self, vetev: str, etag: str | None) -> tuple[str | None, str | None]:
        """Podmíněný dotaz na vrchol větve. (sha, etag); sha None = beze změny (304)."""
        h = dict(self._h)
        if etag:
            h["If-None-Match"] = etag
        url = f"{API}/repos/{self.repo}/git/ref/heads/{vetev}"
        try:
            async with self._s.request("GET", url, headers=h,
                                       timeout=aiohttp.ClientTimeout(total=30)) as r:
                if r.status == 304:
                    return None, etag
                if r.status != 200:
                    raise ChybaGitHub(f"vrchol větve: GitHub {r.status}", r.status)
                telo = await r.json(content_type=None)
                return telo["object"]["sha"], r.headers.get("ETag")
        except ChybaGitHub:
            raise
        except Exception as err:  # noqa: BLE001
            raise ChybaGitHub(f"GitHub nedostupný ({type(err).__name__})") from err

    async def soubor(self, cesta: str, ref: str) -> bytes | None:
        """Obsah souboru v daném commitu; None = neexistuje."""
        try:
            telo = await self._api("GET", f"/contents/{cesta}?ref={ref}")
        except ChybaGitHub as err:
            if "nenalezeno" in err.args[0]:
                return None
            raise
        if not isinstance(telo, dict) or telo.get("encoding") != "base64":
            return None
        return base64.b64decode(telo.get("content") or "")

    async def issue(self, nadpis: str, telo: str, stitky: list[str]) -> int:
        try:
            r = await self._api("POST", "/issues", {"title": nadpis, "body": telo, "labels": stitky})
        except ChybaGitHub as err:
            if err.args[1:] != (422,):
                raise
            r = await self._api("POST", "/issues", {"title": nadpis, "body": telo})
        return int(r["number"])

    async def komentar(self, cislo: int, telo: str) -> None:
        await self._api("POST", f"/issues/{cislo}/comments", {"body": telo})

    async def komentare_od(self, od_iso: str, etag: str | None) -> tuple[list | None, str | None]:
        """Komentáře v repu od času (podmíněně). (None, etag) = beze změny."""
        h = dict(self._h)
        if etag:
            h["If-None-Match"] = etag
        url = f"{API}/repos/{self.repo}/issues/comments?since={od_iso}&per_page=50&sort=created&direction=asc"
        try:
            async with self._s.request("GET", url, headers=h,
                                       timeout=aiohttp.ClientTimeout(total=30)) as r:
                if r.status == 304:
                    return None, etag
                if r.status != 200:
                    raise ChybaGitHub(f"komentáře: GitHub {r.status}", r.status)
                return (await r.json(content_type=None)) or [], r.headers.get("ETag")
        except ChybaGitHub:
            raise
        except Exception as err:  # noqa: BLE001
            raise ChybaGitHub(f"GitHub nedostupný ({type(err).__name__})") from err

    async def zapis_vetev(self, vetev: str, zaklad: str, cesta: str, obsah: bytes,
                          zprava: str, sha: str | None) -> str:
        """Zapíše jeden soubor do vedlejší větve (založí ji z `zaklad`). Vrací sha souboru."""
        try:
            await self._api("GET", f"/git/ref/heads/{vetev}")
        except ChybaGitHub as err:
            if "nenalezeno" not in err.args[0]:
                raise
            vrch = (await self._api("GET", f"/git/ref/heads/{zaklad}"))["object"]["sha"]
            await self._api("POST", "/git/refs", {"ref": f"refs/heads/{vetev}", "sha": vrch})
            sha = None
        if sha is None:
            try:
                sha = (await self._api("GET", f"/contents/{cesta}?ref={vetev}")).get("sha")
            except ChybaGitHub as err:
                if "nenalezeno" not in err.args[0]:
                    raise
        data = {"message": zprava, "content": base64.b64encode(obsah).decode(), "branch": vetev}
        if sha:
            data["sha"] = sha
        r = await self._api("PUT", f"/contents/{cesta}", data)
        return ((r or {}).get("content") or {}).get("sha")

    async def smaz_vetev(self, vetev: str) -> None:
        try:
            await self._api("DELETE", f"/git/refs/heads/{vetev}")
        except ChybaGitHub as err:
            if "nenalezeno" not in err.args[0]:
                raise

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
# Etapa 2 – zpětný směr, okno, oznámení (metody správce)
# --------------------------------------------------------------------------- #
class _Etapa2:
    """Mixin do TopiAiManager (oddělené kvůli čitelnosti)."""

    # --- okno: co ukázat ---------------------------------------------------------
    def _pridej(self, typ: str, text: str, od: str = "AI", id_: str | None = None) -> None:
        zp = {"id": id_ or dt_util.now().isoformat(timespec="seconds"),
              "cas": dt_util.now().isoformat(timespec="minutes"),
              "typ": typ, "od": od, "text": text}
        self.st["historie"] = ([zp] + list(self.st["historie"]))[:TOPI_AI_HISTORIE]
        self._uloz()
        self._notify()

    def okno(self) -> tuple[dict | None, dict | None]:
        """(nahoře, dole): čekající návrh > nejnovější zpráva; dole předchozí."""
        h = list(self.st["historie"])
        n = self.st.get("navrh")
        if n:
            nahore = {"typ": "navrh", "od": "AI", "cas": n.get("cas"), "text": n.get("text") or "",
                      "plati_do": n.get("plati_do")}
            return nahore, (h[0] if h else None)
        if not h:
            if not self.zapnuto:
                return ({"typ": "info", "od": "MaR", "cas": None,
                         "text": "Topí AI není zapnuté. Zapíná se v Konfigurovat → Topí AI."}, None)
            return ({"typ": "info", "od": "MaR", "cas": None,
                     "text": "Topí AI je zapnuté. První kontrola přijde po večerním odeslání dat."}, None)
        return h[0], (h[1] if len(h) > 1 else None)

    @property
    def hned(self) -> bool:
        return bool(self.st.get("hned"))

    async def async_set_hned(self, on: bool) -> None:
        self.st["hned"] = bool(on)
        self._uloz()
        self._notify()

    def _promitni_nastaveno(self) -> None:
        iso = self.st.get("nastaveno")
        if iso:
            t = dt_util.parse_datetime(iso)
            if t is None or dt_util.now() - t > dt.timedelta(days=TOPI_AI_NASTAVENO_DNI):
                iso = None
        if self.coordinator is not None:
            self.coordinator.ai_nastaveno = iso

    # --- zvonek ------------------------------------------------------------------
    @callback
    def _tik_zvonek(self, _now=None) -> None:
        self.hass.async_create_task(self.async_zvonek())

    async def async_zvonek(self) -> None:
        if self._zvoni:
            return
        self._zvoni = True
        try:
            self._promitni_nastaveno()
            n = self.st.get("navrh")
            if n and prosle(n.get("plati_do"), dt_util.now()):
                self.st["navrh"] = None
                self._pridej("info", f"Návrh propadl (nikdo ho nepoužil): {n.get('text') or ''}".strip())
                self._potvrd(n.get("id"), "propadlo", "")
            if not self.zapnuto:
                return
            repo, token, _on = self._conf()
            gh = GitHub(async_get_clientsession(self.hass), repo, token)
            if self.st.get("potvrzeni"):
                await self._zapis_potvrzeni(gh)
            for krok in (self._odeslat_frontu, self._nacti_komentare):
                try:                       # rozhovor nesmí zablokovat změny a naopak
                    await krok(gh)
                except ChybaGitHub as err:
                    _LOGGER.debug("Topí AI %s: %s", krok.__name__, err.args[0])
            if not self.st.get("vetev"):
                self.st["vetev"] = await gh.vychozi_vetev()
            sha, etag = await gh.vrchol(self.st["vetev"], self.st.get("ref_etag"))
            if sha is None or sha == self.st.get("ref_sha"):
                return
            zprava = await gh.soubor("pro_mar/zprava.json", sha)
            zmena = await gh.soubor("pro_mar/zmena.csv", sha)
            povel = await gh.soubor("pro_mar/povel.json", sha)
            await self._zpracuj(zprava, zmena)
            await self._povel(povel)
            self.st["ref_sha"], self.st["ref_etag"] = sha, etag
            self._uloz()
            if self.st.get("potvrzeni"):
                await self._zapis_potvrzeni(gh)
            await self._odeslat_frontu(gh)
        except ChybaGitHub as err:
            _LOGGER.debug("Topí AI zvonek: %s", err.args[0])
        except Exception:  # noqa: BLE001 – nadstavba nesmí nic shodit
            _LOGGER.warning("Topí AI: zpracování zprávy z úložiště selhalo", exc_info=True)
        finally:
            self._zvoni = False

    async def _zpracuj(self, zprava_b: bytes | None, zmena_b: bytes | None) -> None:
        zmena_txt = zmena_b.decode("utf-8-sig") if zmena_b else None
        hl = hlavicka_zmeny(zmena_txt) if zmena_txt else {}
        if zmena_txt and hl.get("id") and hl["id"] != self.st.get("zmena_id"):
            self.st["zmena_id"] = hl["id"]
            await self._prijmi_zmenu(hl, zmena_txt)
        if zprava_b:
            try:
                z = json.loads(zprava_b.decode("utf-8-sig"))
            except ValueError:
                _LOGGER.warning("Topí AI: pro_mar/zprava.json není platný JSON")
                return
            zid = str(z.get("id") or "")
            if zid and zid != self.st.get("zprava_id"):
                self.st["zprava_id"] = zid
                typ = z.get("typ") or "info"
                if typ != "zmena":                 # změnu ohlásí _prijmi_zmenu
                    text = str(z.get("text") or "")
                    self._pridej(typ if typ in ("ok", "otazka", "info") else "info", text, "AI", zid)
                    if typ == "otazka":
                        self._do_fronty({"druh": "otazka", "nadpis": f"Otázka AI: {text[:60]}",
                                         "telo": f"{text}\n\n{SPRAVCE} {ZNACKA}",
                                         "stitky": ["otazka"]})

    async def _prijmi_zmenu(self, hl: dict, text: str) -> None:
        zid = hl["id"]
        popis = hl.get("zprava") or "Úprava nastavení"
        if prosle(hl.get("platnost_do"), dt_util.now()):
            self._pridej("info", f"Návrh propadl dřív, než dorazil: {popis}")
            self._potvrd(zid, "propadlo", "")
            return
        if not self.topi:
            self._pridej("info", f"AI navrhuje: {popis} – Topí AI je vypnuté (jen čteme), nic se nemění.")
            self._potvrd(zid, "odmitnuto", "Topí AI vypnuto (jen čteme)")
            return
        if self.hned:
            await self._pouzij(zid, text, popis)
            return
        self.st["navrh"] = {"id": zid, "csv": text, "text": popis,
                            "plati_do": hl.get("platnost_do"),
                            "cas": dt_util.now().isoformat(timespec="minutes")}
        self._uloz()
        self._notify()
        self._potvrd(zid, "ceka", "")

    async def _pouzij(self, zid: str, text: str, popis: str) -> None:
        plany = plany_zmeny(text)
        v = await nacteni.async_nacti(self.hass, text, "Topí AI")
        okamzite = bool(v.nastaveno or v.beze_zmeny or v.odmitnuto or v.neprevzato or v.preskoceno)
        problem = v.odmitnuto or v.neprevzato or (okamzite and not v.nastaveno and not v.beze_zmeny)
        if v.nastaveno:
            self.st["nastaveno"] = dt_util.now().isoformat(timespec="minutes")
            self._promitni_nastaveno()
        # co půjde vrátit: záloha jen když se teď opravdu něco načítalo (ne u změny jen z plánů)
        self.st["pouzita"] = {"id": zid, "zaloha": bool(v.zaloha)}
        podrobne = v.podrobne(limit=40) if okamzite else ""
        plan_ok, plan_chyby = (await self._zaloz_plany(zid, plany)) if plany else ([], [])
        denni = denni_zmeny(text)
        if denni is not None:
            d_ok, d_chyby = await self._zaloz_denni(zid, denni)
            plan_ok += d_ok
            plan_chyby += d_chyby
        if plan_ok:
            podrobne += "\n\n**Naplánováno:**\n" + "\n".join(f"- {p}" for p in plan_ok)
        if plan_chyby:
            podrobne += "\n\n**Plán nezaložen:**\n" + "\n".join(f"- {p}" for p in plan_chyby)
        dovetek = " (část nepřevzata – správce to uvidí)" if problem or plan_chyby else ""
        self._pridej("zmena", popis + dovetek, "AI", zid)
        uspech = v.nastaveno or v.beze_zmeny or plan_ok
        self._potvrd(zid, "pouzito" if uspech else "odmitnuto", podrobne.strip())

    # --- tlačítka ------------------------------------------------------------------
    async def async_pouzit(self) -> None:
        n = self.st.get("navrh")
        if not n:
            return
        if not self.topi:
            self._pridej("info", "Návrh nejde použít – Topí AI je vypnuté (jen čteme).", "MaR")
            return
        self.st["navrh"] = None
        if prosle(n.get("plati_do"), dt_util.now()):
            self._pridej("info", f"Návrh propadl: {n.get('text') or ''}")
            self._potvrd(n.get("id"), "propadlo", "")
            return
        await self._pouzij(n["id"], n["csv"], n.get("text") or "Úprava nastavení")
        self.hass.async_create_task(self.async_zvonek())

    async def async_zahodit(self) -> None:
        n = self.st.get("navrh")
        if not n:
            return
        self.st["navrh"] = None
        self._pridej("info", f"Návrh zahozen: {n.get('text') or ''}", "Vy")
        self._potvrd(n.get("id"), "zahozeno", "")
        self.hass.async_create_task(self.async_zvonek())

    async def async_vratit(self, od: str = "Vy") -> None:
        """Vrátí poslední POUŽITOU změnu: zruší její plány a jen když se při ní něco
        načítalo, načte zálohu před ní. Změna jen z plánů nesmí vrátit starší zálohu
        (Pavle 1. 12.: plán vnoučat by vrátil i Dovolenou)."""
        p = self.st.get("pouzita")
        if p is None:     # stav z verze před b41
            zid = self.st.get("zmena_id")
            p = {"id": zid, "zaloha": zid not in (self.st.get("plany") or {})} if zid else None
        if not p:
            self._pridej("info", "Není co vrátit – žádná změna od AI se zatím nepoužila.", "MaR")
            return
        zid = p.get("id")
        mel_plany = zid in (self.st.get("plany") or {})
        smazano = await self._smaz_plany(zid)
        denni_txt = await self._vrat_denni(zid)
        self.st["pouzita"] = {"id": zid, "zaloha": False}   # podruhé už nic staršího
        casti, podrobne = [], ""
        if mel_plany:
            casti.append(f"zrušeno plánů: {smazano}" if smazano else "plány už nebyly (smazané nebo proběhlé)")
        casti += denni_txt
        if p.get("zaloha"):
            text = await self.hass.async_add_executor_job(nacteni.precti_posledni_zalohu, self.hass)
            if text is not None:
                v = await nacteni.async_nacti(self.hass, text, "záloha")
                podrobne = v.podrobne(limit=40)
                casti.insert(0, "nastavení jako před ní")
        self._uloz()
        if not casti:
            self._pridej("info", "Není co vrátit – poslední změna už je vrácená.", "MaR")
            return
        self._pridej("info", f"Vráceno zpět ({zid}): " + ", ".join(casti) + ".", od)
        self._potvrd(zid, "vraceno", (", ".join(casti) + "\n\n" + podrobne).strip())
        self.hass.async_create_task(self.async_zvonek())

    # --- potvrzení do repa ------------------------------------------------------------
    def _potvrd(self, zid: str | None, vysledek: str, podrobne: str) -> None:
        self.st["potvrzeni"] = {"id": zid, "cas": dt_util.now().isoformat(timespec="seconds"),
                                "vysledek": vysledek, "podrobne": podrobne,
                                "hned": self.hned}
        self._uloz()

    async def _zapis_potvrzeni(self, gh) -> None:
        p = self.st.get("potvrzeni")
        if not p:
            return
        obsah = json.dumps(p, ensure_ascii=False, indent=2).encode("utf-8")
        await gh.commit({"od_mar/potvrzeni.json": obsah}, f"MaR: potvrzení {p.get('id')} – {p['vysledek']}")
        if self.st.get("potvrzeni") is p:
            self.st["potvrzeni"] = None
        self._uloz()

    # --- oznámení všem ----------------------------------------------------------------
    @callback
    def _tik_oznameni(self, _now=None) -> None:
        self.hass.async_create_task(self.async_oznameni())

    async def async_oznameni(self) -> None:
        s = async_get_clientsession(self.hass)
        h = {"User-Agent": "acond_regulator-topi-ai"}
        if self.st.get("ozn_etag"):
            h["If-None-Match"] = self.st["ozn_etag"]
        try:
            async with s.get(TOPI_AI_OZNAMENI_URL, headers=h,
                             timeout=aiohttp.ClientTimeout(total=30)) as r:
                if r.status != 200:
                    return
                data = json.loads(await r.text())
                etag = r.headers.get("ETag")
        except Exception:  # noqa: BLE001 – oznámení jsou nepovinná
            _LOGGER.debug("Topí AI: oznámení nejde načíst", exc_info=True)
            return
        self.st["ozn_etag"] = etag
        polozky = data if isinstance(data, list) else (data or {}).get("oznameni", [])
        videna = list(self.st.get("ozn_videna") or [])
        ted = dt_util.now()
        for o in reversed(polozky):                 # nejstarší první -> nejnovější nahoře
            oid = str((o or {}).get("id") or "")
            if not oid or oid in videna:
                continue
            videna.append(oid)
            if prosle(o.get("plati_do"), ted):
                continue
            self._pridej("info", str(o.get("text") or ""), "Správce", f"ozn-{oid}")
        self.st["ozn_videna"] = videna[-200:]
        self._uloz()


class _Etapa3:
    """Rozhovor (zprávy uživatele, otázky, komentáře správce) a hlídač."""

    # --- zprávy uživatele ---------------------------------------------------------
    async def async_set_koncept(self, text: str) -> None:
        self.koncept = (text or "")[:255]
        self._notify()

    def _otevrena_otazka(self) -> dict | None:
        o = self.st.get("otazka")
        if not o or o.get("odpovezeno") or not o.get("cislo"):
            return None
        t = dt_util.parse_datetime(o.get("cas") or "")
        if t is None or (dt_util.now() - t).total_seconds() > OTAZKA_PLATI_S:
            return None
        return o

    async def async_poslat(self) -> None:
        text = (self.koncept or "").strip()
        if not text:
            return
        if not self.zapnuto:
            self._pridej("info", "Zprávu nejde poslat – Topí AI není zapnuté.", "MaR")
            return
        self.koncept = ""
        o = self._otevrena_otazka()
        if o:
            o["odpovezeno"] = True
            self._pridej("uzivatel", text, "Vy · odpověď")
            self._do_fronty({"druh": "komentar", "cislo": o["cislo"],
                             "telo": f"**Odpověď uživatele:** {text}\n\n{self._stav_ted()}\n\n{SPRAVCE} {ZNACKA}"})
        else:
            self._pridej("uzivatel", text, "Vy")
            self._do_fronty({"druh": "issue", "nadpis": f"Uživatel: {text[:60]}",
                             "telo": f"{text}\n\n{self._stav_ted()}\n\n{SPRAVCE} {ZNACKA}",
                             "stitky": ["uzivatel"]})
        self._pridej("info", self._potvrzeni_prijmu(), "MaR")
        self.hass.async_create_task(self.async_zvonek())

    @staticmethod
    def _potvrzeni_prijmu() -> str:
        """Okamžitá odpověď MaR na zprávu uživatele – ať ví, že neodešla do prázdna."""
        if dt_util.now().hour < 18:
            return "Zprávu má AI – odpoví nejpozději dnes večer."
        return "Zprávu má AI – odpoví zítra."

    def _do_fronty(self, polozka: dict) -> None:
        self.st["odchozi"] = (list(self.st.get("odchozi") or []) + [polozka])[-30:]
        self._uloz()

    async def _odeslat_frontu(self, gh) -> None:
        while self.st.get("odchozi"):
            p = self.st["odchozi"][0]
            if p["druh"] == "komentar":
                await gh.komentar(int(p["cislo"]), p["telo"])
            else:
                cislo = await gh.issue(p["nadpis"], p["telo"], p.get("stitky") or [])
                if p["druh"] == "otazka":
                    self.st["otazka"] = {"cislo": cislo, "cas": dt_util.now().isoformat(timespec="seconds"),
                                         "odpovezeno": False}
                elif p["druh"] == "hlidac":
                    self.st["hlidac_issue"] = {**(self.st.get("hlidac_issue") or {}), p["udalost"]: cislo}
            self.st["odchozi"] = self.st["odchozi"][1:]
            self._uloz()

    def _stav_ted(self) -> str:
        def v(eid):
            s = self.hass.states.get(eid)
            return s.state if s is not None else "?"
        c = self.coordinator
        cil = c.room_set() if c is not None and hasattr(c, "room_set") else None
        strategie = getattr(c, "strategy", "?") if c is not None else "?"
        komp = "běží" if v(ACOND_COMP_BIT) == "on" else "stojí"
        return (f"Stav teď: místnost {v(ACOND_INDOOR)} °C (cíl {cil if cil is not None else '?'}), "
                f"venku {v(ACOND_OUTDOOR)} °C, zpátečka {v(ACOND_RETURN_ACT)} °C, "
                f"kompresor {komp}, strategie {strategie}. Data dne: `denni/` (18:00).")

    # --- komentáře správce -----------------------------------------------------------
    async def _nacti_komentare(self, gh) -> None:
        od = self.st.get("kom_od")
        if not od:
            self.st["kom_od"] = dt_util.utcnow().isoformat(timespec="seconds").replace("+00:00", "Z")
            self._uloz()
            return
        kom, etag = await gh.komentare_od(od, self.st.get("kom_etag"))
        if kom is None:
            return
        self.st["kom_etag"] = etag
        videne = list(self.st.get("kom_videne") or [])
        for k in kom:
            kid = k.get("id")
            telo = str(k.get("body") or "")
            if kid in videne or ZNACKA in telo:
                continue
            videne.append(kid)
            self._pridej("info", telo.strip(), "Správce", f"kom-{kid}")
        self.st["kom_videne"] = videne[-300:]
        self._uloz()

    # --- hlídač --------------------------------------------------------------------
    @callback
    def _tik_hlidac(self, _now=None) -> None:
        if not self.zapnuto:
            return
        try:
            udalosti = self._hlidac.vyhodnot(self._snimek())
        except Exception:  # noqa: BLE001
            _LOGGER.debug("Topí AI hlídač: chyba vyhodnocení", exc_info=True)
            return
        for u in udalosti:
            text = HLIDAC_TEXTY.get(u, u)
            cislo = (self.st.get("hlidac_issue") or {}).get(u)
            telo = f"**Hlídač:** {text}.\n\n{self._stav_ted()}\n\n{SPRAVCE} {ZNACKA}"
            if cislo:
                self._do_fronty({"druh": "komentar", "cislo": cislo, "telo": telo})
            else:
                self._do_fronty({"druh": "hlidac", "udalost": u, "nadpis": f"Hlídač: {text}",
                                 "telo": telo, "stitky": ["hlidac"]})
            self._pridej("info", f"MaR upozornil správce: {text}.", "MaR")
        if udalosti:
            self.hass.async_create_task(self.async_zvonek())

    def _snimek(self) -> Snimek:
        import time

        def st(eid):
            return self.hass.states.get(eid)

        def cislo(eid):
            s = st(eid)
            try:
                return float(s.state) if s is not None else None
            except (TypeError, ValueError):
                return None

        def zap(eid):
            s = st(eid)
            return None if s is None or s.state in ("unknown", "unavailable") else s.state == "on"

        c = self.coordinator
        ret = st(ACOND_RETURN_ACT)
        nedostupne = ret is None or ret.state == "unavailable"
        strategie = getattr(c, "strategy", None)
        zamerne = (strategie == STRATEGY_BEZ_MAR
                   or getattr(c, "utlum_pz", None) is not None
                   or zap("binary_sensor.acond_30007_tc_status_bit_0") is False)
        data = self.hass.data.get(DOMAIN, {}).get(self.entry.entry_id, {}) if hasattr(self.hass, "data") else {}
        zb = data.get("zebra")
        if zb is not None and getattr(zb, "enabled", False) and getattr(zb, "phase_label", None) == "pauza":
            zamerne = True
        dn = data.get("dennoc")
        if dn is not None and getattr(dn, "enabled", False):
            try:
                if not dn.inside_now():
                    zamerne = True
            except Exception:  # noqa: BLE001
                pass
        return Snimek(
            cas=time.monotonic(),
            porucha=bool(zap(ACOND_PORUCHA)),
            nedostupne=nedostupne,
            zapis_selhava=(c is not None and getattr(c, "last_update_success", True) is False),
            mistnost=cislo(ACOND_INDOOR),
            cil=(c.room_set() if c is not None and hasattr(c, "room_set") else None),
            venku=cislo(ACOND_OUTDOOR),
            kompresor=zap(ACOND_COMP_BIT),
            zpatecka=cislo(ACOND_RETURN_ACT),
            strop=getattr(c, "strop_zp", None),
            tuv_odmraz=bool(zap(ACOND_BIT_TUV)) or bool(zap(ACOND_BIT_DEFROST)),
            zamerne_netopi=zamerne,
        )


class _Etapa4:
    """Hlavní přepínač, časované plány (Scheduler), povely, živé sledování."""

    # --- hlavní přepínač -------------------------------------------------------------
    @property
    def topi(self) -> bool:
        return bool(self.st.get("topi"))

    async def async_set_topi(self, on: bool, od: str = "Vy") -> None:
        on = bool(on)
        if on == self.topi:
            return
        self.st["topi"] = on
        if on:
            self._pridej("info", "Topí AI zapnuto – AI smí upravovat nastavení.", od)
        else:
            n = self.st.get("navrh")
            if n:
                self.st["navrh"] = None
                self._potvrd(n.get("id"), "zahozeno", "Topí AI vypnuto")
            self._pridej("info", "Topí AI vypnuto – jen čteme, nic se nemění.", od)
        await self._prepni_plany(on)
        self._uloz()
        self._notify()

    # --- plány (Scheduler) -------------------------------------------------------------
    def _plan_eid(self, popis: str, kdy) -> tuple[str, str]:
        """Čitelný název (Pavle 1. 12.): „AI · TUV 50 °C (vnoučata) · so 5. 12.“."""
        from homeassistant.util import slugify

        zaklad = f"AI · {popis} · {DNY[kdy.weekday()]} {kdy.day}. {kdy.month}."
        jmeno, n = zaklad, 2
        while self.hass.states.get(f"switch.schedule_{slugify(jmeno)}") is not None:
            jmeno, n = f"{zaklad} ({n})", n + 1
        return jmeno, f"switch.schedule_{slugify(jmeno)}"

    async def _zaloz_plany(self, zid: str, plany: list) -> tuple[list[str], list[str]]:
        ok, chyby = [], []
        if not self.hass.services.has_service("scheduler", "add"):
            return [], [f"{p[3] or p[1]} – chybí integrace Scheduler (HACS)" for p in plany]
        ulozeno = []
        for i, (kdy_txt, eid, hodnota, popis) in enumerate(plany, 1):
            kdy = dt_util.parse_datetime(kdy_txt)
            if kdy is None:
                chyby.append(f"{popis or eid}: „{kdy_txt}“ není čas")
                continue
            if kdy.tzinfo is None:
                kdy = kdy.replace(tzinfo=dt_util.DEFAULT_TIME_ZONE)
            kdy = dt_util.as_local(kdy)
            if kdy <= dt_util.now():
                chyby.append(f"{popis or eid}: čas {kdy:%d. %m. %H:%M} už prošel")
                continue
            if nacteni._povoleno(eid) is not None:
                chyby.append(f"{popis or eid}: položku nejde plánovat")
                continue
            sluzba, data, _cil, chyba = nacteni._priprav(self.hass, eid, hodnota)
            if chyba:
                chyby.append(f"{popis or eid}: {chyba}")
                continue
            jmeno, plan_eid = self._plan_eid(popis or eid, kdy)
            try:
                await self.hass.services.async_call("scheduler", "add", {
                    "weekdays": [DNY_SCHEDULER[kdy.weekday()]],   # jen ten den (ne „denně“)
                    "start_date": kdy.strftime("%Y-%m-%d"),
                    "end_date": kdy.strftime("%Y-%m-%d"),
                    "timeslots": [{"start": kdy.strftime("%H:%M:00"), "actions": [
                        {"service": f"{sluzba[0]}.{sluzba[1]}", "entity_id": eid, "service_data": data}]}],
                    "repeat_type": "single",
                    "name": jmeno,
                    "tags": ["ai"],
                }, blocking=True)
            except Exception as err:  # noqa: BLE001
                chyby.append(f"{popis or eid}: Scheduler odmítl ({err})")
                continue
            text = f"{kdy.day}. {kdy.month}. {kdy:%H:%M} {popis or eid}"
            ok.append(text)
            ulozeno.append({"eid": plan_eid, "kdy": kdy.isoformat(timespec="minutes"),
                            "popis": popis or eid})
        if ulozeno:
            self.st["plany"] = {**(self.st.get("plany") or {}), zid: ulozeno}
            self._uloz()
        return ok, chyby

    async def _smaz_plany(self, zid: str | None) -> int:
        plany = (self.st.get("plany") or {}).pop(zid, None) if zid else None
        n = 0
        for p in plany or []:
            if self.hass.states.get(p["eid"]) is None:
                continue
            try:
                await self.hass.services.async_call("scheduler", "remove", {"entity_id": p["eid"]},
                                                    blocking=True)
                n += 1
            except Exception:  # noqa: BLE001
                _LOGGER.debug("Topí AI: plán %s nejde smazat", p["eid"], exc_info=True)
        self._uloz()
        return n

    async def _prepni_plany(self, on: bool) -> None:
        vsechny = [p for plany in (self.st.get("plany") or {}).values() for p in plany]
        vsechny += [{"eid": eid} for eid in (self.st.get("denni") or {})]
        for p in vsechny:
            if self.hass.states.get(p["eid"]) is None:
                continue
            try:
                await self.hass.services.async_call(
                    "switch", "turn_on" if on else "turn_off", {"entity_id": p["eid"]}, blocking=True)
            except Exception:  # noqa: BLE001
                pass

    # --- denní (opakovaný) plán -----------------------------------------------------------
    @staticmethod
    def _denni_jmeno(nazev: str) -> tuple[str, str]:
        from homeassistant.util import slugify

        jmeno = f"MaR · {nazev}"
        return jmeno, f"switch.schedule_{slugify(jmeno)}"

    def _denni_sloty(self, d: dict) -> tuple[list[dict], list[str]]:
        """Kroky -> timesloty Scheduleru. Chyby = seznam; jakákoli chyba = plán nezakládat."""
        chyby, sloty, casy = [], [], set()
        kroky = d.get("kroky") or []
        if not kroky:
            chyby.append("žádný krok `# denne:`")
        if len(kroky) > TOPI_AI_DENNI_MAX:
            chyby.append(f"{len(kroky)} kroků, nejvýš {TOPI_AI_DENNI_MAX}")
        podminky = []
        pod = (d.get("podminka") or "").strip().lower()
        if pod in ("ne_bez_mar", "mimo_bez_mar"):
            podminky = [{"entity_id": "select.mar_strategie", "match_type": "not",
                         "value": STRATEGY_BEZ_MAR}]
        elif pod:
            chyby.append(f"neznámá podmínka „{pod}“ (umím jen ne_bez_mar)")
        for cas_txt, eid, hodnota, popis in kroky:
            cas = nacteni._cas(cas_txt)
            if cas is None:
                chyby.append(f"„{cas_txt}“ není čas (hh:mm)")
                continue
            if cas in casy:
                chyby.append(f"čas {cas[:5]} je dvakrát")
                continue
            casy.add(cas)
            duvod = nacteni._povoleno(eid)
            if duvod is not None:
                chyby.append(f"{cas[:5]} {eid}: {duvod}")
                continue
            sluzba, data, _cil, chyba = nacteni._priprav(self.hass, eid, hodnota)
            if chyba:
                chyby.append(f"{cas[:5]} {popis or eid}: {chyba}")
                continue
            sloty.append({"start": cas,
                          "conditions": [dict(c) for c in podminky],
                          "condition_type": "and",
                          "track_conditions": False,
                          "actions": [{"service": f"{sluzba[0]}.{sluzba[1]}", "entity_id": eid,
                                       "service_data": data}]})
        return sorted(sloty, key=lambda s: s["start"]), chyby

    async def _scheduler_denni(self, d: dict) -> tuple[str | None, str | None]:
        """Založí (nebo nahradí) opakovaný plán podle definice d. -> (eid, chyba)."""
        sloty, chyby = self._denni_sloty(d)
        if chyby:
            return None, "; ".join(chyby)
        jmeno, eid = self._denni_jmeno(d["nazev"])
        if self.hass.states.get(eid) is not None:
            try:
                await self.hass.services.async_call("scheduler", "remove", {"entity_id": eid},
                                                    blocking=True)
            except Exception as err:  # noqa: BLE001
                return None, f"starý plán nejde smazat ({err})"
        try:
            await self.hass.services.async_call("scheduler", "add", {
                "weekdays": ["daily"],
                "repeat_type": "repeat",
                "timeslots": sloty,
                "name": jmeno,
                "tags": ["mar"],
            }, blocking=True)
        except Exception as err:  # noqa: BLE001
            return None, f"Scheduler odmítl ({err})"
        return eid, None

    @staticmethod
    def _denni_popis(d: dict) -> str:
        kroky = sorted(d.get("kroky") or [], key=lambda k: nacteni._cas(k[0]) or "")
        txt = f"Denní plán „{d['nazev']}“: {len(kroky)} časů"
        if kroky:
            txt += f" ({kroky[0][0]}–{kroky[-1][0]})"
        if (d.get("podminka") or "").strip():
            txt += ", jen když strategie není Bez MaR"
        return txt

    async def _zaloz_denni(self, zid: str, d: dict) -> tuple[list[str], list[str]]:
        if not self.hass.services.has_service("scheduler", "add"):
            return [], [f"Denní plán „{d['nazev']}“ – chybí integrace Scheduler (HACS)"]
        _jmeno, eid = self._denni_jmeno(d["nazev"])
        evid = self.st.setdefault("denni", {})
        stary = evid.get(eid)
        nove_eid, chyba = await self._scheduler_denni(d)
        if chyba:
            return [], [f"Denní plán „{d['nazev']}“ nezaložen: {chyba}"]
        predchozi = None
        if stary is not None:
            predchozi = {k: stary[k] for k in ("nazev", "kroky", "podminka")}
        evid[nove_eid] = {"nazev": d["nazev"], "kroky": [list(k) for k in d["kroky"]],
                          "podminka": d.get("podminka") or "", "zid": zid, "predchozi": predchozi}
        self._uloz()
        kroky = "\n".join(f"  - {k[0]} {k[3] or k[1]} → {k[2]}"
                          for k in sorted(d["kroky"], key=lambda k: nacteni._cas(k[0]) or ""))
        return [self._denni_popis(d) + ("" if predchozi is None else " (nahradil předchozí)")
                + "\n" + kroky], []

    async def _vrat_denni(self, zid: str | None) -> list[str]:
        """Vrátit: denní plány založené změnou zid smaže a obnoví jejich předchozí verzi."""
        evid = self.st.get("denni") or {}
        out = []
        for eid, z in list(evid.items()):
            if not zid or z.get("zid") != zid:
                continue
            if self.hass.states.get(eid) is not None:
                try:
                    await self.hass.services.async_call("scheduler", "remove", {"entity_id": eid},
                                                        blocking=True)
                except Exception:  # noqa: BLE001
                    _LOGGER.debug("Topí AI: denní plán %s nejde smazat", eid, exc_info=True)
            evid.pop(eid, None)
            pred = z.get("predchozi")
            if pred:
                nove_eid, chyba = await self._scheduler_denni(pred)
                if chyba:
                    out.append(f"denní plán „{z['nazev']}“ zrušen, předchozí nejde obnovit ({chyba})")
                else:
                    evid[nove_eid] = {**pred, "zid": None, "predchozi": None}
                    out.append(f"denní plán „{z['nazev']}“ vrácen na předchozí verzi")
            else:
                out.append(f"denní plán „{z['nazev']}“ zrušen")
        self.st["denni"] = evid
        self._uloz()
        return out

    def denni_plany(self) -> list[dict]:
        """Opakované plány od AI (pro okno). Ručně smazané v Plánovači se vyřadí."""
        evid = self.st.get("denni") or {}
        out = []
        if self.hass.services.has_service("scheduler", "add"):
            zmizele = [eid for eid in evid if self.hass.states.get(eid) is None]
            if zmizele:
                for eid in zmizele:
                    evid.pop(eid, None)
                self.st["denni"] = evid
                self._uloz()
        for eid, z in evid.items():
            st = self.hass.states.get(eid)
            out.append({"eid": eid, "nazev": z["nazev"], "kroku": len(z.get("kroky") or []),
                        "podminka": z.get("podminka") or "",
                        "zapnuto": st is not None and st.state != "off"})
        return out

    def naplanovano(self) -> list[dict]:
        """Budoucí AI plány (pro okno). Proběhlé se z evidence vyřadí."""
        ted = dt_util.now()
        out, cisteni = [], {}
        for zid, plany in (self.st.get("plany") or {}).items():
            budouci = [p for p in plany if (dt_util.parse_datetime(p["kdy"]) or ted) > ted]
            if self.hass.services.has_service("scheduler", "add"):   # ručně smazané v Plánovači
                budouci = [p for p in budouci if self.hass.states.get(p["eid"]) is not None]
            if budouci:
                cisteni[zid] = budouci
                out += budouci
        if cisteni != (self.st.get("plany") or {}):
            self.st["plany"] = cisteni
            self._uloz()
        return sorted(out, key=lambda p: p["kdy"])

    # --- povely --------------------------------------------------------------------------
    async def _povel(self, povel_b: bytes | None) -> None:
        if not povel_b:
            return
        try:
            p = json.loads(povel_b.decode("utf-8-sig"))
        except ValueError:
            _LOGGER.warning("Topí AI: pro_mar/povel.json není platný JSON")
            return
        pid = str(p.get("id") or "")
        if not pid or pid == self.st.get("povel_id"):
            return
        self.st["povel_id"] = pid
        self._uloz()
        co = str(p.get("povel") or "").strip().lower()
        if co == "posli_data":
            self.hass.async_create_task(self._odeslat(zdroj="povel"))
        elif co == "vratit":
            await self.async_vratit(od="AI")
        elif co in ("vypnout", "pauza"):
            await self.async_set_topi(False, od="AI")
        elif co == "sledovani":
            await self.async_set_sledovani(True, od="AI")
        elif co == "konec_sledovani":
            await self.async_set_sledovani(False, od="AI")
        else:
            self._potvrd(pid, "odmitnuto", f"neznámý povel „{co}“ (zapnout Topí AI smí jen uživatel)")
            return
        self._potvrd(pid, "provedeno", co)

    # --- živé sledování ---------------------------------------------------------------------
    @property
    def sledovani(self) -> bool:
        return bool(self.st.get("sledovani_do"))

    async def async_set_sledovani(self, on: bool, od: str = "Vy") -> None:
        if on:
            if not self.zapnuto:
                self._pridej("info", "Živé sledování nejde – Topí AI není nastavené.", "MaR")
                return
            do = dt_util.now() + dt.timedelta(minutes=TOPI_AI_SLEDOVANI_MIN)
            nove = not self.sledovani
            self.st["sledovani_do"] = do.isoformat(timespec="seconds")
            if self._sled_unsub is None:
                self._sled_unsub = async_track_time_interval(
                    self.hass, self._tik_sledovani, dt.timedelta(seconds=TOPI_AI_SLEDOVANI_S))
            if nove:
                self._pridej("info", f"Živé sledování zapnuto (nejdéle do {do:%H:%M}).", od)
            self.hass.async_create_task(self._zapis_sledovani())
        else:
            if not self.sledovani and self._sled_unsub is None:
                return
            self.st["sledovani_do"] = None
            if self._sled_unsub is not None:
                self._sled_unsub()
                self._sled_unsub = None
            self._sled_sha = None
            self._pridej("info", "Živé sledování vypnuto.", od)
            self.hass.async_create_task(self._smaz_live())
        self._uloz()
        self._notify()

    def _obnov_sledovani(self) -> None:
        """Po restartu: běží-li ještě, pokračuj; jinak ukliď."""
        do = dt_util.parse_datetime(self.st.get("sledovani_do") or "")
        if do is None:
            return
        if do <= dt_util.now():
            self.st["sledovani_do"] = None
            return
        self._sled_unsub = async_track_time_interval(
            self.hass, self._tik_sledovani, dt.timedelta(seconds=TOPI_AI_SLEDOVANI_S))

    @callback
    def _tik_sledovani(self, _now=None) -> None:
        do = dt_util.parse_datetime(self.st.get("sledovani_do") or "")
        if do is None or do <= dt_util.now():
            self.hass.async_create_task(self.async_set_sledovani(False, od="MaR"))
            return
        self.hass.async_create_task(self._zapis_sledovani())

    async def _zapis_sledovani(self) -> None:
        if not self.sledovani or not self.zapnuto:
            return
        try:
            repo, token, _ = self._conf()
            gh = GitHub(async_get_clientsession(self.hass), repo, token)
            if not self.st.get("vetev"):
                self.st["vetev"] = await gh.vychozi_vetev()
            obsah = json.dumps(self._zivy_stav(), ensure_ascii=False, indent=1).encode("utf-8")
            self._sled_sha = await gh.zapis_vetev("live", self.st["vetev"], "live/stav.json", obsah,
                                                  "MaR: živé sledování", self._sled_sha)
        except ChybaGitHub as err:
            self._sled_sha = None
            _LOGGER.debug("Topí AI sledování: %s", err.args[0])
        except Exception:  # noqa: BLE001
            _LOGGER.debug("Topí AI sledování selhalo", exc_info=True)

    async def _smaz_live(self) -> None:
        if not self.zapnuto:
            return
        try:
            repo, token, _ = self._conf()
            await GitHub(async_get_clientsession(self.hass), repo, token).smaz_vetev("live")
        except Exception:  # noqa: BLE001
            _LOGGER.debug("Topí AI: větev live nejde smazat", exc_info=True)

    def _zivy_stav(self) -> dict:
        out = {"cas": dt_util.now().isoformat(timespec="seconds"),
               "do": self.st.get("sledovani_do")}
        try:
            out.update(self._export.aktualni_radek())
        except Exception:  # noqa: BLE001
            pass
        st = self.hass.states.get("sensor.mar_stav")
        if st is not None:
            out["stav_regulace"] = st.attributes.get("veta")
            out["strategie"] = st.attributes.get("strategie")
        c = self.coordinator
        if c is not None:
            out["strop_zpatecky"] = getattr(c, "strop_zp", None)
            out["cil_mistnosti"] = c.room_set() if hasattr(c, "room_set") else None
        out["porucha"] = (self.hass.states.get(ACOND_PORUCHA) or SimpleNamespace(state=None)).state
        return out


# --------------------------------------------------------------------------- #
# Správce
# --------------------------------------------------------------------------- #
class TopiAiManager(_Etapa4, _Etapa3, _Etapa2):
    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, export) -> None:
        self.hass = hass
        self.entry = entry
        self._export = export
        self.bezi = False
        self.vysledek: dict = {}
        self._log = LogSbirac()
        self._unsubs: list = []
        self._opakovani = None
        # etapa 2 – trvalý stav (Store)
        self._store = Store(hass, 1, f"{DOMAIN}_topi_ai_{entry.entry_id}")
        self.st: dict = {
            "hned": False,            # Použít hned (jinak Na tlačítko)
            "vetev": None,
            "ref_etag": None,
            "ref_sha": None,
            "zprava_id": None,        # poslední zpracovaná pro_mar/zprava.json
            "zmena_id": None,         # poslední zpracovaná pro_mar/zmena.csv
            "navrh": None,            # čekající návrh {id, csv, text, plati_do, cas}
            "historie": [],           # zprávy, nejnovější první
            "ozn_etag": None,
            "ozn_videna": [],
            "potvrzeni": None,        # čeká na zápis do repa
            "nastaveno": None,        # ISO – kdy AI naposledy nastavila (Stav regulace)
            # etapa 3
            "odchozi": [],            # fronta Issue/komentářů do repa
            "otazka": None,           # {cislo, cas, odpovezeno} – poslední otázka AI
            "kom_etag": None,
            "kom_od": None,           # ISO – odkdy číst komentáře správce
            "kom_videne": [],
            "hlidac_issue": {},       # událost -> číslo Issue
            # etapa 4
            "topi": False,            # hlavní přepínač Topí AI (výchozí jen čteme)
            "plany": {},              # id změny -> [{eid, kdy, popis}] (plány v Scheduleru)
            "povel_id": None,
            "sledovani_do": None,     # ISO – živé sledování (pojistka 60 min)
        }
        self._sled_unsub = None
        self._sled_sha = None
        self.koncept = ""             # text.mar_ai_zprava_pro (nepersistuje)
        self._hlidac = Hlidac()
        self.coordinator = None       # pro řádek „Nastaveno AI“ ve Stavu regulace
        self._zvoni = False

    # --- nastavení ---------------------------------------------------------
    def _conf(self) -> tuple[str, str, bool]:
        d = self.entry.data
        return (d.get(CONF_AI_REPO) or "", d.get(CONF_AI_TOKEN) or "", bool(d.get(CONF_AI_ODESILAT)))

    @property
    def zapnuto(self) -> bool:
        repo, token, on = self._conf()
        return bool(on and repo and token)

    # --- životní cyklus ------------------------------------------------------
    async def async_load(self) -> None:
        try:
            ulozeno = await self._store.async_load()
        except Exception:  # noqa: BLE001
            ulozeno = None
        if isinstance(ulozeno, dict):
            self.st.update({k: v for k, v in ulozeno.items() if k in self.st})
        self._promitni_nastaveno()
        self._obnov_sledovani()

    def _uloz(self) -> None:
        self._store.async_delay_save(lambda: self.st, 2)

    def start(self) -> None:
        self._log.zapoj()
        self._unsubs.append(async_track_time_change(
            self.hass, self._plan, hour=TOPI_AI_HODINA, minute=0, second=0))
        self._unsubs.append(async_track_time_interval(
            self.hass, self._tik_zvonek, dt.timedelta(seconds=TOPI_AI_ZVONEK_S)))
        self._unsubs.append(async_track_time_interval(
            self.hass, self._tik_oznameni, dt.timedelta(seconds=TOPI_AI_OZNAMENI_S)))
        self._unsubs.append(async_call_later(self.hass, 90, self._tik_oznameni))
        self._unsubs.append(async_track_time_interval(
            self.hass, self._tik_hlidac, dt.timedelta(seconds=60)))

    def shutdown(self) -> None:
        self._log.odpoj()
        if self._sled_unsub is not None:
            self._sled_unsub()
            self._sled_unsub = None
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
        try:   # i mezi exporty Statistiky (poslední export, prohlížeč dat) – i bez internetu
            await self._export.async_ulozit(data, radku, start, konec, f"Topí AI {zdroj} · 24 h")
        except Exception:  # noqa: BLE001
            _LOGGER.debug("Topí AI: lokální uložení exportu selhalo", exc_info=True)

        nast, polozek = nacteni.stav_nastaveni_text(self.hass)
        soubory["nastaveni.csv"] = nast.encode("utf-8")

        pred = self._predpoved_csv()
        if pred is None:
            chybi.append("předpověď")
        else:
            soubory["predpoved.csv"] = pred.encode("utf-8")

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

    def _predpoved_csv(self) -> str | None:
        """Předpověď venkovní teploty na PREDPOVED_BALIK_HODIN po hodinách (open-meteo, met.no, průměr).

        Bere to, co MaR stejně stahuje pro T ekv – žádný dotaz navíc. Chybí-li, vrací None.
        """
        c = self.coordinator
        if c is None:
            return None
        s1 = {p["datetime"]: p["temperature"] for p in (getattr(c, "pocasi_s1", None) or [])}
        s2 = {p["datetime"]: p["temperature"] for p in (getattr(c, "pocasi_s2", None) or [])}
        avg = list(getattr(c, "pocasi_avg", None) or [])
        if not avg:
            return None
        konec = dt_util.utcnow() + dt.timedelta(hours=PREDPOVED_BALIK_HODIN)

        def cislo(v) -> str:
            return "" if v is None else f"{float(v):.1f}".replace(".", ",")

        radky = ["cas;open_meteo;met_no;prumer"]
        for p in avg:
            cas = dt_util.parse_datetime(str(p.get("datetime", "")))
            if cas is None or cas > konec:
                continue
            klic = p["datetime"]
            radky.append(";".join([dt_util.as_local(cas).isoformat(timespec="minutes"),
                                   cislo(s1.get(klic)), cislo(s2.get(klic)), cislo(p.get("temperature"))]))
        return "\n".join(radky) + "\n" if len(radky) > 1 else None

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


# --------------------------------------------------------------------------- #
# Etapa 2 – čisté pomocníky (bez HA, testovatelné)
# --------------------------------------------------------------------------- #
def hlavicka_zmeny(text: str) -> dict[str, str]:
    """`# klic: hodnota` z úvodních komentářů souboru se změnou."""
    out: dict[str, str] = {}
    for raw in text.lstrip("\ufeff").splitlines():
        r = raw.strip()
        if not r:
            continue
        if not r.startswith("#"):
            break
        if ":" in r:
            k, v = r[1:].split(":", 1)
            out[k.strip().lower()] = v.strip()
    return out


def prosle(plati_do: str | None, ted: dt.datetime) -> bool:
    if not plati_do:
        return False
    t = dt_util.parse_datetime(plati_do)
    if t is None:
        try:
            t = dt.datetime.fromisoformat(plati_do)
        except ValueError:
            return False
    if t.tzinfo is None:
        t = t.replace(tzinfo=dt_util.DEFAULT_TIME_ZONE)
    return ted > t


def denni_zmeny(text: str) -> dict | None:
    """Denní plán z hlavičky: `# denni_plan: <název>`, `# podminka: ne_bez_mar`,
    `# denne: HH:MM;<entity_id>;<hodnota>;<popis>` (víc řádků). None = žádný krok."""
    nazev, podminka, kroky = "", "", []
    for raw in (text or "").lstrip("\ufeff").splitlines():
        r = raw.strip()
        if not r:
            continue
        if not r.startswith("#"):
            break
        telo = r[1:].strip()
        klic, _, hodn = telo.partition(":")
        klic = klic.strip().lower()
        if klic == "denne":
            casti = [c.strip() for c in hodn.split(";")]
            if len(casti) >= 3 and casti[0] and casti[1]:
                kroky.append((casti[0], casti[1], casti[2], casti[3] if len(casti) > 3 else ""))
        elif klic == "denni_plan":
            nazev = hodn.strip()
        elif klic == "podminka":
            podminka = hodn.strip()
    if not kroky:
        return None
    return {"nazev": nazev or "denní plán AI", "podminka": podminka, "kroky": kroky}


def plany_zmeny(text: str) -> list[tuple[str, str, str, str]]:
    """`# plan: <kdy>;<entity_id>;<hodnota>;<popis>` z hlavičky souboru se změnou."""
    out = []
    for raw in (text or "").lstrip("\ufeff").splitlines():
        r = raw.strip()
        if not r:
            continue
        if not r.startswith("#"):
            break
        tělo = r[1:].strip()
        if not tělo.lower().startswith("plan:"):
            continue
        casti = [c.strip() for c in tělo[5:].split(";")]
        if len(casti) >= 3 and casti[0] and casti[1]:
            out.append((casti[0], casti[1], casti[2], casti[3] if len(casti) > 3 else ""))
    return out
