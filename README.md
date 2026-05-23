# Micro Agents as Microservices

A production-grade, cloud-native AI agent platform where each agent is an independently deployable microservice. Agents communicate via HTTP/gRPC and Kafka, share tools through a central registry, and are orchestrated by a DAG-aware planner with plan-act-observe loops.

## Architecture

```
                        ┌──────────────────────────────────────────────────┐
                        │               CLIENTS / API GATEWAY               │
                        └─────────────────────┬────────────────────────────┘
                                              │ HTTP
                        ┌─────────────────────▼────────────────────────────┐
                        │              ORCHESTRATOR  :9000                  │
                        │   Planner ─► DAG ─► Supervisor ─► Synthesizer    │
                        └───┬──────────────┬─────────────────┬─────────────┘
                            │              │                 │
           ┌────────────────▼──┐  ┌────────▼────────┐  ┌───▼────────────┐
           │ AGENT-SEARCH :8001│  │ AGENT-SUM  :8002│  │ AGENT-CODE:8003│
           │  plan-act-observe │  │ plan-act-observe│  │ plan-act-observe│
           └────────┬──────────┘  └────────┬────────┘  └───────┬────────┘
                    │                      │                    │
           ┌────────▼──────────────────────▼────────────────────▼────────┐
           │                    TOOL REGISTRY  :8000                      │
           │           ACL  ·  Rate Limiter  ·  Schema Validator          │
           └────────┬──────────────────────────────────────────────────────┘
                    │ invoke
       ┌────────────▼──────────────┐   ┌────────────────────────────────┐
       │  TOOL-WEB-SEARCH  :8100   │   │     TOOL-CODE-EXEC  :8101      │
       └───────────────────────────┘   └────────────────────────────────┘

  ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌──────────────┐ ┌────────────────────┐
  │ Postgres │ │  Redis   │ │  Qdrant  │ │    Kafka     │ │ Prometheus · Jaeger│
  │  :5432   │ │  :6379   │ │  :6333   │ │    :9092     │ │  :9090  ·  :16686  │
  └──────────┘ └──────────┘ └──────────┘ └──────────────┘ └────────────────────┘
```

## Services

| Service | Port | Description |
|---|---|---|
| Orchestrator | 9000 | DAG-aware multi-agent planner and synthesizer |
| Agent Search | 8001 | Search-focused agent with plan-act-observe loop |
| Agent Summarize | 8002 | Summarization agent |
| Agent Code | 8003 | Code generation and execution agent |
| Tool Registry | 8000 | Central tool registry with ACL and rate limiting |
| Tool Web Search | 8100 | DuckDuckGo web search tool |
| Tool Code Exec | 8101 | Sandboxed code execution tool |
| Prometheus | 9090 | Metrics — `http://localhost:9090` |
| Jaeger UI | 16686 | Distributed traces — `http://localhost:16686` |
| Qdrant Dashboard | 6333 | Vector DB — `http://localhost:6333/dashboard` |

## Prerequisites

- **Docker** with Compose v2 (`docker compose version`)
- **Python 3.12+** (for local scripts and proto compilation)
- **OpenAI API key**

Optional for Kubernetes deploy:
- `kubectl` + a running cluster
- `helm`

## Quick Start

```bash
# 1. Clone
git clone https://github.com/mkkotcherla/micro-agents-microservices.git
cd micro-agents-microservices

# 2. Configure environment
cp .env.example .env
#    Open .env and set OPENAI_API_KEY=sk-...

# 3. Start all services (infra + app)
docker compose up --build

# 4. (Optional) Seed the tool registry
python scripts/seed_tool_registry.py
```

### Or use the bootstrap script (sets up infra + installs local dev deps)

```bash
chmod +x scripts/bootstrap.sh
./scripts/bootstrap.sh

# Then bring up the full stack
docker compose up --build
```

### Send a test request

```bash
curl -X POST http://localhost:9000/run \
  -H "Content-Type: application/json" \
  -d '{"prompt": "Research the latest advances in quantum computing and summarize findings"}'
```

## Environment Variables

Copy [`.env.example`](.env.example) to `.env` and fill in the values.

| Variable | Required | Default | Description |
|---|---|---|---|
| `OPENAI_API_KEY` | **Yes** | — | OpenAI API key for all agent LLM calls |
| `JWT_PUBLIC_KEY` | No | — | RS256 public key for JWT verification; leave blank to disable auth |
| `REDIS_URL` | No | `redis://localhost:6379` | Redis connection URL |
| `QDRANT_URL` | No | `http://localhost:6333` | Qdrant vector DB URL |
| `KAFKA_BROKERS` | No | `localhost:9092` | Kafka broker address(es) |
| `TOOL_REGISTRY_URL` | No | `http://localhost:8000` | Tool registry base URL |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | No | `http://localhost:4317` | OpenTelemetry collector gRPC endpoint |
| `DATABASE_URL` | No | `postgresql+asyncpg://postgres:postgres@localhost:5432/agents` | Postgres connection |
| `LOG_LEVEL` | No | `INFO` | Logging verbosity |

