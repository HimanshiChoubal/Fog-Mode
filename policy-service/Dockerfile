FROM python:3.12-slim
WORKDIR /app
COPY policy-service/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY policy-service/app ./app
ENV POLICY_DIR=/policies
EXPOSE 8002
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8002"]