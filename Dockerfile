FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY worker.py service.py traffic.py ./
USER 10001:10001
CMD ["python", "service.py"]
