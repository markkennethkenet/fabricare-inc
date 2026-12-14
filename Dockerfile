FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    YOLO_CONFIG_DIR=/tmp/ultralytics

WORKDIR /app
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 libxcb1 \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt requirements-hosting.txt ./
RUN python -m pip install -r requirements-hosting.txt

COPY assessment.py assessment_config.json auth_routes.py database.py db_config.py ./
COPY care_model.py condition_runtime.py damage_condition.py fabric_presence.py fabricare_api.py garment_mask.py gemini_care.py image_processing.py model_analysis.py model_runtime.py serve_api.py ./
COPY activity_log.py admin_routes.py email_codes.py mailer.py notifications.py scan_activity.py ./
COPY assets/images/fabricare-icon.png ./assets/images/
COPY model/ ./model/

CMD ["python", "serve_api.py"]
