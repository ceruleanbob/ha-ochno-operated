# Ochno Operated for Home Assistant

A custom Home Assistant integration for [Ochno](https://ochno.com) hubs managed in
**Ochno Operated**, such as the O-PH-4 four-port USB-C charging hub.

> This is an unofficial, community integration. It is not made, endorsed or
> supported by Ochno.

Ochno hubs have no local API: everything goes through Ochno's cloud. This
integration uses Ochno's official OAuth2 API, so Home Assistant never sees your
Ochno password and renews its own access.

## What you get

For each hub in your Ochno account, a device with:

| Entity | Notes |
|---|---|
| Online | Whether Ochno can see the hub |
| Port *N* connected | Something is plugged into the port |
| Port *N* power | Measured power, W |
| Port *N* voltage | Measured voltage, V |
| Port *N* current | Measured current, A |
| Port *N* allocated power | Power the hub has set aside for the port, W |
| Port *N* charging mode | e.g. SPR, EPR, PPS (diagnostic) |
| Over-temperature protection | e.g. `normal` (diagnostic) |
| Port *N* (switch) | Turns the port on or off (Ochno's "Enabled ports") |
| Power reporting interval | How often the hub reports power to Ochno, 60–3600 s (configuration) |

The power sensor also has the voltage, current and power the plugged-in device
requested, as attributes.

### How up to date it is

The integration asks Ochno every 60 seconds, so plugging in, unplugging and
going offline show within about a minute. Power, voltage and current are only
as fresh as the hub's last report to Ochno, which by default is every
**10 minutes**. Set **Power reporting interval** to 60 seconds for readings
that are at most about two minutes old.

## Installation

### Marketplace (HACS)

1. In Home Assistant, open the **Marketplace** (HACS), open the menu and choose
   **Custom repositories**.
2. Add `https://github.com/ceruleanbob/ha-ochno-operated` with the type **Integration**.
3. Find **Ochno Operated**, download it, and restart Home Assistant.

### Manually

Copy `custom_components/ochno` into your Home Assistant `config/custom_components`
folder and restart Home Assistant.

## Setup

1. In **Ochno Operated**, go to **Account → Integrations → Custom Integrations →
   Create** and enter:
   - Redirect URI: `https://my.home-assistant.io/redirect/oauth`
   - Scopes: `sub`, `email`, `hubs:read`, `hubs:write`

   Save it, then open it to see its **client ID** and **client secret**.
2. In Home Assistant, go to **Settings → Devices & services → Add integration**
   and choose **Ochno Operated**.
3. Enter a name, the client ID and the client secret. If the form keeps saying
   *Required* although the fields are filled in, clear them and paste the values
   again: browser autofill is not always picked up.
4. Sign in to Ochno and approve access. If my.home-assistant.io asks for your
   Home Assistant address, give your local one (for example
   `http://homeassistant.local:8123`).

## Notes

- The port switches send the hub's whole configuration back to Ochno with only
  that port changed, so other settings are kept.
- If the Ochno sign-in expires, Home Assistant asks you to sign in again under
  **Settings → Devices & services**.
- Ochno's API is described in its
  [Swagger documentation](https://operated.ochno.com/doc/swagger/).

## Licence

MIT, see [LICENSE](LICENSE).
