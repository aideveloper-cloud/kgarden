"""/kpi/production-sheet: the production status Google Sheet, as copied into ERPNext (kgarden.production_sheet)."""

from kgarden.kpi.common import page_context
from kgarden.production_sheet import URL, allowed

no_cache = 1


def get_context(context):
	page_context(context, "KPI_PRODUCTION_SHEET", URL, allowed, "kgarden.production_sheet.get", "สถานะการสั่งผลิต",
	             "ไม่มีสิทธิ์ดูสถานะการสั่งผลิต — ต้องมีสิทธิ์เข้าใช้ KGF-Production หรือ KGF-Warehouse (ขอสิทธิ์จากผู้ดูแลระบบ)")
