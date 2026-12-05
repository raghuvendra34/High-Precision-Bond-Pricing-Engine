# Zero third-party dependencies: the only thing to pin is the interpreter image.
FROM python:3.12.7-slim-bookworm

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONHASHSEED=0 \
    PYTHONPATH=/app/src

WORKDIR /app
COPY pyproject.toml README.md SUBMISSION.md ./
COPY src ./src
COPY tests ./tests
COPY data ./data
COPY scripts ./scripts

EXPOSE 8000
# Default: run the end-to-end demo on the sample evaluation data (about 2 s).
CMD ["python", "-m", "yubi_bond"]
