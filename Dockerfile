FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd -u 10001 -m scanner && mkdir /data /botdata && chown scanner:scanner /data /botdata
COPY core.py server.py integrations.py telegram_ui.py discovery.py appsettings.py admin_ui.py .
COPY templates templates
COPY static static
USER scanner
EXPOSE 8080 8089
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/healthz', timeout=3)"
CMD ["gunicorn", "--bind", "0.0.0.0:8080", "--workers", "1", "--threads", "4", "--access-logfile", "-", "--error-logfile", "-", "server:app"]
