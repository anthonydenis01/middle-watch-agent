# Collector image: Python 3.12 slim, ARM64 (Graviton is ~20% cheaper on Fargate).
FROM --platform=linux/arm64 python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 MW_DATA_DIR=/data
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt boto3
COPY mw mw
COPY collector collector
COPY pipeline pipeline
COPY detectors detectors
COPY brief brief
COPY eval eval
COPY config config
RUN useradd -r -u 10001 mw && mkdir -p /data && chown mw /data
USER mw
CMD ["python", "-m", "collector"]
