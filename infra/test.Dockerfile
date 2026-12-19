FROM python:3.12.11-slim
RUN pip install --no-cache-dir pytest==8.4.2
WORKDIR /workspace
ENV PYTHONDONTWRITEBYTECODE=1
CMD ["sleep", "infinity"]
