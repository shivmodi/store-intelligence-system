# AI service image.
#
# By default we install the MINIMAL dependency set, which is enough for the
# synthetic demo mode (VIDEO_SOURCE=synthetic) and keeps the image small and
# the build fast. To run YOLO on real footage / webcam, build with:
#     docker build --build-arg REQS=requirements.txt ./ai-service
# (or flip the arg in docker-compose).
FROM python:3.11-slim

ARG REQS=requirements-min.txt
ENV PYTHONUNBUFFERED=1

WORKDIR /app

# OpenCV (headless) still needs a couple of shared libs at runtime.
RUN apt-get update && apt-get install -y --no-install-recommends \
        libgl1 libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

COPY requirements*.txt ./
RUN pip install --no-cache-dir -r ${REQS}

COPY . .

CMD ["python", "main.py"]
