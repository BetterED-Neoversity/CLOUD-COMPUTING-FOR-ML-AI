# The ETA image of Topic 5: the trials of the tuning job run on it, and endpoints serve the model
# from it. Built on tlc-prep:processing, so scikit-learn, pandas and numpy have exactly the
# versions of homework 2. Adds skops (a model file without pickle), the MLflow client with the
# SageMaker plugin, and the two commands SageMaker gives a container:
#   docker run <image> train   a training job (the tuning API has no ContainerEntrypoint)
#   docker run <image> serve   an endpoint: HTTP on port 8080
#   python3 /opt/program/eta_package.py   the step «Package» of the pipeline of Topic 7
#   make image                 builds it and pushes tlc-prep:eta-<version> to ECR
ARG BASE_IMAGE=tlc-prep:processing-0.2.0
FROM ${BASE_IMAGE}
RUN pip install --no-cache-dir skops==0.16.0 mlflow-skinny==3.17.1 sagemaker-mlflow==0.5.0
WORKDIR /opt/program
COPY eta_inference.py eta_package.py server.py train serve ./
RUN chmod +x train serve
ENV PATH=/opt/program:${PATH} PYTHONPATH=/opt/program PYTHONUNBUFFERED=1 GIT_PYTHON_REFRESH=quiet
# The entry point of the base image (tlc_prep.profile) would swallow "train" and "serve".
ENTRYPOINT []
CMD ["serve"]
