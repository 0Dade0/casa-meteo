# Casa Meteo

Integrazione per Home Assistant: incrocia 12 modelli meteo e segue la pioggia sul radar italiano.

- `weather.casa_meteo`: previsione oraria e giornaliera che pesa ECMWF, ECMWF AI, ICON, ICON-EU, ICON-D2, ICON-2I, AROME HD, AROME Francia, ARPEGE, ALADIN, GFS e Met Office.
- `binary_sensor.casa_meteo_pioggia_in_arrivo_casa` e `..._telefono`: accesi quando il radar vede pioggia in arrivo entro 45 minuti.
- `sensor.casa_meteo_radar_casa` e `..._telefono`: la situazione in una frase.
- `binary_sensor.casa_meteo_vento_forte_telefono`, `..._temporale_previsto_telefono`, `..._temporale_in_arrivo_telefono`, `..._grandine_telefono`: allerte dove si trova il telefono. Restano accese per tutto l'evento, così avvisano una volta sola. Soglie di vento e temporali: Impostazioni → Dispositivi e servizi → Casa Meteo → Configura.

Installazione: HACS → menu ⋮ → Archivi digitali personalizzati → questo indirizzo, tipo Integrazione. Poi Impostazioni → Dispositivi e servizi → Aggiungi integrazione → Casa Meteo.

Il radar si legge ogni 5 minuti se c'è pioggia entro 120 km, altrimenti ogni 15.

Dati: [Open-Meteo.com](https://open-meteo.com/) (CC BY 4.0) e Radar-DPC, Dipartimento della Protezione Civile (CC BY-SA 4.0). Previsioni indicative: per le allerte valgono i bollettini ufficiali.
