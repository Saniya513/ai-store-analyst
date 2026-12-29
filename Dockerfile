FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY evals ./evals
COPY docs ./docs

# Run as a normal user, not root.
RUN useradd --create-home appuser && mkdir -p evals/reports && chown -R appuser /app/evals/reports
USER appuser

EXPOSE 8000
# Load the made-up data (takes a few seconds), then start the API.
CMD ["sh", "-c", "python -m app.data.seed && uvicorn app.main:app --host 0.0.0.0 --port 8000"]
