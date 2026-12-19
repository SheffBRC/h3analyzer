FROM python:3.12-slim

# Hugging Face Spaces runs containers as uid 1000
RUN useradd -m -u 1000 user
USER user
ENV PATH="/home/user/.local/bin:$PATH" \
    PYTHONUNBUFFERED=1
WORKDIR /home/user/app

COPY --chown=user pyproject.toml ./
COPY --chown=user src ./src
RUN pip install --no-cache-dir .

# H3_ALLOW_LOCAL_PATH is intentionally NOT set: server-side path analysis stays off.
EXPOSE 7860
# Render/other hosts inject $PORT; HF Spaces uses the 7860 default.
CMD ["sh", "-c", "uvicorn h3analyzer.web.app:app --host 0.0.0.0 --port ${PORT:-7860}"]
