import os

from redis import Redis
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

engine = create_engine(
    os.environ["DATABASE_URL"], pool_pre_ping=True, connect_args={"connect_timeout": 3}
)
Session = sessionmaker(engine)
cache = Redis.from_url(
    os.environ["REDIS_URL"], socket_timeout=2, socket_connect_timeout=2
)


def db():
    with Session() as s:
        yield s


def rows(s, sql, **params):
    return s.execute(text(sql), params).mappings()


def one(s, sql, **params):
    return rows(s, sql, **params).first()
