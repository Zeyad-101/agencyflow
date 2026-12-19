FROM python:3.12.11-slim
WORKDIR /workspace
COPY backend/requirements.lock .
RUN pip install --no-cache-dir -r requirements.lock pytest==8.4.2
ENV PYTHONDONTWRITEBYTECODE=1
CMD ["sleep", "infinity"]
