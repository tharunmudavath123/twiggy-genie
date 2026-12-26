FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 DB=/state/twiggy.db PORT=8000
WORKDIR /app
COPY requirements.txt seed.py ./
RUN pip install --no-cache-dir -r requirements.txt && python seed.py
COPY *.py index.html results.json hosted.json local-v3.json hosted-v3.json local-final.json hosted-final.json voice-stage.json ./
COPY assets/ assets/
RUN useradd --create-home genie && mkdir /state && chown genie:genie /state
USER genie
RUN python test_safety.py
EXPOSE 8000
CMD ["sh","-c","exec python -m uvicorn app:app --host 0.0.0.0 --port \"$PORT\" --workers 1"]
