# Build context: repository root. No external Python packages are installed.
FROM python:3.11-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY --chown=10001:10001 tools/communication_worker.py /app/communication_worker.py
RUN python -c "import os; os.makedirs('/data', exist_ok=True); os.chown('/data', 10001, 10001)"
USER 10001:10001
EXPOSE 18991
VOLUME ["/data"]
ENTRYPOINT ["python", "/app/communication_worker.py"]
CMD ["--host", "0.0.0.0", "--port", "18991", "--workspace", "/data", "--worker-ref", "worker.json.local", "--token-file", "/run/secrets/worker-token"]
