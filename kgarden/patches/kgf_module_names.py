"""Rebrand (2026-12-01): the module tiles show K Garden names, KGF-Construction / KGF-Warehouse /
KGF-Production, instead of ConstructionERP / OpenBoxes / OpenMES. ensure() renames the KG Apps and their role
labels and refreshes the desktop icons; app codes, roles, OAuth clients and people's access stay as they are."""


def execute():
	from kgarden.access.setup import ensure

	ensure()
