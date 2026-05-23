# Micro Agents as Microservices

A production-grade, cloud-native AI agent platform where each agent is an independently deployable microservice. Agents communicate via gRPC and Kafka, share tools through a central registry, and are orchestrated by a DAG-aware planner.

## Architecture

```
                          ┌─────────────────────────────────────────────────────┐
                          │                  CLIENTS / API GATEWAY               │
                          └──────────────────────┬──────────────────────────────┘
                                                 │ HTTP
                          ┌──────────────────────▼──────────────────────────────┐
                          │                  ORCHESTRATOR :9000                  │
                          │   Planner ─► DAG ─► Supervisor ─► Synthesizer       │
                          └────┬──────────────┬────────────────┬────────────────┘
                               │ gRPC/HTTP    │ gRPC/HTTP      │ gRPC/HTTP
              ┌────────────────▼──┐   ┌───────▼────────┐  ┌───▼────────────┐
              │ AGENT-SEARCH :8001│   │ AGENT-SUM :8002 │  │ AGENT-CODE:8003│
              │  plan-act-observe │   │  plan-act-obs   │  │  plan-act-obs  │
              └────────┬──────────┘   └────────┬────────┘  └───────┬────────┘
                       │                       │                    │
              ┌────────▼───────────────────────▼────────────────────▼────────┐
              │                      TOOL REGISTRY :8000                      │
              │          ACL  ·  Rate Limiter  ·  Schema Validator            │
              └────────┬──────────────────────────────────────────────────────┘
                       │ invoke
          ┌────────────▼────────────┐   ┌────────────────────────────────────┐
          │  TOOL-WEB-SEARCH :8100  │   │       TOOL-CODE-EXEC :8101          │
          └─────────────────────────┘   └────────────────────────────────────┘

  ┌─────────┐  ┌─────────┐  ┌──────────────────────┐  ┌──────────────────────┐
  │  Redis  │  │ Qdrant  │  │  Kafka (KRaft)        │  │  Prometheus + OTel   │
  │  :6379  │  │  :6333  │  │  :9092               │  │  :9090 / :4317       │
  └─────────┘  └─────────┘  └──────────────────────┘  └──────────────────────┘
```

## Prerequisites

- Python 3.12+
- Docker & Docker Compose v2
- `kubectl` + a running Kubernetes cluster (for k8s deploy)
- `grpcio-tools` (`pip install grpcio-tools`)
- `helm` (optional, for cert-manager / ingress)

## Quick Start (Local)

```bash
# 1. Clone
git clone https://github.com/your-org/micro-agents-microservices
cd micro-agents-microservices

# 2. Bootstrap infrastructure and install shared package
chmod +x scripts/bootstrap.sh
./scripts/bootstrap.sh

# 3. Start all services
docker-compose up --build

# 4. Seed the tool registry (separate terminal)
python scripts/seed_tool_registry.py
```

### Send a test request

```bash
curl -X POST http://localhost:9000/run \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $(python -c "from shared.auth import generate_service_token; print(generate_service_token('test', open('.dev_key').read()))")" \
  -d '{"prompt": "Research the latest advances in quantum computing and summarize findings"}'
```

## Running Tests

```bash
# Per-service tests
cd agents/agent-search && pytest tests/ -v --cov=agent_search --cov-report=term-missing

# All services
for svc in shared tool-registry agents/agent-search agents/agent-summarize agents/agent-code orchestrator; do
  echo "=== Testing $svc ==="
  (cd $svc && pip install -e ".[test]" -q && pytest tests/ -q)
done
```

## Compile gRPC Proto

```bash
chmod +x scripts/generate_proto.sh
./scripts/generate_proto.sh
```

## Kubernetes Deployment

```bash
# 1. Set up namespace and RBAC
kubectl apply -f infra/k8s/namespace.yaml
kubectl apply -f infra/k8s/rbac.yaml

# 2. Apply ConfigMap (edit values first)
kubectl apply -f infra/k8s/configmap.yaml

# 3. Create secrets (replace with real values)
kubectl create secret generic agent-secrets \
  --from-literal=OPENAI_API_KEY=sk-... \
  --from-literal=JWT_PRIVATE_KEY="$(cat private.pem)" \
  --from-literal=JWT_PUBLIC_KEY="$(cat public.pem)" \
  -n agents

# 4. Deploy tool registry
kubectl apply -f tool-registry/k8s/

# 5. Deploy tools
kubectl apply -f tools/tool-web-search/k8s/ 2>/dev/null || true
kubectl apply -f tools/tool-code-exec/k8s/ 2>/dev/null || true

# 6. Deploy agents
kubectl apply -f agents/agent-search/k8s/
kubectl apply -f agents/agent-summarize/k8s/
kubectl apply -f agents/agent-code/k8s/

# 7. Deploy orchestrator
kubectl apply -f orchestrator/k8s/

# 8. Verify rollouts
kubectl rollout status deployment/orchestrator -n agents
kubectl rollout status deployment/agent-search -n agents
```

## Environment Variables

| Variable | Service | Default | Description |
|---|---|---|---|
| `OPENAI_API_KEY` | all agents | — | OpenAI API key |
| `OPENAI_MODEL` | all agents | `gpt-4o` | Primary LLM model |
| `FALLBACK_MODELS` | all agents | `gpt-4o-mini` | Comma-separated fallback models |
| `REDIS_URL` | all | `redis://localhost:6379` | Redis connection URL |
| `QDRANT_URL` | all | `http://localhost:6333` | Qdrant vector DB URL |
| `KAFKA_BROKERS` | all | `localhost:9092` | Kafka broker addresses |
| `TOOL_REGISTRY_URL` | all agents | `http://localhost:8000` | Tool registry base URL |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | all | `http://localhost:4317` | OpenTelemetry collector endpoint |
| `JWT_PUBLIC_KEY` | all | — | RS256 public key for JWT verification |
| `JWT_PRIVATE_KEY` | auth/scripts | — | RS256 private key for JWT signing |
| `ALLOWED_CALLERS` | all | `orchestrator,test` | Comma-separated allowed JWT subjects |
| `TOOL_ACL_CONFIG` | tool-registry | see acl.py | JSON ACL config |
| `SLACK_WEBHOOK_URL` | orchestrator | — | Slack webhook for DLQ alerts |
| `DATABASE_URL` | tool-registry, orchestrator | `postgresql+asyncpg://...` | Postgres connection |
| `LOG_LEVEL` | all | `INFO` | Logging level |

## Contributing

1. Fork and create a feature branch: `git checkout -b feat/my-feature`
2. Run linting: `ruff check . && ruff format .`
3. Run tests: `pytest` in the relevant service directory
4. Submit a PR — CI runs lint, test, security scan, and proto check automatically
5. Squash merge after approval
