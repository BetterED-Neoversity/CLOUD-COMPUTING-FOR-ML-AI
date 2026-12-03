FROM public.ecr.aws/lambda/python:3.12
COPY tlc_prep ${LAMBDA_TASK_ROOT}/tlc_prep
CMD ["tlc_prep.rag_api.handler"]
