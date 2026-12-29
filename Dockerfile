FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY requirements-hosted.txt .
RUN pip install --no-cache-dir -r requirements-hosted.txt
COPY requirements-lab.txt fetch_lab_models.py ./
RUN pip install --no-cache-dir -r requirements-lab.txt
ENV CLASSPULSE_LAB_MODEL_DIR=/opt/classpulse-models
RUN python fetch_lab_models.py
COPY app.py start_hosted.py ./
COPY attendance/ ./attendance/
RUN CLASSPULSE_LAB_FACE_5POINT=1 python -c "from attendance.biometrics import models; models(); print('Verified face model loaded')" && python -c "from attendance.voice import model; assert model().dim == 256; print('Verified voice model loaded')"
COPY .streamlit/ ./.streamlit/
COPY certs/ ./certs/
RUN useradd --create-home --uid 10001 appuser
USER appuser
EXPOSE 10000
CMD ["python","start_hosted.py"]
