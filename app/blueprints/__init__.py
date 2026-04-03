"""
Blueprints package for the Luxe E-commerce application.
Organizes routes into modular components for better maintainability.
"""

from .main_routes import main
from .admin_routes import admin
from .api_routes import api

__all__ = ['main', 'admin', 'api']
