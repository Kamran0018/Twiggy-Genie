from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from .models import User, UserProfile


class UserProfileInline(admin.StackedInline):
    model = UserProfile
    can_delete = False
    extra = 0


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    inlines = (UserProfileInline,)
    list_display = ('username', 'email', 'is_active', 'is_staff', 'is_eval')
    list_filter = ('is_active', 'is_staff', 'is_eval')


@admin.register(UserProfile)
class UserProfileAdmin(admin.ModelAdmin):
    list_display = ('user', 'city', 'diet', 'default_budget', 'updated_at')
    list_filter = ('city', 'diet')
    search_fields = ('user__username', 'user__email', 'city')
