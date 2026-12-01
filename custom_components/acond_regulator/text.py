"""Text entity MaR – zdrojové entity FVE (přetok / výroba / baterie).

Uživatel sem vloží `entity_id` svého střídače (nejlíp ze schránky). Předvyplněno
pro Goodwe; jiný střídač přepíše. Hodnota se protlačí do FveControlleru, který se
podle ní (od)hlásí ze sledování zdroje. Persistováno přes RestoreEntity – po
restartu se obnoví poslední vložené entity_id (ne default).

-> text.mar_fve_zdroj_pretok / _vyroba / _baterie
"""

from __future__ import annotations

from homeassistant.components.text import TextEntity, TextMode
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.restore_state import RestoreEntity

from .const import (
    DOMAIN,
    PROFIL_NAME_MAX,
    PROFIL_NAZEV_KEY,
    FVE_SRC_BATERIE_DEFAULT,
    FVE_SRC_BATERIE_KEY,
    FVE_SRC_PRETOK_DEFAULT,
    FVE_SRC_PRETOK_KEY,
    FVE_SRC_VYROBA_DEFAULT,
    FVE_SRC_VYROBA_KEY,
    FVE_SRC_IMPORT_DNES_KEY,
    FVE_SRC_EXPORT_DNES_KEY,
    FVE_SRC_VYROBA_DNES_KEY,
    TOPENI_SRC_BATT_VYKON_KEY,
    TOPENI_SRC_BATT_VYKON_DEFAULT,
    device_info,
)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    data = hass.data[DOMAIN][entry.entry_id]
    fve = data["fve"]
    topeni = data["topeni"]
    async_add_entities(
        [
            # -> text.mar_ai_zprava_pro: zpráva uživatele pro správce (Topí AI, etapa 3)
            TopiAiZpravaText(hass.data[DOMAIN][entry.entry_id]["topi_ai"], entry),
            FveSourceText(fve, entry, FVE_SRC_PRETOK_KEY, "Fve zdroj pretok",
                          FVE_SRC_PRETOK_DEFAULT, fve.set_source_pretok,
                          "mdi:transmission-tower-export"),
            FveSourceText(fve, entry, FVE_SRC_VYROBA_KEY, "Fve zdroj vyroba",
                          FVE_SRC_VYROBA_DEFAULT, fve.set_source_vyroba,
                          "mdi:solar-power"),
            FveSourceText(fve, entry, FVE_SRC_BATERIE_KEY, "Fve zdroj baterie",
                          FVE_SRC_BATERIE_DEFAULT, fve.set_source_baterie,
                          "mdi:battery-70"),
            # nepovinné vlastní denní senzory pro schéma (prázdné = MaR sčítá sám)
            FveSourceText(fve, entry, FVE_SRC_IMPORT_DNES_KEY, "Fve zdroj import dnes",
                          "", fve.set_source_import_dnes, "mdi:transmission-tower-import"),
            FveSourceText(fve, entry, FVE_SRC_EXPORT_DNES_KEY, "Fve zdroj export dnes",
                          "", fve.set_source_export_dnes, "mdi:transmission-tower-export"),
            FveSourceText(fve, entry, FVE_SRC_VYROBA_DNES_KEY, "Fve zdroj vyroba dnes",
                          "", fve.set_source_vyroba_dnes, "mdi:solar-power-variant"),
            # -> text.mar_topeni_zdroj_baterie_vykon (znaménkový výkon baterie, +nabíjí)
            FveSourceText(topeni, entry, TOPENI_SRC_BATT_VYKON_KEY,
                          "Topeni zdroj baterie vykon", TOPENI_SRC_BATT_VYKON_DEFAULT,
                          topeni.set_source_batt_vykon, "mdi:battery-charging"),
            # -> text.mar_profil_nazev
            ProfilNazevText(data["profily"], entry),
        ]
    )


