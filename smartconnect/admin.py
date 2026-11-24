from django.contrib import admin

from .models import Persona, Usuario


@admin.register(Persona)
class PersonaAdmin(admin.ModelAdmin):
    list_display = ("id", "nombre", "apellido")
    search_fields = ("nombre", "apellido")


@admin.register(Usuario)
class UsuarioAdmin(admin.ModelAdmin):
    list_display = ("cuenta", "persona")
    search_fields = ("cuenta__username", "persona__nombre", "persona__apellido")
