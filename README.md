![GitHub Banner](./docs/banner.png)

# Notch8

**A self-hosted compute platform. Run any job, on any machine, on demand.**

Notch8 is a small cloud for a homelab. A central control plane accepts jobs, decides which machine should run each one, and tracks it from start to finish. Workers on GPU servers, mini PCs, and even phones pull work from the API, run it, and report back.

> One platform. Different machines. Shared compute.

---

## Status

Notch8 is early and under active development. It was split out of [Scribbles](https://github.com/nritter26/scribbles), and the job and worker core it inherited is working and tested. The parts that make it general-purpose are still being built.

| Area | Status |
|---|---|
| Job lifecycle, retries, cancellation | Working (inherited) |
| Pull-worker protocol and scheduling | Working (inherited) |
| Kubernetes push execution | Working (inherited), being generalized |
| Artifact storage (S3-compatible) | Working (inherited) |
| Generic container jobs | In progress |
| On-demand services (start on request, stop when idle) | Planned |
| Go gateway | Planned |
| Go worker agent | Planned |

---

## How it works

```text
                    +-------------------+
   You / apps ----> |   Notch8 API      |  FastAPI
                    |   (control plane) |
                    +---------+---------+
                              |
                         PostgreSQL
                  jobs, workers, metrics, artifacts
                              |
            +-----------------+-----------------+
            |                                   |
     Pull workers                      Kubernetes dispatcher
  (HTTP, outbound only)                 creates K8s Jobs
            |                                   |
     CPU / GPU / edge                    Cluster nodes
```

The API owns scheduling and the job lifecycle. Execution is separate, so there are two ways to run a job:

- **Pull workers:** a worker registers itself, advertises what it can do, and polls for compatible jobs. Workers only need outbound access to the API, so they can run behind NAT, on a laptop, or on an Android phone under Termux.
- **Kubernetes push:** the controller claims queued jobs and submits them as Kubernetes Jobs, then reconciles their state.

Both paths share one PostgreSQL-backed lifecycle.

---

## Job lifecycle

```text
QUEUED -> RUNNING -> SUCCEEDED
   ^         |
   |         v
   +----- FAILED (retry if attempts remain)

Kubernetes jobs pass through SUBMITTING before RUNNING.
CANCELLED is terminal and never retried.
```

States: `QUEUED`, `SUBMITTING`, `RUNNING`, `SUCCEEDED`, `FAILED`, `CANCELLED`.

Failed jobs retry with exponential backoff until `max_attempts` is reached:

```text
delay = min(30 * 2^(attempt - 1), 600) seconds
```

---

## Scheduling

Workers advertise their capabilities when they register, and a job is only handed to a worker that satisfies its requirements.

| Capability or requirement | Meaning |
|---|---|
| Job types | Workloads the worker can run |
| Accelerator | `cpu` or `cuda` |
| Platform / architecture | For example `linux` / `x86_64` or `aarch64` |
| Memory | Total RAM and currently available RAM (`min_memory_mb`) |
| GPU VRAM | Available VRAM (`min_vram_mb`) |
| Concurrency | `max_concurrent_jobs` per worker |

What the scheduler guarantees:

- Atomic claiming with `FOR UPDATE SKIP LOCKED`, so two workers never get the same job
- Claims from the same worker are serialized, protecting concurrency limits and resource reservations
- RAM and VRAM admission that counts jobs assigned since the worker's last resource report
- FIFO ordering, with round-robin rotation across a worker's supported job types
- A reaper that requeues jobs held by workers that stopped sending heartbeats

Admission checks are estimates based on reported resources and declared job requirements. They are not hard runtime limits.

---

## Worker protocol

Workers authenticate with a bearer token (`WORKER_TOKEN`).

| Method | Endpoint | Purpose |
|---|---|---|
| POST | `/workers/register` | Register and advertise capabilities |
| POST | `/workers/{id}/heartbeat` | Report liveness and free RAM/VRAM |
| POST | `/workers/{id}/claim` | Claim a compatible job (204 if none) |
| GET | `/workers/{id}/jobs/{job}/status` | Check for cancellation or lost ownership |
| POST | `/workers/{id}/jobs/{job}/metrics` | Submit metrics |
| POST | `/workers/{id}/jobs/{job}/complete` | Report success |
| POST | `/workers/{id}/jobs/{job}/fail` | Report failure |
| POST | `/workers/{id}/jobs/{job}/artifacts` | Request a presigned upload URL |
| POST | `/workers/{id}/jobs/{job}/artifacts/{artifact}/complete` | Verify and finalize an upload |
| GET | `/workers`, `/workers/{id}`, `/workers/{id}/jobs` | Inspect workers |
| GET | `/workers/{id}/capacity` | Inspect schedulable capacity |

Artifacts are uploaded straight to S3-compatible storage with a presigned URL. The API then re-reads the object and checks its size and SHA-256 before marking it uploaded.

---

## Project structure

```text
notch8/
├── api/
│   ├── main.py            FastAPI app and background loops
│   ├── database.py        connection pool
│   ├── jobs/              job routes, schemas, repository
│   ├── workers/           worker routes, scheduler SQL, reaper
│   ├── kubernetes/        dispatcher, reconciler, controller
│   └── storage/           S3-compatible artifact storage
├── worker/                pull-worker agent
├── tests/
├── deploy/                docker-compose and deployment files
├── docs/
├── migrate.sh             runs Goose migrations
└── Dockerfile
```

---

## Running locally

**Requirements:** Python 3.14+, [uv](https://docs.astral.sh/uv/), PostgreSQL, and [Goose](https://github.com/pressly/goose) for migrations. Kubernetes access is only needed for the Kubernetes execution path.

**1. Configure the environment** (copy `.env.example` to `.env`):

```env
DATABASE_URL=postgres://user:password@localhost:5432/notch8?sslmode=disable
WORKER_TOKEN=change-me
ENABLE_K8S_CONTROLLER=0
```

`ENABLE_K8S_CONTROLLER=0` turns off the Kubernetes controller so you can run the API and pull workers on their own.

**2. Run the migrations:**

```bash
./migrate.sh
```

**3. Start the API:**

```bash
uv run uvicorn api.main:app --port 8000
```

**4. Start a worker** (in another terminal):

```bash
API_URL=http://localhost:8000 \
WORKER_TOKEN=change-me \
WORKER_ID=laptop-test \
uv run python -m worker.main
```

**5. Check that it registered:**

```bash
curl http://localhost:8000/workers \
  -H "Authorization: Bearer change-me"
```

### Worker settings

| Variable | Purpose |
|---|---|
| `API_URL` | Where the API lives |
| `WORKER_TOKEN` | Shared bearer token |
| `WORKER_ID` | Unique worker name (defaults to the hostname) |
| `MAX_CONCURRENT_JOBS` | Jobs this worker may run at once (1 to 64) |

### Artifact storage (optional)

Set these to enable artifact uploads: `S3_INTERNAL_ENDPOINT_URL`, `S3_PRESIGN_ENDPOINT_URL`, `S3_BUCKET`, `S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY`, and optionally `S3_REGION` and `S3_PRESIGN_TTL_SECONDS`.

---

## Tests

```bash
uv run pytest -q
```

Most tests need a reachable Postgres through `DATABASE_URL`. Each one creates a throwaway schema and drops it afterwards, but use a development database, not one that holds real data.

---

## Roadmap

1. **Generic container jobs.** A job is an image, a command, environment variables, and resource requirements, so any workload can run on the platform.
2. **On-demand services.** Register a service with its stack, port, health check, and idle timeout. It starts when a request arrives and stops after it goes idle.
3. **Go gateway.** A reverse proxy that holds a request while a service cold-starts, forwards it once the service is healthy, and tracks idle time.
4. **Per-worker credentials.** Replace the shared token with individual tokens that can be revoked.
5. **Go worker agent.** A single static binary for low-memory and ARM devices.
6. **Docker worker runtime.** Run jobs in containers on servers, while constrained devices keep the plain subprocess runtime.

A planned job shape (not implemented yet):

```json
{
  "image": "ghcr.io/example/resize:latest",
  "command": ["python", "resize.py", "--width", "512"],
  "env": { "INPUT": "s3://bucket/photos" },
  "requirements": { "accelerator": "cpu", "min_memory_mb": 512 }
}
```

---

## Design principles

1. **The control plane is independent of execution.** Kubernetes is one backend, not the platform.
2. **Workers are heterogeneous.** Different operating systems, architectures, and hardware can all take part.
3. **Reliability first.** Worker crashes, lost connections, and duplicate claims are handled by the platform.
4. **Jobs are generic.** Training, inference, builds, and batch work are all just jobs.
5. **Build the infrastructure.** Scheduling, coordination, and resource management are the point of the project.

---

## License

Copyright 2026 Mallard. Licensed under the Apache License, Version 2.0. See [LICENSE](LICENSE).
