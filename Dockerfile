FROM python:3.12-slim

WORKDIR /app

COPY server.py ./
COPY phase_b.py ./
COPY phase_c.py ./
COPY phase_d.py ./
COPY phase_e.py ./
COPY phase_f.py ./
COPY wearables.py ./
COPY exercise_media.py ./
COPY worker.py ./
COPY public/ ./public/
COPY config/ ./config/

ENV PORT=8080
ENV DATA_DIR=/app/data
RUN mkdir -p /app/data

EXPOSE 8080

CMD ["python3", "-u", "server.py"]
