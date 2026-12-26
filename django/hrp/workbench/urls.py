from django.urls import path

from .views import CaseDetailView
from .views import CaseListView
from .views import FirstCallView
from .views import HomeView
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
    path("htmx/cases/<int:pk>/step/<str:step>/", StepView.as_view(), name="step"),
    path("rubric/", RubricListView.as_view(), name="rubric_list"),
]
