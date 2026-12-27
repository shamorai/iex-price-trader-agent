FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# Install system dependencies required by LightGBM and Reflex
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    curl \
    unzip \
    libgomp1 \
    && rm -rf /var/lib/apt/lists/*

# Install Python dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy project source, artifacts, and data
COPY src/ ./src/
COPY ui/ ./ui/
COPY data/ ./data/
COPY artifacts/ ./artifacts/
COPY tests/ ./tests/

EXPOSE 8000 3000 8001

# Default command runs FastAPI backend
WORKDIR /app

CMD ["sh", "-c", "uvicorn src.api.main:app --host 0.0.0.0 --port ${PORT:-10000}"]