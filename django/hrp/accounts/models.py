from __future__ import annotations

from django.contrib.auth.models import AbstractUser
from django.db import models
from django.urls import reverse
from django.utils.translation import gettext_lazy as _


class DataScope(models.IntegerChoices):
    """行级数据范围三档。"""

    SELF = 1, _("仅本人")
    TEAM = 2, _("本小组及以下")
    ALL = 3, _("全部")


class Team(models.Model):
    name = models.CharField("团队名称", max_length=100)
    code = models.CharField("团队编码", max_length=50, unique=True)
    city = models.CharField("城市", max_length=50, blank=True)
    parent = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="children",
    )
    is_active = models.BooleanField("启用", default=True)
    created_at = models.DateTimeField("创建时间", auto_now_add=True)
    updated_at = models.DateTimeField("更新时间", auto_now=True)

    class Meta:
        ordering = ["code"]
        verbose_name = "团队"
        verbose_name_plural = "团队"

    def __str__(self) -> str:
        return f"{self.name}({self.code})"

    def self_and_descendant_ids(self) -> list[int]:
        """Return this team's id plus all descendant team ids (BFS)."""
        if self.pk is None:
            return []
        ids: list[int] = [self.pk]
        frontier: list[int] = [self.pk]
        while frontier:
            child_ids = list(
                Team.objects.filter(parent_id__in=frontier).values_list(
                    "pk",
                    flat=True,
                ),
            )
            frontier = [i for i in child_ids if i not in ids]
            ids.extend(frontier)
        return ids


class Role(models.Model):
    name = models.CharField("角色名称", max_length=100)
    code = models.CharField("角色编码", max_length=50, unique=True)
    data_scope = models.PositiveSmallIntegerField(
        "默认数据范围",
        choices=DataScope.choices,
        default=DataScope.SELF,
    )
    description = models.TextField("描述", blank=True)

    class Meta:
        ordering = ["code"]
        verbose_name = "角色"
        verbose_name_plural = "角色"

    def __str__(self) -> str:
        return f"{self.name}({self.code})"


class User(AbstractUser):
    """自定义用户模型; 行级数据范围以 user.data_scope 为权威。"""

    name = models.CharField(_("Name of User"), blank=True, max_length=255)
    first_name = None  # type: ignore[assignment]
    last_name = None  # type: ignore[assignment]
    team = models.ForeignKey(
        Team,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="members",
    )
    role = models.ForeignKey(
        Role,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="users",
    )
    data_scope = models.PositiveSmallIntegerField(
        "数据范围",
        choices=DataScope.choices,
        default=DataScope.SELF,
    )

    def get_absolute_url(self) -> str:
        return reverse("workbench:home")
