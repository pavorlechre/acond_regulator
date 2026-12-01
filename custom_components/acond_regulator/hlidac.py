"""Topí AI – hlídač (etapa 3, Pavle 1. 12. 2026: „zkusme takto, ono se to ukáže“).

Mimo denní kontrolu upozorní správce (Issue se štítkem `hlidac` v úložišti uživatele) jen při
vážné situaci. Každá událost nejvýš 1× za 6 h, opakování = komentář do téhož Issue. Uživatel o
upozornění ví (věta v okně Topí AI). Běží jen se zapnutým Topí AI.

Čistá logika (`Hlidac.vyhodnot`) bez HA – vstupem je snímek hodnot, výstupem seznam událostí.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field

# prahy (konstanty – doladí se v provozu)
PORUCHA_S = 2 * 60
MODBUS_S = 15 * 60
ZAPIS_S = 15 * 60
ZIMA_POD = 1.5
ZIMA_S = 2 * 3600
STOJI_S = 2 * 3600
STOJI_POD = 0.5
ZPATECKA_NAD = 2.0
ZPATECKA_S = 10 * 60
OPAKOVANI_S = 6 * 3600

TEXTY = {
    "porucha": "Porucha tepelného čerpadla",
    "modbus": "Tepelné čerpadlo nekomunikuje s Home Assistantem",
    "zapis": "MaR nemůže zapisovat do tepelného čerpadla",
    "zima": "V domě je výrazně chladněji, než má být",
    "stoji": "Kompresor dlouho stojí, i když je zima a v domě chladno",
    "zpatecka": "Zpátečka je nad stropem zpátečky",
}


@dataclass
class Snimek:
    cas: float                       # monotonic s
    porucha: bool = False
    nedostupne: bool = False         # entity Aconda unavailable
    zapis_selhava: bool = False      # cyklus MaR nedoběhl (last_update_success False)
    mistnost: float | None = None
    cil: float | None = None
    venku: float | None = None
    kompresor: bool | None = None
    zpatecka: float | None = None
    strop: float | None = None
    tuv_odmraz: bool = False
    zamerne_netopi: bool = False     # Bez MaR / pauza Zebry / mimo okno Den/noc / útlum


@dataclass
class Hlidac:
    _od: dict = field(default_factory=dict)          # událost -> od kdy platí
    _hlaseno: dict = field(default_factory=dict)     # událost -> kdy naposledy hlášeno
    _mistnost: deque = field(default_factory=lambda: deque(maxlen=200))
    _kompresor_stoji_od: float | None = None

    def _drzi(self, klic: str, plati: bool, cas: float, delka: float) -> bool:
        if not plati:
            self._od.pop(klic, None)
            return False
        self._od.setdefault(klic, cas)
        return cas - self._od[klic] >= delka

    def vyhodnot(self, s: Snimek) -> list[str]:
        """Události k nahlášení teď (už s ohledem na 6 h mezi hlášeními)."""
        if s.mistnost is not None:
            self._mistnost.append((s.cas, s.mistnost))
        while self._mistnost and s.cas - self._mistnost[0][0] > ZIMA_S + 600:
            self._mistnost.popleft()
        if s.kompresor is False:
            if self._kompresor_stoji_od is None:
                self._kompresor_stoji_od = s.cas
        elif s.kompresor is True:
            self._kompresor_stoji_od = None

        ud: dict[str, bool] = {}
        ud["porucha"] = self._drzi("porucha", s.porucha, s.cas, PORUCHA_S)
        ud["modbus"] = self._drzi("modbus", s.nedostupne, s.cas, MODBUS_S)
        ud["zapis"] = self._drzi("zapis", s.zapis_selhava and not s.nedostupne, s.cas, ZAPIS_S)

        zima = (s.mistnost is not None and s.cil is not None
                and s.mistnost <= s.cil - ZIMA_POD and not s.nedostupne)
        if zima:
            # „a neroste“: za poslední 2 h se nezvedla o 0,2 °C a víc
            stare = [m for t, m in self._mistnost if s.cas - t >= ZIMA_S]
            roste = bool(stare) and s.mistnost - stare[-1] >= 0.2
            zima = not roste
        ud["zima"] = self._drzi("zima", zima, s.cas, ZIMA_S)

        stoji = (self._kompresor_stoji_od is not None
                 and s.venku is not None and s.venku < 0
                 and s.mistnost is not None and s.cil is not None
                 and s.mistnost < s.cil - STOJI_POD
                 and not s.zamerne_netopi and not s.nedostupne and not s.porucha)
        ud["stoji"] = stoji and s.cas - self._kompresor_stoji_od >= STOJI_S

        vysoko = (s.zpatecka is not None and s.strop is not None
                  and s.zpatecka >= s.strop + ZPATECKA_NAD and not s.tuv_odmraz)
        ud["zpatecka"] = self._drzi("zpatecka", vysoko, s.cas, ZPATECKA_S)

        out = []
        for k, plati in ud.items():
            if not plati:
                continue
            posl = self._hlaseno.get(k)
            if posl is None or s.cas - posl >= OPAKOVANI_S:
                self._hlaseno[k] = s.cas
                out.append(k)
        return out
