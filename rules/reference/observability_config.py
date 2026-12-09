import os

from dotenv import load_dotenv

from .conts import PROJECT_ENV_VAR

load_dotenv()

PROJECT_NAME = os.getenv(PROJECT_ENV_VAR)
