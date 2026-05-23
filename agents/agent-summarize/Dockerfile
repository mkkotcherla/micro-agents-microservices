FROM python:3.12-slim AS builder
WORKDIR /build
COPY ../../shared /build/shared
RUN pip install --no-cache-dir /build/shared
COPY pyproject.toml .
COPY agent_summarize ./agent_summarize
RUN pip install --no-cache-dir --prefix=/install .

FROM python:3.12-slim AS runtime
RUN useradd -m -u 1000 appuser
WORKDIR /app
COPY --from=builder /install /usr/local
COPY --from=builder /build/agent_summarize ./agent_summarize
USER appuser
EXPOSE 8002
CMD ["uvicorn", "agent_summarize.main:app", "--host", "0.0.0.0", "--port", "8002"]
