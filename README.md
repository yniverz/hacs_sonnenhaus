# Sonnenhaus for Home Assistant

Connects Home Assistant with Sonnenhaus, a page of its own for a house with solar power and a battery. (Sonnenhaus itself isn't public.)

- **Sensors:** solar, house, grid, battery, inverter and backup power, power of each string, battery level, stored energy, energy counters for the energy dashboard, and what is being steered.
- **Power cut:** on while the grid is down and the inverter supplies the house on its own. Without an answer from the inverter it is unknown, not off.
- **Card:** the 3D house with live flows, like on the page of Sonnenhaus.
- **Values for automations:** Sonnenhaus names the values its automations need, such as the power of a wallbox. Here you pick an entity for each.
  Changes are passed on at once. kW and other units of power are converted. If an entity becomes unavailable, the automation pauses.
- **Consumers:** what you place in the 3D house of Sonnenhaus, such as a wallbox, shows up here as a field of its own: pick the sensor with its power, and the house shows it.
- **Switches:** one for each automation that was released for Home Assistant in Sonnenhaus.

Home Assistant can't change settings or limits of the inverter. If it is silent for 5 minutes, everything it switched on counts as off.

## Install

1. HACS → menu → Custom repositories → add this repository as an integration, download it, restart Home Assistant.
2. In Sonnenhaus (0.6 or newer): Automation → Connect Home Assistant. It shows an address and an access key.
3. In Home Assistant: Settings → Devices & services → Add integration → Sonnenhaus.

Positive grid power is bought, negative is sold. Positive battery power charges the battery. Positive inverter power is delivered to the house.

Inverter and backup power, strings, stored energy and the power cut need Sonnenhaus 0.8 or newer. Backup power is what the inverter's backup output delivers in a power cut;
it only appears if Sonnenhaus can read it from the inverter.

## The 3D house on a dashboard

Needs Sonnenhaus 0.10 or newer with a house file. After an update of this integration, restart Home Assistant and reload the page once.
Edit a dashboard, add a card, search for "Sonnenhaus". Nothing has to be set.

For a page of its own, make a view of the type "Panel (single card)" with only this card; it then fills the screen. Together with others:

```yaml
type: sections
max_columns: 2
sections:
  - type: grid
    column_span: 2
    cards:
      - type: custom:sonnenhaus-card
  - type: grid
    cards:
      - type: energy-distribution
```

| Option | |
|---|---|
| `headline` | `false` hides the text at the top |
| `pictures` | `true` always shows ready-made pictures instead of 3D, for slow tablets |
| `height` | in pixels; without it, it fits the view |
| `entry_id` | only if there are several Sonnenhaus |

Drag to turn, two fingers or Ctrl + wheel to zoom, tap a number for its history. The sun follows the place set in Home Assistant.

Consumers that were placed in Sonnenhaus (0.20 or newer) are in the card, too; tap one for the history of its sensor.

Devices that can't draw the house in 3D show ready-made pictures of it (Sonnenhaus 0.17 or newer). A computer makes them when somebody opens the
page of Sonnenhaus there; until then, such devices show the numbers only. The flows are missing in the pictures.

The house and the code that draws it come from your Sonnenhaus, through Home Assistant, and only for people who are signed in there. That also
means: that code runs in your Home Assistant page, so connect only a Sonnenhaus you trust. This repository contains no house.

## Tests

`pip install -r requirements_test.txt`, then `pytest`. `SONNENHAUS_BIN=/path/to/sonnenhaus pytest` also runs everything against the real program in demo mode.

## New version

Raise `version` in `custom_components/sonnenhaus/manifest.json`, commit, then push the commit and a tag with the same number:

```bash
git tag v1.2.3 && git push origin main v1.2.3
```

GitHub makes the release from it, with the commits since the last version as notes. If tag and version differ, there is no release.
