FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN pip install --no-cache-dir numpy==2.2.6 onnxruntime==1.22.1 tokenizers==0.21.4
COPY worker.py service.py model_lab.py /app/
COPY model.onnx tokenizer.json /model/
USER 10001:10001
