# One image for both Lambda functions (API and worker). The SAM template chooses the handler
# per function with ImageConfig.Command; the CMD below is just the default.
#
# Why a container image and not a .zip: pandas + numpy + pyarrow + asammdf are far larger than
# Lambda's 250 MB unzipped .zip limit. Images can be up to 10 GB.
FROM public.ecr.aws/lambda/python:3.12

# Dependencies first, so this layer stays cached while only our code changes.
COPY requirements.txt ${LAMBDA_TASK_ROOT}/
RUN pip install --no-cache-dir -r ${LAMBDA_TASK_ROOT}/requirements.txt

COPY app ${LAMBDA_TASK_ROOT}/app
COPY processing ${LAMBDA_TASK_ROOT}/processing

CMD ["app.lambda_handlers.api"]
