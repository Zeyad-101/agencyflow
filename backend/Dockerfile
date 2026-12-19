FROM python:3.12.11-slim
WORKDIR /workspace
COPY backend/requirements.lock .
RUN pip install --no-cache-dir -r requirements.lock
COPY backend/app backend/app
COPY database database
CMD ["uvicorn", "backend.app.main:create_app", "--factory", "--host", "0.0.0.0"]
