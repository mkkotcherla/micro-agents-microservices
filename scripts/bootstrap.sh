#!/usr/bin/env bash
set -euo pipefail

GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
NC='\033[0m'

info()  { echo -e "${GREEN}[bootstrap]${NC} $*"; }
warn()  { echo -e "${YELLOW}[bootstrap]${NC} $*"; }
error() { echo -e "${RED}[bootstrap]${NC} $*" >&2; exit 1; }

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"

# ── 1. Check prerequisites ────────────────────────────────────────────────────
info "Checking prerequisites..."

command -v docker  >/dev/null 2>&1 || error "docker is not installed"
command -v python3 >/dev/null 2>&1 || error "python3 is not installed"
command -v pip     >/dev/null 2>&1 || error "pip is not installed"

PYTHON_VERSION=$(python3 -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')")
if [[ "$PYTHON_VERSION" < "3.12" ]]; then
  error "Python 3.12+ required (got $PYTHON_VERSION)"
fi

if ! python3 -c "import grpc_tools" 2>/dev/null; then
  warn "grpcio-tools not found — installing..."
  pip install grpcio-tools
fi

if ! docker compose version >/dev/null 2>&1; then
  error "Docker Compose v2 is required ('docker compose')"
fi

info "All prerequisites met (Python $PYTHON_VERSION)"

# ── 2. Create .env from .env.example ─────────────────────────────────────────
if [[ ! -f "$REPO_ROOT/.env" ]]; then
  if [[ -f "$REPO_ROOT/.env.example" ]]; then
    cp "$REPO_ROOT/.env.example" "$REPO_ROOT/.env"
    warn ".env created from .env.example — edit it with your real values before continuing"
  else
    info "Creating minimal .env..."
    cat > "$REPO_ROOT/.env" <<'EOF'
OPENAI_API_KEY=sk-replace-me
REDIS_URL=redis://localhost:6379
QDRANT_URL=http://localhost:6333
KAFKA_BROKERS=localhost:9092
TOOL_REGISTRY_URL=http://localhost:8000
OTEL_EXPORTER_OTLP_ENDPOINT=http://localhost:4317
DATABASE_URL=postgresql+asyncpg://postgres:postgres@localhost:5432/agents
LOG_LEVEL=INFO
EOF
    warn ".env created with placeholder values. Set OPENAI_API_KEY before running agents."
  fi
else
  info ".env already exists — skipping"
fi

# ── 3. Start infrastructure containers ───────────────────────────────────────
info "Starting infrastructure services (redis, qdrant, kafka, otel-collector, prometheus)..."
cd "$REPO_ROOT"
docker compose up -d redis qdrant kafka otel-collector prometheus

# ── 4. Wait for services to be healthy ───────────────────────────────────────
info "Waiting for Redis..."
for i in {1..30}; do
  if docker compose exec -T redis redis-cli ping 2>/dev/null | grep -q PONG; then
    break
  fi
  sleep 1
done

info "Waiting for Kafka..."
for i in {1..60}; do
  if docker compose exec -T kafka kafka-topics.sh --list --bootstrap-server localhost:9092 2>/dev/null; then
    break
  fi
  sleep 2
done

info "Waiting for Qdrant..."
for i in {1..30}; do
  if curl -sf http://localhost:6333/healthz >/dev/null 2>&1; then
    break
  fi
  sleep 1
done

# ── 5. Install shared package ─────────────────────────────────────────────────
info "Installing shared package..."
pip install -e "$REPO_ROOT/shared/" -q

# ── 6. Compile proto stubs ────────────────────────────────────────────────────
info "Compiling gRPC proto stubs..."
bash "$REPO_ROOT/scripts/generate_proto.sh"

# ── 7. Print service URLs ─────────────────────────────────────────────────────
echo ""
echo -e "${GREEN}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
echo -e "${GREEN}  Infrastructure is ready!${NC}"
echo ""
echo "  Redis:          redis://localhost:6379"
echo "  Qdrant:         http://localhost:6333"
echo "  Kafka:          localhost:9092"
echo "  OTel Collector: http://localhost:4317 (gRPC) / :4318 (HTTP)"
echo "  Prometheus:     http://localhost:9090"
echo ""
echo "  Next steps:"
echo "    docker compose up --build"
echo "    python scripts/seed_tool_registry.py"
echo -e "${GREEN}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
