FROM python:3.12-slim AS builder
WORKDIR /build

COPY shared/ ./shared/
RUN pip wheel --no-cache-dir --wheel-dir=/wheels ./shared/

COPY tools/tool-code-exec/pyproject.toml ./pyproject.toml
COPY tools/tool-code-exec/tool_code_exec/ ./tool_code_exec/
RUN pip install --no-cache-dir --prefix=/install --find-links=/wheels .

FROM python:3.12-slim AS runtime
RUN useradd -m -u 1000 appuser && mkdir -p /tmp/sandbox && chown appuser /tmp/sandbox
WORKDIR /app
COPY --from=builder /install /usr/local
USER appuser
EXPOSE 8101
CMD ["uvicorn", "tool_code_exec.main:app", "--host", "0.0.0.0", "--port", "8101"]
