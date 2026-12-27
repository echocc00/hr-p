from django.urls import path

from .views import CaseDetailView
from .views import CaseListView
from .views import FirstCallMaterialAddView
from .views import FirstCallMaterialDeleteView
from .views import FirstCallNodeGenerateView
from .views import FirstCallSocialSearchView
from .views import FirstCallTalkingPointJudgmentsView
from .views import FirstCallView
from .views import HomeView
from .views import InterviewView
from .views import LoginView
from .views import LogoutView
from .views import RubricListView
from .views import StepView

app_name = "workbench"

urlpatterns = [
    path("", HomeView.as_view(), name="home"),
    path("login/", LoginView.as_view(), name="login"),
    path("logout/", LogoutView.as_view(), name="logout"),
    path("cases/", CaseListView.as_view(), name="case_list"),
    path("cases/<int:pk>/", CaseDetailView.as_view(), name="case_detail"),
    path("cases/<int:pk>/first-call/", FirstCallView.as_view(), name="first_call"),
    path("cases/<int:pk>/interview/", InterviewView.as_view(), name="interview"),
    path(
        "cases/<int:pk>/first-call/nodes/<str:node>/generate/",
        FirstCallNodeGenerateView.as_view(),
        name="firstcall_generate",
    ),
    path(
        "cases/<int:pk>/first-call/materials/add/",
        FirstCallMaterialAddView.as_view(),
        name="firstcall_material_add",
    ),
    path(
        "cases/<int:pk>/first-call/social-search/",
        FirstCallSocialSearchView.as_view(),
        name="firstcall_social_search",
    ),
    path(
        "cases/<int:pk>/first-call/materials/<int:material_id>/delete/",
        FirstCallMaterialDeleteView.as_view(),
        name="firstcall_material_delete",
    ),
    path(
        "cases/<int:pk>/first-call/talking-points/judgments/",
        FirstCallTalkingPointJudgmentsView.as_view(),
        name="firstcall_talking_point_judgments",
    ),
    path("htmx/cases/<int:pk>/step/<str:step>/", StepView.as_view(), name="step"),
    path("rubric/", RubricListView.as_view(), name="rubric_list"),
]
