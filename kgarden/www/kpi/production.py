"""/kpi/production: the production dashboard (data from kgarden.kpi.production.get, generic layout)."""

from kgarden.kpi.production import allowed
from kgarden.kpi.common import page_context

no_cache = 1


def get_context(context):
	page_context(context, "KPI_PRODUCTION", "/kpi/production", allowed, "kgarden.kpi.production.get", "Dashboard การผลิต",
	             "ไม่มีสิทธิ์ดู Dashboard การผลิต — ต้องมีสิทธิ์เข้าใช้ KGF-Production (ขอสิทธิ์จากผู้ดูแลระบบ)")
