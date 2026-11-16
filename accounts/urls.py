from django.urls import path

from accounts import views

app_name = "accounts"

urlpatterns = [
    path("", views.home, name="home"),
    path("accounts/login/", views.sign_in, name="login"),
    path("accounts/2fa/challenge/", views.totp_challenge, name="totp_challenge"),
    path("accounts/invite/", views.accept_invite, name="accept_invite"),
    path("accounts/logout/", views.sign_out, name="logout"),
    path("accounts/2fa/setup/", views.totp_setup, name="totp_setup"),
    path("admin/users/", views.users, name="users"),
    path("admin/users/<int:user_id>/deactivate/", views.deactivate_user, name="deactivate_user"),
    path("admin/users/<int:user_id>/reset-2fa/", views.reset_user_2fa, name="reset_user_2fa"),
    path("admin/invitations/<int:invitation_id>/revoke/", views.revoke_user_invitation, name="revoke_invitation"),
    path("admin/audit/", views.audit_log, name="audit_log"),
    path("account/", views.my_account, name="my_account"),
]
