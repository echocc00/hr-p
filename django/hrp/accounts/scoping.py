from __future__ import annotations

from typing import TYPE_CHECKING
from typing import Any

from django.db.models import Q
from django.db.models import QuerySet

from .models import DataScope

if TYPE_CHECKING:
    from django.contrib.auth.base_user import AbstractBaseUser

    from .models import User


def scope_filter_q(user: User | AbstractBaseUser | Any) -> Q:
    """Return the row-level visibility filter for a user.

    scope 1 (SELF): owner only.
    scope 2 (TEAM): own team plus descendant teams, always including owned rows.
    scope 3 (ALL): everything.
    superuser: everything. Anonymous: nothing.
    """
    if not getattr(user, "is_authenticated", False):
        return Q(pk__in=[])
    if getattr(user, "is_superuser", False):
        return Q()
    scope = getattr(user, "data_scope", DataScope.SELF)
    if scope >= DataScope.ALL:
        return Q()
    if scope == DataScope.TEAM:
        team = getattr(user, "team", None)
        if team is not None:
            return Q(team_id__in=team.self_and_descendant_ids()) | Q(owner=user)
        return Q(owner=user)
    return Q(owner=user)


class ScopedQuerySet(QuerySet):
    """QuerySet for models carrying owner/team row-level scope."""

    def for_user(self, user: User | AbstractBaseUser | Any) -> ScopedQuerySet:
        return self.filter(scope_filter_q(user))
