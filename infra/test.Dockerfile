FROM python:3.12.11-slim
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:${PATH}"
WORKDIR /workspace
COPY backend/requirements.lock .
RUN pip install --no-cache-dir -r requirements.lock pytest==8.4.2 httpx2==2.18.1
RUN pip install --no-cache-dir playwright==1.56.0 && playwright install --with-deps --only-shell chromium
ENV PYTHONDONTWRITEBYTECODE=1
CMD ["sleep", "infinity"]
