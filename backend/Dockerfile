FROM python:3.12-slim

# System deps: ping (for sweep), ip (for ARP on newer kernels), curl (healthcheck)
RUN apt-get update && apt-get install -y --no-install-recommends \
    iputils-ping \
    iproute2 \
    curl \
    libcoap3-bin \
    && ln -s /usr/bin/coap-client-openssl /usr/bin/coap-client \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY backend/app/ ./app/
COPY frontend/ ./frontend/
COPY VERSION ./

EXPOSE 8080

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080"]