## Infrastructure

All infrastructure runs via Docker Compose using locally pinned image versions — no internet access required after initial pull.

| Service | Image | Port |
|---|---|---|
| PostgreSQL | `postgres:16-alpine` | 5432 |
| Redis | `redis:7-alpine` | 6379 |
| Qdrant | `qdrant/qdrant:v1.12.1` | 6333 / 6334 |
| Kafka | `confluentinc/cp-kafka:7.7.1` | 9092 |
| ZooKeeper | `confluentinc/cp-zookeeper:7.7.1` | — |
| Jaeger (OTLP + UI) | `jaegertracing/all-in-one:1.63.0` | 4317 / 4318 / 16686 |
| Prometheus | `prom/prometheus:v2.55.1` | 9090 |

## Repository Structure

```
micro-agents-microservices/
├── shared/                  # Shared library (auth, telemetry, circuit-breaker, …)
├── tool-registry/           # Central tool registry service
├── tools/
│   ├── tool-web-search/     # DuckDuckGo search tool
│   └── tool-code-exec/      # Sandboxed code execution tool
├── agents/
│   ├── agent-search/        # Search agent
│   ├── agent-summarize/     # Summarization agent
│   └── agent-code/          # Code agent
├── orchestrator/            # DAG orchestrator
├── infra/
│   ├── postgres/            # Database init SQL
│   ├── prometheus/          # Prometheus config and alert rules
│   └── otel/                # OpenTelemetry collector config (reference)
├── proto/                   # gRPC proto definitions
├── scripts/
│   ├── bootstrap.sh         # Dev environment bootstrap
│   ├── generate_proto.sh    # Compile proto stubs
│   └── seed_tool_registry.py
├── docker-compose.yml
├── .env.example             # Environment variable template
└── pyproject.toml           # Root dev tooling config (ruff, pytest)
```

## Build System

Each service uses a two-stage Docker build:

1. **Builder** — wheels the `shared` library locally so `pip` can resolve it without a registry, then installs all dependencies to a prefix directory.
2. **Runtime** — copies only the installed prefix into a clean `python:3.12-slim` image. No source files or build tools are included.

All Dockerfiles use `context: .` (project root) so the `shared/` library is accessible during every service build.

## Running Tests

```bash
# Single service
cd agents/agent-search
pip install -e ".[test]" -q
pytest tests/ -v --cov=agent_search

# All services
for svc in shared tool-registry agents/agent-search agents/agent-summarize agents/agent-code orchestrator; do
  echo "=== $svc ==="
  (cd "$svc" && pip install -e ".[test]" -q && pytest tests/ -q)
done
```

## Lint and Format

```bash
pip install ruff
ruff check .
ruff format .
```

## Compile gRPC Proto Stubs

```bash
chmod +x scripts/generate_proto.sh
./scripts/generate_proto.sh
```

## Kubernetes Deployment

```bash
# 1. Namespace and RBAC
kubectl apply -f infra/k8s/namespace.yaml
kubectl apply -f infra/k8s/rbac.yaml

# 2. ConfigMap
kubectl apply -f infra/k8s/configmap.yaml

# 3. Secrets
kubectl create secret generic agent-secrets \
  --from-literal=OPENAI_API_KEY=sk-... \
  --from-literal=JWT_PUBLIC_KEY="$(cat public.pem)" \
  -n agents

# 4. Deploy services
kubectl apply -f tool-registry/k8s/
kubectl apply -f tools/tool-web-search/k8s/
kubectl apply -f tools/tool-code-exec/k8s/
kubectl apply -f agents/agent-search/k8s/
kubectl apply -f agents/agent-summarize/k8s/
kubectl apply -f agents/agent-code/k8s/
kubectl apply -f orchestrator/k8s/

# 5. Verify
kubectl rollout status deployment/orchestrator -n agents
```

## Contributing

1. Fork and create a feature branch: `git checkout -b feat/my-feature`
2. Make changes and run lint: `ruff check . && ruff format .`
3. Run tests in the affected service directory: `pytest tests/ -v`
4. Open a pull request — CI runs lint, tests, and a security scan automatically
5. Squash merge after approval

## License

MIT
