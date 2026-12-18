# Staging review branch only. Application code stays unchanged.
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 AI_COMPANY_DB=/data/company.sqlite PORT=8080
WORKDIR /app
RUN groupadd --gid 10001 orbit && useradd --uid 10001 --gid 10001 --no-create-home orbit && mkdir /data && chown 10001:10001 /data
COPY backend/ /app/backend/
COPY web/ /app/web/
COPY tools/ /app/tools/
COPY deployment/orbit_preview.py /app/orbit_preview.py
USER 10001:10001
EXPOSE 8080
CMD ["python","orbit_preview.py"]
