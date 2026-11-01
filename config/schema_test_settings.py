"""Isolated final-model tests; do not apply legacy production-adoption migrations."""
from .test_settings import *

MIGRATION_MODULES = {'marketplace': None}
