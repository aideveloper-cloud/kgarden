"""/kpi/construction: the construction dashboard (data from kgarden.kpi.construction.get, generic layout)."""

from kgarden.kpi.construction import allowed_projects
from kgarden.kpi.common import page_context

no_cache = 1


def get_context(context):
	page_context(context, "KPI_CONSTRUCTION", "/kpi/construction", allowed_projects, "kgarden.kpi.construction.get", "Dashboard ก่อสร้าง",
	             "ไม่มีสิทธิ์ดู Dashboard ก่อสร้าง — ต้องมีสิทธิ์เข้าใช้ KGF-Construction (ขอสิทธิ์จากผู้ดูแลระบบ)")
