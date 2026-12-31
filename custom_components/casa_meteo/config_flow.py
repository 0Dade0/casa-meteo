"""Configurazione: serve solo scegliere il telefono da seguire."""
from __future__ import annotations

import voluptuous as vol
from homeassistant.config_entries import ConfigFlow, OptionsFlow
from homeassistant.core import callback
from homeassistant.helpers import selector

from .const import CONF_TELEFONO, DOMAIN, SOGLIE


def _schema(ora=None):
    k = vol.Optional(CONF_TELEFONO, description={"suggested_value": ora})
    return vol.Schema({k: selector.EntitySelector(selector.EntitySelectorConfig(domain=["person", "device_tracker"]))})


def _opzioni(o):
    """Telefono e soglie degli avvisi."""
    u = {"vento_casa": ("km/h", 30, 150), "vento_fuori": ("km/h", 20, 150), "temporale": ("%", 10, 100)}
    n = {vol.Required(k, default=o.get(k, d)): selector.NumberSelector(selector.NumberSelectorConfig(min=u[k][1], max=u[k][2], step=5, unit_of_measurement=u[k][0], mode=selector.NumberSelectorMode.BOX)) for k, d in SOGLIE.items()}
    return _schema(o.get(CONF_TELEFONO)).extend(n)


class Flusso(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input=None):
        if user_input is not None:
            return self.async_create_entry(title="Casa Meteo", data={}, options=user_input)
        return self.async_show_form(step_id="user", data_schema=_schema())

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return Opzioni()


class Opzioni(OptionsFlow):
    async def async_step_init(self, user_input=None):
        if user_input is not None:
            return self.async_create_entry(data=user_input)
        return self.async_show_form(step_id="init", data_schema=_opzioni(self.config_entry.options))
