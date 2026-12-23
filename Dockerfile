FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /service
COPY pyproject.toml ./
COPY app ./app
COPY eval/__init__.py eval/generate_dataset.py ./eval/
COPY eval/results/latest.json ./eval/results/
RUN pip install --no-cache-dir . && useradd --create-home shield && mkdir .state && chown shield:shield .state
USER shield
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=3s CMD ["python", "-c", "from urllib.request import urlopen; urlopen('http://127.0.0.1:8000/demo/config', timeout=2)"]
CMD ["python", "-m", "uvicorn", "app.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--no-access-log", "--no-server-header"]
