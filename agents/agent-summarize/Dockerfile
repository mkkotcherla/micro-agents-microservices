FROM python:3.12-slim AS builder
WORKDIR /build

COPY shared/ ./shared/
RUN pip wheel --no-cache-dir --wheel-dir=/wheels ./shared/

COPY agents/agent-summarize/pyproject.toml ./pyproject.toml
COPY agents/agent-summarize/agent_summarize/ ./agent_summarize/
RUN pip install --no-cache-dir --prefix=/install --find-links=/wheels .

FROM python:3.12-slim AS runtime
RUN useradd -m -u 1000 appuser
WORKDIR /app
COPY --from=builder /install /usr/local
USER appuser
EXPOSE 8002
CMD ["uvicorn", "agent_summarize.main:app", "--host", "0.0.0.0", "--port", "8002"]
