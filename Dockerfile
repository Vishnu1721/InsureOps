FROM python:3.12-slim-bookworm
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
ENV PLAYWRIGHT_BROWSERS_PATH=/opt/playwright
RUN playwright install --with-deps chromium
COPY app.py partners.py cancellation.py worker.py database.py onboarding.py quoting.py ./
COPY db/00[2-9]_*.sql db/
CMD ["uvicorn", "app:app", "--host", "0.0.0.0"]
