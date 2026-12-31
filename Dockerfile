# AWS Lambda container image. UNTESTED: written but not built yet. Build and test it before use.
FROM public.ecr.aws/lambda/python:3.12
COPY requirements.lock ./
RUN pip install --no-cache-dir --require-hashes --no-deps -r requirements.lock boto3
COPY src/ ${LAMBDA_TASK_ROOT}/src/
COPY sql/ ${LAMBDA_TASK_ROOT}/sql/
COPY seeds/ ${LAMBDA_TASK_ROOT}/seeds/
COPY configs/ ${LAMBDA_TASK_ROOT}/configs/
ENV PYTHONPATH=${LAMBDA_TASK_ROOT}/src
CMD ["foodrisk.cloud.handler"]
