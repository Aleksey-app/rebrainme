from datetime import datetime

from pydantic import BaseModel, ConfigDict


class NewsMessage(BaseModel):
    model_config = ConfigDict()

    source: str
    title: str
    link: str
    published_at: datetime | None = None
    text: str
