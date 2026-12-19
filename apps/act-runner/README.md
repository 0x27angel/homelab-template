# Act Runner

Forgejo Actions runner executing the docmom document gate and test suite on push.

- **Profile:** `act-runner`
- **Category:** infrastructure
- **Status:** active

## Run

From the repository root:

```sh
cp apps/act-runner/.env.example apps/act-runner/.env
# edit apps/act-runner/.env, then:
docker compose --profile act-runner up -d
```

## Environment

Global settings come from the repository root `.env`. This app's own file is `apps/act-runner/.env`.

| Variable | Default / notes |
| --- | --- |
| `GITEA_RUNNER_REGISTRATION_TOKEN` | secret — generate a value |
