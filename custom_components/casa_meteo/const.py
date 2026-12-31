"""Costanti di Casa Meteo."""

DOMAIN = "casa_meteo"
CONF_TELEFONO = "telefono"
CONF_VENTO_CASA, CONF_VENTO_FUORI, CONF_TEMPORALE = "vento_casa", "vento_fuori", "temporale"
SOGLIE = {CONF_VENTO_CASA: 70, CONF_VENTO_FUORI: 50, CONF_TEMPORALE: 40}
AGENTE = {"User-Agent": "casa-meteo/1.1"}
FONTI = "Open-Meteo.com (DWD, Météo-France, ECMWF, NOAA, ItaliaMeteo-ARPAE, CHMI, Met Office) e Radar-DPC, Dipartimento della Protezione Civile (CC BY-SA 4.0)"
