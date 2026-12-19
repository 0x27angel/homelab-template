# Zigbee2MQTT

Zigbee coordinator/bridge.

- **Profile:** `zigbee2mqtt`
- **Category:** smart-home
- **Status:** active

## Run

From the repository root:

```sh
cp apps/zigbee2mqtt/.env.example apps/zigbee2mqtt/.env
# edit apps/zigbee2mqtt/.env, then:
docker compose --profile zigbee2mqtt up -d
```

## Routing

- `ZIGBEE2MQTT_HOSTNAME` — public hostname (default `z2m.<DOMAIN>`), served through GoDoxy.

## Environment

Global settings come from the repository root `.env`. This app's own file is `apps/zigbee2mqtt/.env`.

| Variable | Default / notes |
| --- | --- |
| `ZIGBEE2MQTT_HOSTNAME` | `z2m.<DOMAIN>` |
| `ZIGBEE2MQTT_CONFIG_MQTT_PASSWORD` | secret — generate a value |
| `ZIGBEE2MQTT_CONFIG_MQTT_USER` |  |
| `ZIGBEE_DEVICE` |  |

## Ports

Published (loopback): `127.0.0.1:8088:8080`
