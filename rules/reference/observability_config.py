import os

from dotenv import load_dotenv

from .conts import PROJECT_ENV_VAR, TRACING_ENV_VAR, TRACING_OFF_VALUE

load_dotenv()

PROJECT_NAME = os.getenv(PROJECT_ENV_VAR)
IS_TRACING_ENABLED = os.getenv(TRACING_ENV_VAR) != TRACING_OFF_VALUE
