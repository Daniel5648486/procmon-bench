FROM python:3.12-slim
WORKDIR /suite
COPY . .
RUN python -m pip install --no-cache-dir "numpy==2.1.0" "pytest==8.4.2" ".[test]"
CMD ["python", "-m", "pytest", "-q", "-p", "no:cacheprovider"]
