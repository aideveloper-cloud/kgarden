// "เปิดใน KGF-Construction": on ERPNext documents that came from (or are linked to) ConstructionERP, a button
// opens the same thing there in a new tab. It goes through /kgarden-open (www/kgarden_open.py), which checks the
// person may open ConstructionERP; Keycloak signs them in without a second password. Shown only to people
// with ConstructionERP access (frappe.boot.kg_apps, desktop.boot_session).

(() => {
	const LABEL = __("เปิดใน KGF-Construction");

	function kgCerpPath(frm) {
		const d = frm.doc;
		const key = d.kg_idempotency_key || "";
		switch (frm.doctype) {
			case "Project":
				return d.kg_cerp_id ? `/projects/${encodeURIComponent(d.kg_cerp_id)}` : null;
			case "Supplier":
				return d.kg_cerp_id ? `/contacts?contactId=${encodeURIComponent(d.kg_cerp_id)}` : null;
			case "Purchase Order":
				return d.kg_cerp_po_number || key.startsWith("cerp-po-") ? "/procurement" : null;
			case "Purchase Receipt":
				return key.startsWith("cerp-receipt-") ? "/procurement" : null;
			case "Purchase Invoice":
				return d.kg_cerp_invoice_number || key.startsWith("cerp-") ? "/finance?tab=invoices" : null;
		}
		return null;
	}

	function addButton(frm) {
		if (frm.is_new() || !(frappe.boot.kg_apps || {}).CERP) return;
		const path = kgCerpPath(frm);
		if (!path) return;
		frm.add_custom_button(LABEL, () => {
			window.open(`/kgarden-open?app=CERP&path=${encodeURIComponent(path)}`, "_blank", "noopener");
		});
	}

	["Project", "Supplier", "Purchase Order", "Purchase Receipt", "Purchase Invoice"].forEach((doctype) => {
		frappe.ui.form.on(doctype, { refresh: addButton });
	});
})();
