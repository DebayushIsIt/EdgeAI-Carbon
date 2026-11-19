# One image for every emulated node (edge2 and the three cloud regions).
# Runs node/server.py unchanged; docker-compose.yml sets each node's name,
# threads, CPU limit and network delay.
FROM python:3.13-slim

# iproute2: `tc` for netem delay. libgomp1: OpenMP runtime for ncnn/onnxruntime.
RUN apt-get update \
 && apt-get install -y --no-install-recommends iproute2 libgomp1 \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements-node.txt .
RUN pip install --no-cache-dir -r requirements-node.txt

COPY node/ node/
COPY docker/entrypoint.sh /entrypoint.sh
RUN sed -i 's/\r$//' /entrypoint.sh && chmod +x /entrypoint.sh

# Models are mounted read-only at /models (see docker-compose.yml), never baked in.
ENV MODELS_DIR=/models \
    THREADS=2 \
    PYTHONUNBUFFERED=1
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4)"
ENTRYPOINT ["/entrypoint.sh"]
