# One Dockerfile, two targets, the same code:
#   docker buildx build --platform linux/amd64 --provenance=false --target lambda .
#   docker buildx build --platform linux/amd64 --provenance=false --target processing .
# Dependencies are installed before the code is copied, so a change in the code
# rebuilds only the last layer.
ARG PYTHON_VERSION=3.12

FROM public.ecr.aws/lambda/python:${PYTHON_VERSION} AS lambda
COPY requirements.txt requirements-lambda.txt ${LAMBDA_TASK_ROOT}/
RUN pip install --no-cache-dir -r ${LAMBDA_TASK_ROOT}/requirements.txt -r ${LAMBDA_TASK_ROOT}/requirements-lambda.txt --target ${LAMBDA_TASK_ROOT}
COPY src/tlc_prep ${LAMBDA_TASK_ROOT}/tlc_prep
CMD ["tlc_prep.handler.handler"]

FROM python:${PYTHON_VERSION}-slim AS processing
WORKDIR /app
COPY requirements.txt requirements-ml.txt ./
RUN pip install --no-cache-dir -r requirements.txt -r requirements-ml.txt
COPY src/tlc_prep /app/tlc_prep
ENV PYTHONPATH=/app PYTHONUNBUFFERED=1
ENTRYPOINT ["python", "-m", "tlc_prep.profile"]
