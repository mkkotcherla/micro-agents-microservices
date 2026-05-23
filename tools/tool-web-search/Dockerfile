FROM python:3.12-slim AS builder
WORKDIR /build

COPY shared/ ./shared/
RUN pip wheel --no-cache-dir --wheel-dir=/wheels ./shared/

COPY tools/tool-web-search/pyproject.toml ./pyproject.toml
COPY tools/tool-web-search/tool_web_search/ ./tool_web_search/
RUN pip install --no-cache-dir --prefix=/install --find-links=/wheels .

FROM python:3.12-slim AS runtime
RUN useradd -m -u 1000 appuser
WORKDIR /app
COPY --from=builder /install /usr/local
USER appuser
EXPOSE 8100
CMD ["uvicorn", "tool_web_search.main:app", "--host", "0.0.0.0", "--port", "8100"]
