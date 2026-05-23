FROM python:3.12-slim AS builder
WORKDIR /build
COPY ../shared /build/shared
RUN pip install --no-cache-dir /build/shared
COPY pyproject.toml .
COPY orchestrator ./orchestrator
RUN pip install --no-cache-dir --prefix=/install .

FROM python:3.12-slim AS runtime
RUN useradd -m -u 1000 appuser
WORKDIR /app
COPY --from=builder /install /usr/local
COPY --from=builder /build/orchestrator ./orchestrator
USER appuser
EXPOSE 9000
CMD ["uvicorn", "orchestrator.main:app", "--host", "0.0.0.0", "--port", "9000"]
