FROM python:3.11-slim
WORKDIR /app
COPY src /app/src
ENV PYTHONPATH=/app/src PYTHONDONTWRITEBYTECODE=1
EXPOSE 23251
CMD ["python", "-m", "tileloom", "--db", "/data/loom.sqlite3", "serve", "--host", "0.0.0.0"]
