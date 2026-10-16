"""Import every module's models so metadata is complete (Alembic, tests)."""

from cookcircle_api.catalog import models as catalog_models
from cookcircle_api.chat import models as chat_models
from cookcircle_api.common import models as common_models
from cookcircle_api.cooking import models as cooking_models
from cookcircle_api.db import Base, apply_server_defaults
from cookcircle_api.foods import models as foods_models
from cookcircle_api.identity import models as identity_models
from cookcircle_api.intake import models as intake_models
from cookcircle_api.moderation import models as moderation_models
from cookcircle_api.notifications import models as notification_models
from cookcircle_api.pantry import models as pantry_models
from cookcircle_api.planning import models as planning_models
from cookcircle_api.receipts import models as receipt_models
from cookcircle_api.recommendations import models as recommendation_models
from cookcircle_api.social import models as social_models
from cookcircle_api.ugc import models as ugc_models

apply_server_defaults(Base.metadata)

__all__ = [
    "Base",
    "catalog_models",
    "chat_models",
    "common_models",
    "cooking_models",
    "foods_models",
    "identity_models",
    "intake_models",
    "moderation_models",
    "notification_models",
    "pantry_models",
    "planning_models",
    "receipt_models",
    "recommendation_models",
    "social_models",
    "ugc_models",
]
