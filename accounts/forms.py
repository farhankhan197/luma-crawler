from django import forms
from django.contrib.auth import password_validation
from django.contrib.auth.models import User


class SignInForm(forms.Form):
    username = forms.CharField(max_length=150)
    password = forms.CharField(widget=forms.PasswordInput)


class InvitationAcceptanceForm(forms.Form):
    token = forms.CharField(widget=forms.HiddenInput)
    username = forms.CharField(max_length=150)
    password1 = forms.CharField(widget=forms.PasswordInput, label="Password")
    password2 = forms.CharField(widget=forms.PasswordInput, label="Confirm password")

    def clean_username(self):
        username = self.cleaned_data["username"].strip()
        if User.objects.filter(username__iexact=username).exists():
            raise forms.ValidationError("That username is already in use.")
        return username

    def clean_password1(self):
        password = self.cleaned_data["password1"]
        password_validation.validate_password(password)
        return password

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("password1") != cleaned.get("password2"):
            self.add_error("password2", "Passwords do not match.")
        return cleaned


class InviteForm(forms.Form):
    email = forms.EmailField()
    global_role = forms.ChoiceField(
        choices=[("", "Page role only"), ("Admin", "Admin"), ("Scraper Operator", "Scraper Operator")],
        required=False,
    )
    page_id = forms.IntegerField(required=False, widget=forms.HiddenInput)
    page_role = forms.ChoiceField(choices=[("", "No page role"), ("Page Manager", "Page Manager"), ("Approver", "Approver"), ("Editor", "Editor"), ("Viewer", "Viewer")], required=False)


class RoleAssignmentForm(forms.Form):
    user_id = forms.ChoiceField(label="User")
    global_role = forms.ChoiceField(
        choices=[("", "No global role"), ("Admin", "Admin"), ("Scraper Operator", "Scraper Operator")], required=False
    )
    page_id = forms.ChoiceField(label="Instagram page", required=False)
    page_role = forms.ChoiceField(
        choices=[("", "No page membership"), ("Page Manager", "Page Manager"), ("Approver", "Approver"), ("Editor", "Editor"), ("Viewer", "Viewer")], required=False
    )

    def __init__(self, *args, users=None, pages=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["user_id"].choices = [("", "Choose a user")] + [
            (str(user.pk), user.username) for user in (users or [])
        ]
        self.fields["page_id"].choices = [("", "No page")] + [
            (str(page.pk), page.name) for page in (pages or [])
        ]

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("page_role") and not cleaned.get("page_id"):
            self.add_error("page_id", "Choose a page for the page role.")
        return cleaned


class TotpCodeForm(forms.Form):
    code = forms.CharField(min_length=6, max_length=32, label="Authentication or recovery code")


class PasswordChangeForm(forms.Form):
    old_password = forms.CharField(widget=forms.PasswordInput, label="Current password")
    new_password1 = forms.CharField(widget=forms.PasswordInput, label="New password")
    new_password2 = forms.CharField(widget=forms.PasswordInput, label="Confirm new password")

    def __init__(self, user, *args, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)

    def clean(self):
        cleaned = super().clean()
        if not self.user.check_password(cleaned.get("old_password", "")):
            self.add_error("old_password", "The current password is incorrect.")
        if cleaned.get("new_password1") != cleaned.get("new_password2"):
            self.add_error("new_password2", "Passwords do not match.")
        if cleaned.get("new_password1"):
            password_validation.validate_password(cleaned["new_password1"], self.user)
        return cleaned
