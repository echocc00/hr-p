from django.urls import path

from .outreach_lookup_views import OutreachLookupAdoptView
from .outreach_lookup_views import OutreachLookupDismissView
from .outreach_lookup_views import OutreachLookupRunView
from .outreach_views import OutreachDeclineView
from .outreach_views import OutreachDetailView
from .outreach_views import OutreachFactAddView
from .outreach_views import OutreachFactDeleteView
from .outreach_views import OutreachGenerateView
from .outreach_views import OutreachListView
from .outreach_views import OutreachNewView
from .outreach_views import OutreachPhoneView
from .outreach_views import OutreachReplyView
from .outreach_views import OutreachSequenceConfirmView
from .outreach_views import OutreachTouchEditView
from .outreach_views import OutreachTouchEmailSendView
from .outreach_views import OutreachTouchSendView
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
    path("outreach/", OutreachListView.as_view(), name="outreach_list"),
    path("outreach/new/", OutreachNewView.as_view(), name="outreach_new"),
    path("outreach/<int:pk>/", OutreachDetailView.as_view(), name="outreach_detail"),
    path(
        "outreach/<int:pk>/facts/add/",
        OutreachFactAddView.as_view(),
        name="outreach_fact_add",
    ),
    path(
        "outreach/<int:pk>/facts/<int:fact_id>/delete/",
        OutreachFactDeleteView.as_view(),
        name="outreach_fact_delete",
    ),
    path(
        "outreach/<int:pk>/generate/",
        OutreachGenerateView.as_view(),
        name="outreach_generate",
    ),
    path(
        "outreach/<int:pk>/touches/<int:touch_id>/edit/",
        OutreachTouchEditView.as_view(),
        name="outreach_touch_edit",
    ),
    path(
        "outreach/<int:pk>/sequences/<int:sequence_id>/confirm/",
        OutreachSequenceConfirmView.as_view(),
        name="outreach_sequence_confirm",
    ),
    path(
        "outreach/<int:pk>/touches/<int:touch_id>/send/",
        OutreachTouchSendView.as_view(),
        name="outreach_touch_send",
    ),
    path(
        "outreach/<int:pk>/touches/<int:touch_id>/send-email/",
        OutreachTouchEmailSendView.as_view(),
        name="outreach_touch_email_send",
    ),
    path(
        "outreach/<int:pk>/reply/", OutreachReplyView.as_view(), name="outreach_reply"
    ),
    path(
        "outreach/<int:pk>/phone/", OutreachPhoneView.as_view(), name="outreach_phone"
    ),
    path(
        "outreach/<int:pk>/decline/",
        OutreachDeclineView.as_view(),
        name="outreach_decline",
    ),
    path(
        "outreach/<int:pk>/lookup/",
        OutreachLookupRunView.as_view(),
        name="outreach_lookup_run",
    ),
    path(
        "outreach/<int:pk>/lookup/candidates/<int:candidate_id>/adopt/",
        OutreachLookupAdoptView.as_view(),
        name="outreach_lookup_adopt",
    ),
    path(
        "outreach/<int:pk>/lookup/candidates/<int:candidate_id>/dismiss/",
        OutreachLookupDismissView.as_view(),
        name="outreach_lookup_dismiss",
    ),
]
