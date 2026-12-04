import os

from dotenv import load_dotenv
from langgraph.checkpoint.postgres import PostgresSaver
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

load_dotenv()


class CheckpointRepository:

    saver = PostgresSaver(ConnectionPool(os.getenv("CHECKPOINT_DB_URL"), kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row},
                                         open=True))
