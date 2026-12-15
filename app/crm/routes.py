"""Punto de entrada del CRM: cada módulo registra sus rutas en crm_bp."""

from . import clientes, cotizaciones, importacion, ordenes, seguimientos  # noqa: F401
from .comun import crm_bp

__all__ = ["crm_bp"]
