# The Flotilla API with the stage 3 router. The policy file is not in the image: it comes from MLflow at start.
# The code the router runs (flotilla/, prompts/, configs/) comes from this repo.
FROM python:3.12-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 HF_HOME=/opt/hf NLTK_DATA=/opt/nltk ROUTER_DIR=/opt/flotilla \
    OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 TOKENIZERS_PARALLELISM=false
RUN pip install --no-cache-dir torch==2.15.0 --index-url https://download.pytorch.org/whl/cpu
COPY service/requirements.txt service/requirements-router.txt ./
RUN pip install --no-cache-dir -r requirements.txt -r requirements-router.txt
# the question encoder and the sentence splitter, so a start needs no download
RUN python -c "from transformers import AutoModel, AutoTokenizer as T; n='BAAI/bge-small-en-v1.5'; T.from_pretrained(n); AutoModel.from_pretrained(n)" \
    && python -c "import nltk; [nltk.download(p, download_dir='/opt/nltk', quiet=True) for p in ('punkt', 'punkt_tab')]"
COPY flotilla/ /opt/flotilla/flotilla/
COPY prompts/ /opt/flotilla/prompts/
COPY configs/systems/ /opt/flotilla/configs/systems/
COPY configs/route_sets/ /opt/flotilla/configs/route_sets/
COPY service/ service/
# every package a route may import, so a missing one fails here and not on a question
RUN python -c "import sys; sys.path.insert(0, '/opt/flotilla'); from flotilla.core import ifeval_rules, system, tools; assert ifeval_rules.registry(); from flotilla.core.vendor import open_instruct_if_functions; from flotilla.rl import learner; import math_verify, sympy, joblib, sklearn"
RUN useradd -u 10001 -M flotilla && chmod -R a+rX /opt/hf /opt/nltk /opt/flotilla /app
USER 10001
ENV HF_HUB_OFFLINE=1
EXPOSE 8000
CMD ["uvicorn", "service.app:app", "--host", "0.0.0.0", "--port", "8000", "--timeout-graceful-shutdown", "1800"]