class FveSourceText(RestoreEntity, TextEntity):
    """Jedno zdrojové entity_id pro FVE. Default = Goodwe (jen když ta entita v HA
    existuje, jinak prázdné), přepíše uživatel."""

    _attr_has_entity_name = True
    _attr_mode = TextMode.TEXT
    _attr_native_min = 0
    _attr_native_max = 255

    def __init__(self, fve, entry: ConfigEntry, key: str, name: str,
                 default: str, setter, icon: str) -> None:
        self._fve = fve
        self._key = key
        self._default = default
        self._setter = setter
        self._attr_name = name
        self._attr_icon = icon
        self._attr_native_value = default
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        self._attr_device_info = device_info(entry.entry_id)

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        last = await self.async_get_last_state()
        if last is not None and last.state not in ("unknown", "unavailable", None):
            self._attr_native_value = last.state
        elif self._default and not self._entita_existuje(self._default):
            # První založení: předvyplnit jen to, co v HA opravdu je (GoodWe).
            # Jinak by MaR u cizího střídače / bez FVE či baterie hádal, že je má.
            self._attr_native_value = ""
        # protlač do controlleru (nasadí odběr zdroje); evaluate běží až po resume
        self._setter(self._attr_native_value)

    def _entita_existuje(self, entity_id: str) -> bool:
        if self.hass.states.get(entity_id) is not None:
            return True
        return er.async_get(self.hass).async_get(entity_id) is not None

    async def async_set_value(self, value: str) -> None:
        self._attr_native_value = value
        self._setter(value)
        self.async_write_ha_state()
        # živá změna zdroje -> re-subscribe + přepočet
        await self._fve.async_apply_config()


class ProfilNazevText(RestoreEntity, TextEntity):
    """text.mar_profil_nazev – jméno pro „Uložit jako".

    Rozbalovátko samo pojmenovat neumí, proto textové pole. Jméno se zároveň
    porovnává s existujícími soubory (binary_sensor.mar_profil_kolize), takže
    každý úhoz překresluje kolizní tlačítko."""

    _attr_has_entity_name = True
    _attr_name = "Profil nazev"
    _attr_icon = "mdi:tag-outline"
    _attr_should_poll = False
    _attr_mode = TextMode.TEXT
    _attr_native_min = 0
    _attr_native_max = PROFIL_NAME_MAX

    def __init__(self, profily, entry: ConfigEntry) -> None:
        self._profily = profily
        self._attr_native_value = ""
        self._attr_unique_id = f"{entry.entry_id}_{PROFIL_NAZEV_KEY}"
        self._attr_device_info = device_info(entry.entry_id)

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        last = await self.async_get_last_state()
        if last is not None and last.state not in ("unknown", "unavailable", None):
            self._attr_native_value = last.state
        # Jméno profilu se nepředvyplňuje (větev s _default patří jen FveSourceText;
        # sem se omylem dostala v 0.18.0b14 a při první instalaci shodila entitu).
        self._profily.set_nazev(self._attr_native_value)

    async def async_set_value(self, value: str) -> None:
        self._attr_native_value = value
        self._profily.set_nazev(value)
        self.async_write_ha_state()



class TopiAiZpravaText(TextEntity):
    """Topí AI – zpráva pro správce (max 255 znaků). Odesílá se tlačítkem
    button.mar_ai_poslat; po odeslání se pole vyprázdní. -> text.mar_ai_zprava_pro"""

    _attr_has_entity_name = True
    _attr_name = "Ai zprava pro"
    _attr_icon = "mdi:message-reply-text-outline"
    _attr_mode = TextMode.TEXT
    _attr_native_max = 255
    _attr_native_min = 0
    _attr_should_poll = False

    def __init__(self, topi_ai, entry: ConfigEntry) -> None:
        self._ai = topi_ai
        self._entry = entry
        self._attr_unique_id = f"{entry.entry_id}_ai_zprava_pro"
        self._attr_device_info = device_info(entry.entry_id)

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        from homeassistant.helpers.dispatcher import async_dispatcher_connect

        from .const import signal_topi_ai_updated
        self.async_on_remove(async_dispatcher_connect(
            self.hass, signal_topi_ai_updated(self._entry.entry_id), self.async_write_ha_state))

    @property
    def native_value(self) -> str:
        return self._ai.koncept

    async def async_set_value(self, value: str) -> None:
        await self._ai.async_set_koncept(value)
