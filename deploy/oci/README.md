# The backend on Oracle Cloud

Since 2 Jan 2027 the backend runs on the Oracle Cloud server `free-a1` (Osaka, Ampere A1,
2 cores, 12 GB, Ubuntu 24.04, k3s), moved from the Google VM (`deploy/vm/`). The server runs
other sites too, so everything of ours stays in two places:

| | |
|---|---|
| Kubernetes | namespace `dws-manager`: deployments `app` and `tunnel` (`dws-manager.yaml`) |
| PostgreSQL 16, on the host | database and role `dws_manager`, open to pods only (`pg_hba.conf`, last line) |
| Secrets, made by hand | `dws-manager-secrets` (the app's settings), `tunnel-credentials`, `ghcr-pull` (reads the image) |

The tunnel is the one the VM had (`dws-manager-gcp`), so `dws-api.xronocore.qzz.io` needed no
DNS change. It must run in one place only.

**One app pod, ever.** Never scale `app` past 1, and never start the Google VM's app or tunnel
while this one runs: two gateway sessions post every announcement twice.

The server is arm64, so the image must be too; the workflow builds it that way.

## Deploying a new image

A push to `main` that touches `backend/` builds `ghcr.io/dws-manager-bot/dws-manager-bot:latest`
and restarts nothing. When the build is done, on the server:

```bash
sudo k3s kubectl -n dws-manager rollout restart deploy/app
sudo k3s kubectl -n dws-manager rollout status deploy/app
```

The bot is offline for the few seconds between the old pod and the new one.

## Everyday commands, on the server

```bash
K="sudo k3s kubectl -n dws-manager"
$K get pods
$K logs deploy/app -f
$K rollout restart deploy/app          # also what re-reads a changed secret
$K edit secret dws-manager-secrets     # values are base64
cd /tmp && sudo -u postgres psql -d dws_manager
cd /tmp && sudo -u postgres pg_dump -Fc --no-owner dws_manager > ~/dws_manager.dump
```

Run a script inside the app container: `$K exec -i deploy/app -- python - < script.py`

## Going back to Google

Only with fresh data: whatever was written here since the move is not on the VM.

1. Here: `$K scale deploy/app deploy/tunnel --replicas=0`, then `pg_dump` as above.
2. On the VM: restore the dump into `db`, then `sudo docker compose start app tunnel`.
