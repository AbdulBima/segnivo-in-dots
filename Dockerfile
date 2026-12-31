FROM python:3.13-slim
WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
ENV MODEL_DIR=/opt/model PYTHONUNBUFFERED=1
COPY app/__init__.py app/embedder.py app/
RUN python -m app.embedder
COPY . .
RUN python -m scripts.build_page && useradd --system web && mkdir -p /data && chown web /data
USER web
EXPOSE 8000
HEALTHCHECK CMD python -c "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/api/health')"
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
