"""Schemas of the site publishing endpoints (``/admin/publish``)."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import PendingChangeKind, PublishStatus


class PendingRecipe(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    recipe_id: int
    slug: str = Field(description="The latest slug recorded (a deleted recipe keeps its last one).")
    title: str
    kinds: list[PendingChangeKind] = Field(description="Every kind of change, oldest first.")
    ingredient_names: list[str] = Field(
        description="Ingredients edited since the last deploy that this recipe uses."
    )
    deleted: bool
    last_changed_at: datetime


class PublishRunRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    status: PublishStatus
    conclusion: str | None = Field(
        description="GitHub's conclusion of the site deploy job, once it ended."
    )
    html_url: str | None = Field(description="The run in GitHub Actions.")
    requested_at: datetime
    finished_at: datetime | None


class PublishStatusRead(BaseModel):
    enabled: bool = Field(description="False locally (PUBLISH_ENABLED): nothing is deployed.")
    pending_count: int = Field(description="Recipes with changes the public site does not show.")
    pending: list[PendingRecipe]
    pending_recipe_ids: list[int] = Field(description="Ids of the recipes in ``pending``.")
    last_run: PublishRunRead | None
    github_error: str | None = Field(
        description="Set when GitHub could not be asked about the last run: it shows the last "
        "known state."
    )
