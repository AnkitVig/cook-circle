import pytest

from cookcircle_api.common.errors import ApiError
from cookcircle_api.social.posts import _food_update_caption, _food_update_scope
from cookcircle_api.social.schemas import PostIn


def test_cook_and_food_update_requests_use_the_same_explicit_shape() -> None:
    with pytest.raises(ValueError):
        PostIn.model_validate({"caption": "No explicit cook choice"})
    update = PostIn.model_validate({"cook_event_id": None, "caption": "  Shared lunch  "})
    assert update.visibility == "followers"
    assert not update.show_macros
    assert _food_update_caption(update.caption) == "Shared lunch"
    _food_update_scope(update.visibility, update.show_macros)


def test_food_update_cannot_be_empty_public_or_include_recipe_macros() -> None:
    with pytest.raises(ApiError, match="Write a note"):
        _food_update_caption("   ")
    with pytest.raises(ApiError, match="for followers"):
        _food_update_scope("public", False)
    with pytest.raises(ApiError, match="no diary data"):
        _food_update_scope("followers", True)
