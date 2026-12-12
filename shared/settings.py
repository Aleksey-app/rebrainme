from typing import List

from pydantic import ConfigDict
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    model_config = ConfigDict(env_file=".env", extra="ignore")

    postgres_dsn: str
    redis_url: str
    poll_interval_seconds: int = 300
    rss_feeds: str = ""
    spacy_model: str = "ru_core_news_sm"

    def rss_feed_list(self) -> List[str]:
        return [url.strip() for url in self.rss_feeds.split(",") if url.strip()]
