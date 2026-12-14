FROM python:3.11-slim

WORKDIR /app

COPY . /app

EXPOSE 5000

ENV PORT=5000

CMD ["python", "app.py", "5000"]
