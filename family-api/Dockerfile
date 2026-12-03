FROM python:3.12-slim

# No packages to install: the service only uses Python's standard library.
WORKDIR /app
COPY server.py .

RUN useradd --create-home --uid 10001 app
USER app

ENV PORT=8080 PYTHONUNBUFFERED=1
EXPOSE 8080
HEALTHCHECK --interval=60s --timeout=5s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/health')"

CMD ["python", "server.py"]
