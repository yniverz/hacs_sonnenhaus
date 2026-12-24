# Sonnenhaus for Home Assistant

Connects Home Assistant with Sonnenhaus, a page of its own for a house with solar power and a battery. (Sonnenhaus itself isn't public.)

- **Sensors:** solar, house, grid, battery, inverter and backup power, power of each string, battery level, stored energy, energy counters for the energy dashboard, and what is being steered.
- **Power cut:** on while the grid is down and the inverter supplies the house on its own. Without an answer from the inverter it is unknown, not off.
- **Values for automations:** Sonnenhaus names the values its automations need, such as the power of a wallbox. Here you pick an entity for each.
  Changes are passed on at once. kW and other units of power are converted. If an entity becomes unavailable, the automation pauses.
- **Switches:** one for each automation that was released for Home Assistant in Sonnenhaus.

Home Assistant can't change settings or limits of the inverter. If it is silent for 5 minutes, everything it switched on counts as off.

## Install

1. HACS → menu → Custom repositories → add this repository as an integration, download it, restart Home Assistant.
2. In Sonnenhaus (0.6 or newer): Automation → Connect Home Assistant. It shows an address and an access key.
3. In Home Assistant: Settings → Devices & services → Add integration → Sonnenhaus.

Positive grid power is bought, negative is sold. Positive battery power charges the battery. Positive inverter power is delivered to the house.

Inverter and backup power, strings, stored energy and the power cut need Sonnenhaus 0.8 or newer. Backup power is what the inverter's backup output delivers in a power cut;
it only appears if Sonnenhaus can read it from the inverter.

## Tests

`pip install -r requirements_test.txt`, then `pytest`. `SONNENHAUS_BIN=/path/to/sonnenhaus pytest` also runs everything against the real program in demo mode.
