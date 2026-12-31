# AWS Lambda container image. The pipeline on GitHub builds it and calls the handler. It has not run on AWS itself.
# The base image is pinned by digest and already includes boto3.
FROM public.ecr.aws/lambda/python:3.12@sha256:ac81fb445707cc12a7779355c6665683dbe1b52df528b67d87965cce11726fc1
COPY requirements.lock ./
RUN pip install --no-cache-dir --require-hashes --no-deps -r requirements.lock
COPY src/ ${LAMBDA_TASK_ROOT}/src/
COPY sql/ ${LAMBDA_TASK_ROOT}/sql/
COPY seeds/ ${LAMBDA_TASK_ROOT}/seeds/
COPY configs/ ${LAMBDA_TASK_ROOT}/configs/
ENV PYTHONPATH=${LAMBDA_TASK_ROOT}/src
CMD ["foodrisk.cloud.handler"]
