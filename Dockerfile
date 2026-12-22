FROM python:3.12-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 DB_PATH=/data/match.db PORT=8080
COPY requirements*.txt ./
RUN pip install --no-cache-dir -r requirements-render.txt && mkdir -p /data && chown 10001:10001 /data
ENV OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 FLAN_MODEL_DIR=/opt/flan
COPY fetch_model.py ./
RUN python fetch_model.py /opt/flan
COPY *.py schema.sql postgres.sql ./
COPY web/ ./web/
USER 10001:10001
EXPOSE 8080
HEALTHCHECK --interval=15s --timeout=5s --start-period=10s --retries=4 CMD python -c "import os,urllib.request; urllib.request.urlopen('http://127.0.0.1:'+os.environ['PORT']+'/api/health',timeout=4)"
ENTRYPOINT ["python","/app/entrypoint.py"]
CMD ["python","server.py"]
