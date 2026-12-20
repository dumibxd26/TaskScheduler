FROM python:3.12-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
COPY clientapp/requirements.txt clientapp/requirements.txt
RUN python -m pip install --no-cache-dir -r clientapp/requirements.txt
COPY clientapp/*.py clientapp/
COPY clientapp/static/ clientapp/static/
USER 10001:10001
EXPOSE 8080
CMD ["waitress-serve", "--listen=0.0.0.0:8080", "--max-request-body-size=67108864", "--call", "clientapp.server:create_app"]
