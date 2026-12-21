FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016
WORKDIR /app
COPY requirements.txt .
RUN pip install --disable-pip-version-check --no-cache-dir --require-hashes --only-binary=:all: -r requirements.txt
COPY sonaris-*.whl .
RUN pip install --no-deps --no-index sonaris-*.whl && pip check && mkdir /workspace && chown 10001:10001 /workspace
COPY studio/ studio/
USER 10001:10001
CMD ["python","-m","backend.local","--container","--studio","studio"]
