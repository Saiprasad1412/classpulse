FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY requirements-hosted.txt .
RUN pip install --no-cache-dir -r requirements-hosted.txt
COPY app.py start_hosted.py ./
COPY attendance/ ./attendance/
COPY .streamlit/ ./.streamlit/
COPY certs/ ./certs/
RUN useradd --create-home --uid 10001 appuser
USER appuser
EXPOSE 10000
CMD ["python","start_hosted.py"]
