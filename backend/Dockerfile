FROM python:3.12.11-slim
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:${PATH}"
WORKDIR /workspace
COPY backend/requirements.lock .
RUN pip install --no-cache-dir -r requirements.lock
COPY backend/app backend/app
COPY backend/prompts backend/prompts
COPY database database
COPY scripts scripts
COPY demo/*.py demo/
COPY demo/fixtures/*.json demo/fixtures/
RUN mkdir agencyflow-samples && echo agencyflow-demo-v1 > agencyflow-samples/.agencyflow-demo
CMD ["uvicorn", "backend.app.main:create_app", "--factory", "--host", "0.0.0.0"]
