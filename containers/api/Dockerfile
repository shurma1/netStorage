FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY containers/api/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
 && groupadd -g 10001 netstorage && useradd -u 10001 -g 10001 -M netstorage
COPY containers/api/*.py ./
USER 10001:10001
CMD ["uvicorn","main:app","--host","0.0.0.0","--port","8000","--no-proxy-headers"]
