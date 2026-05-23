FROM python:3.12-slim AS builder
WORKDIR /build

COPY shared/ ./shared/
RUN pip wheel --no-cache-dir --wheel-dir=/wheels ./shared/

COPY agents/agent-search/pyproject.toml ./pyproject.toml
COPY agents/agent-search/agent_search/ ./agent_search/
RUN pip install --no-cache-dir --prefix=/install --find-links=/wheels .

FROM python:3.12-slim AS runtime
RUN useradd -m -u 1000 appuser
WORKDIR /app
COPY --from=builder /install /usr/local
USER appuser
EXPOSE 8001
CMD ["uvicorn", "agent_search.main:app", "--host", "0.0.0.0", "--port", "8001"]
