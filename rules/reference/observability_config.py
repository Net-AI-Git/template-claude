import os

from dotenv import load_dotenv

from .conts import CONTENT_CAPTURE_ENV_VAR, SERVICE_NAME_ENV_VAR

load_dotenv()

SERVICE_NAME = os.getenv(SERVICE_NAME_ENV_VAR)
os.environ[CONTENT_CAPTURE_ENV_VAR] = "true"
