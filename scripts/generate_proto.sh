#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PROTO_DIR="$REPO_ROOT/proto"
OUT_DIR="$REPO_ROOT/shared/shared/proto"

mkdir -p "$OUT_DIR"

echo "Compiling proto/agent_service.proto..."
python3 -m grpc_tools.protoc \
  -I "$PROTO_DIR" \
  --python_out="$OUT_DIR" \
  --grpc_python_out="$OUT_DIR" \
  "$PROTO_DIR/agent_service.proto"

# Create __init__.py so the generated module is importable
touch "$OUT_DIR/__init__.py"

# Fix relative imports in generated code (grpc_tools generates absolute imports)
if [[ "$(uname)" == "Darwin" ]]; then
  SED="sed -i ''"
else
  SED="sed -i"
fi

$SED 's/^import agent_service_pb2/from shared.proto import agent_service_pb2/' \
  "$OUT_DIR/agent_service_pb2_grpc.py" 2>/dev/null || true

echo "Proto stubs written to $OUT_DIR"
echo "  agent_service_pb2.py"
echo "  agent_service_pb2_grpc.py"
