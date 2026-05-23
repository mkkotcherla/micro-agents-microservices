FROM python:3.12-slim AS builder
WORKDIR /build
COPY ../../shared /build/shared
RUN pip install --no-cache-dir /build/shared
COPY pyproject.toml .
COPY tool_web_search ./tool_web_search
RUN pip install --no-cache-dir --prefix=/install .

FROM python:3.12-slim AS runtime
RUN useradd -m -u 1000 appuser
WORKDIR /app
COPY --from=builder /install /usr/local
COPY --from=builder /build/tool_web_search ./tool_web_search
USER appuser
EXPOSE 8100
CMD ["uvicorn", "tool_web_search.main:app", "--host", "0.0.0.0", "--port", "8100"]
