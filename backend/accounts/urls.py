from django.urls import path
from rest_framework_simplejwt.views import TokenRefreshView


from .views import (
    RegisterView,
    ProfileView,
    LogoutView,
    UpdateProfileView,
    ChangePasswordView,
    CustomTokenObtainPairView,
    DeviceSessionListView,
    CurrentDeviceLogoutView,
    LogoutAllDevicesView,
)

from .password_reset_views import (
    PasswordResetRequestView,
    PasswordResetVerifyView,
    PasswordResetConfirmView,
)


urlpatterns = [
    path("register/", RegisterView.as_view(), name="register"),
    path("login/", CustomTokenObtainPairView.as_view(), name="token_obtain_pair"),
    path("token/refresh/", TokenRefreshView.as_view(), name="token_refresh"),
    path("profile/", ProfileView.as_view(), name="profile"),
    path("logout/", LogoutView.as_view(), name="logout"),
    path("profile/update/", UpdateProfileView.as_view(), name="profile_update"),
    path("change-password/", ChangePasswordView.as_view(), name="change_password"),

    path("devices/", DeviceSessionListView.as_view(), name="device_sessions"),
    path(
        "devices/logout-current/",
        CurrentDeviceLogoutView.as_view(),
        name="logout_current_device",
    ),
    path(
        "devices/logout-all/",
        LogoutAllDevicesView.as_view(),
        name="logout_all_devices",
    ),

    path(
        "password/reset/request/",
        PasswordResetRequestView.as_view(),
        name="password_reset_request",
    ),
    path(
        "password/reset/verify/",
        PasswordResetVerifyView.as_view(),
        name="password_reset_verify",
    ),
    path(
        "password/reset/confirm/",
        PasswordResetConfirmView.as_view(),
        name="password_reset_confirm",
    ),
]



