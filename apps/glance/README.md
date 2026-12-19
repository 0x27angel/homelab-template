# Glance

Self-hosted content and system dashboard.

- **Profile:** `glance`
- **Category:** dashboard
- **Status:** active

## Run

From the repository root:

```sh
cp apps/glance/.env.example apps/glance/.env
# edit apps/glance/.env, then:
docker compose --profile glance up -d
```

## Routing

- `GLANCE_HOSTNAME` — public hostname (default `glance.<DOMAIN>`), served through GoDoxy.

## Environment

Global settings come from the repository root `.env`. This app's own file is `apps/glance/.env`.

| Variable | Default / notes |
| --- | --- |
| `GLANCE_HOSTNAME` | `glance.<DOMAIN>` |
| `AISSTREAM_API_KEY` | secret — generate a value |
| `AISSTREAM_BOX_DEG` |  |
| `AISSTREAM_TTL_S` |  |
| `ALONGSIDE_SOG_MAX` |  |
| `DPWORLD_CACHE_H` |  |
| `DRAUGHT_TREND_M` |  |
| `ENRICH_CACHE_S` |  |
| `ENRICH_DAILY_LIMIT` |  |
| `ENRICH_ETA` |  |
| `EXTRA_VESSELS` |  |
| `FEEDS` |  |
| `GRACE_MOORED_H` |  |
| `GRACE_UNDERWAY_H` |  |
| `HISTORY_DAYS` |  |
| `LANGUAGE` |  |
| `LAT` |  |
| `LON` |  |
| `MASTODON_URL` |  |
| `MAX_DISTANCE_KM` |  |
| `MIN_ALT_FT` |  |
| `MIN_ELEVATION_DEG` |  |
| `MY_LAT_MAX` |  |
| `MY_LAT_MIN` |  |
| `MY_LON_MAX` |  |
| `MY_LON_MIN` |  |
| `OBS_ALT_M` |  |
| `OBS_LAT` |  |
| `OBS_LON` |  |
| `OPEN_SKY_BACKOFF` |  |
| `OPEN_SKY_BBOX` |  |
| `OPEN_SKY_RESERVE` |  |
| `OPEN_SKY_SOFT` |  |
| `PERIOD` |  |
| `POLL_INTERVAL_S` |  |
| `QUERY_RADIUS_M` |  |
| `QUERY_RADIUS_NM` |  |
| `QUERY_WINDOW_H` |  |
| `QUOTA_THROTTLE_AT` |  |
| `QUOTA_THROTTLE_S` |  |
| `REDDIT_CLIENT_ID` |  |
| `REDDIT_CLIENT_SECRET` | secret — generate a value |
| `ROUTES_CACHE_S` |  |
| `SHOW_HARBOUR_CRAFT` |  |
| `STALE_MIN` |  |
| `STATES_CACHE_S` |  |
| `SUBREDDITS` |  |
| `TRANSLINK_API_KEY` | secret — generate a value |
| `VESSELAPI_API_KEY` | secret — generate a value |
| `VESSELAPI_RESERVE` |  |
| `WAQI_TOKEN` | secret — generate a value |
| `WATCHLIST_H` |  |
| `WINDOW_BEARING_2_MAX` |  |
| `WINDOW_BEARING_2_MIN` |  |
| `WINDOW_BEARING_MAX` |  |
| `WINDOW_BEARING_MIN` |  |
| `BERTHS_JSON` | optional JSON list of berth objects for ship-helper; empty disables berth tagging |
| `DPWORLD_URL` | optional port-schedule URL for ship-helper; empty disables schedule scraping |
| `LOCAL_DEST_RX` | optional destination-name regex for ship-helper |
| `ROUTE_SHORT_NAME` | required for bus-helper (transit route short name) |
| `SEED_MMSIS` | optional comma-separated MMSIs to always track |
| `STOP_POLES` | required for bus-helper (comma-separated stop pole codes) |
