FROM python:3.11-slim
ENV PYTHONUNBUFFERED=1
WORKDIR /app
COPY tasks/__init__.py tasks/emulation.py ./tasks/
COPY tasks/task_analytics/task_analytics.py ./
CMD ["python3", "task_analytics.py"]
