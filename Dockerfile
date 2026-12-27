FROM python:3.12-slim-bookworm

WORKDIR /app
COPY requirements.txt requirements.txt
RUN pip3 install -r requirements.txt
COPY . .
USER nobody

CMD ["waitress-serve", "--listen=0.0.0.0:5000", "app:app"]
