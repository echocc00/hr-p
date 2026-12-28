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
from .views import LeadCandidateConfirmView
from .views import LeadCandidateExcludeView
from .views import LeadConfirmManualView
from .views import LeadConvertView
from .views import LeadDetailView
from .views import LeadExcludeView
from .views import LeadImportView
from .views import LeadListView
from .views import LeadMatchView
from .views import LeadPriorityView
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
    path("leads/", LeadListView.as_view(), name="lead_list"),
    path("leads/import/", LeadImportView.as_view(), name="lead_import"),
    path("leads/<int:pk>/", LeadDetailView.as_view(), name="lead_detail"),
    path("leads/<int:pk>/match/", LeadMatchView.as_view(), name="lead_match"),
    path(
        "leads/<int:pk>/candidates/<int:candidate_id>/confirm/",
        LeadCandidateConfirmView.as_view(),
        name="lead_candidate_confirm",
    ),
    path(
        "leads/<int:pk>/candidates/<int:candidate_id>/exclude/",
        LeadCandidateExcludeView.as_view(),
        name="lead_candidate_exclude",
    ),
    path(
        "leads/<int:pk>/confirm-manual/",
        LeadConfirmManualView.as_view(),
        name="lead_confirm_manual",
    ),
    path("leads/<int:pk>/priority/", LeadPriorityView.as_view(), name="lead_priority"),
    path("leads/<int:pk>/exclude/", LeadExcludeView.as_view(), name="lead_exclude"),
    path("leads/<int:pk>/convert/", LeadConvertView.as_view(), name="lead_convert"),
]
