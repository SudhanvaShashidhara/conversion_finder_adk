FROM python:3.11-slim

# Install system dependencies for Playwright Chromium
RUN apt-get update && apt-get install -y --no-install-recommends \
    wget gnupg ca-certificates \
    libnss3 libatk-bridge2.0-0 libdrm2 libxcomposite1 libxdamage1 \
    libxfixes3 libxrandr2 libgbm1 libasound2 libpango-1.0-0 \
    libcairo2 libcups2 libxss1 libgtk-3-0 libx11-xcb1 \
    fonts-liberation xdg-utils \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Install Python dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Install Playwright Chromium browser
RUN playwright install chromium && playwright install-deps chromium

# Copy application code
COPY conversion_finder/ ./conversion_finder/
COPY static/ ./static/
COPY app.py .

# Create output directory (ephemeral per job, read by FastAPI then pushed to Firestore)
RUN mkdir -p output

# Environment variables (override at runtime via -e flags)
ENV CONVERSION_FINDER_API_KEY=""
ENV GOOGLE_CLOUD_PROJECT=""
ENV GOOGLE_API_KEY=""
ENV GOOGLE_GENAI_USE_VERTEXAI=FALSE

EXPOSE 8080

# Single gunicorn worker (Playwright is memory-heavy)
# 300s timeout to accommodate long crawls + LLM processing
CMD ["gunicorn", "app:app", \
     "-w", "1", \
     "-k", "uvicorn.workers.UvicornWorker", \
     "--bind", "0.0.0.0:8080", \
     "--timeout", "300", \
     "--graceful-timeout", "300"]
