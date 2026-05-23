FROM python:3.12-slim AS builder
WORKDIR /build

# Build shared library wheel so pip can resolve it as a local dependency
COPY shared/ ./shared/
RUN pip wheel --no-cache-dir --wheel-dir=/wheels ./shared/

COPY tool-registry/pyproject.toml ./pyproject.toml
COPY tool-registry/tool_registry/ ./tool_registry/
RUN pip install --no-cache-dir --prefix=/install --find-links=/wheels .

FROM python:3.12-slim AS runtime
RUN useradd -m -u 1000 appuser
WORKDIR /app
COPY --from=builder /install /usr/local
USER appuser
EXPOSE 8000
CMD ["uvicorn", "tool_registry.main:app", "--host", "0.0.0.0", "--port", "8000"]
