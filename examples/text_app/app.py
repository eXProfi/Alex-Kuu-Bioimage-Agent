"""The only binding root. Explicit trusted factories; no dynamic plugin imports."""
from pathlib import Path

from scripts.validate_module_contract import load_document
from .host import Host
from .modules import document, statistics

CONTRACTS = Path(__file__).parent / 'contracts'


def create_host() -> Host:
    composition = load_document(CONTRACTS / 'composition.json')
    schemas = load_document(CONTRACTS / 'domain-schemas.json')
    modules = {module['id']: module for module in composition['modules']}
    return Host(composition, [document.create(modules['org.example.document']),
                              statistics.create(modules['org.example.statistics'])], schemas)
