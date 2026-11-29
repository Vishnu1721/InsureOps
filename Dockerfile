FROM python:3.12-slim-bookworm
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
ENV PLAYWRIGHT_BROWSERS_PATH=/opt/playwright
RUN playwright install --with-deps chromium
COPY app.py partners.py ./
COPY db/002_partner_evidence.sql db/
CMD ["uvicorn", "app:app", "--host", "0.0.0.0"]
