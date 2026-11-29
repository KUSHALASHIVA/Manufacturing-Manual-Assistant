from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import Machine, Manual, Passage, Query, User

admin.site.register(User, UserAdmin)
admin.site.register([Machine, Manual, Passage, Query])
