# Pipeline image.
#
# Synthetic mode (default) needs only the Python standard library, so the base
# image is intentionally tiny and the build is instant. To run real YOLO
# detection over CCTV clips, build with the video deps:
#     docker build --build-arg WITH_VIDEO=1 ./pipeline
FROM python:3.11-slim

ARG WITH_VIDEO=0
ENV PYTHONUNBUFFERED=1
WORKDIR /pipeline

COPY requirements-video.txt .
RUN if [ "$WITH_VIDEO" = "1" ]; then \
        apt-get update && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 \
        && pip install --no-cache-dir -r requirements-video.txt \
        && rm -rf /var/lib/apt/lists/* ; \
    fi

COPY . .

# Default command is overridden by docker-compose.
CMD ["python", "run.py", "--mode", "synthetic"]
