import frappe
from frappe.utils import flt, getdate
from erpnext.stock.report.stock_balance.stock_balance import execute as execute_stock_balance


@frappe.whitelist()
def get_warehouse_stock_on_date(item_code, posting_date, company):

    if not item_code or not posting_date or not company:
        return []

    if frappe.session.user == "Guest":
        frappe.throw("Login required.")

    if not frappe.has_permission("Sales Order", "read"):
        frappe.throw("Not permitted to view stock.")

    # Validate company
    if not frappe.db.exists("Company", company):
        frappe.throw("Invalid Company.")

    if not frappe.has_permission("Company", "read", company):
        frappe.throw("Not permitted to access this company.")

    # Validate item
    if not frappe.has_permission("Item", "read", item_code):
        frappe.throw("Not permitted to access this item.")

    posting_date = getdate(posting_date)

    # Fetch permitted warehouses
    warehouses = frappe.get_list(
        "Warehouse",
        filters={
            "company": company,
            "is_group": 0,
            "disabled": 0
        },
        pluck="name"
    )

    if not warehouses:
        return []

    # Directly execute standard ERPNext v16 Stock Balance calculation.
    # This does not call query_report.run() or check Stock Balance report access.
    filters = frappe._dict({
        "company": company,
        "item_code": [item_code],
        "from_date": posting_date,
        "to_date": posting_date,
        "warehouse": warehouses
    })

    columns, result = execute_stock_balance(filters)

    # Open Pick List quantities grouped by warehouse
    pick_rows = frappe.db.sql(
        """
        SELECT
            pli.warehouse,
            SUM(pli.stock_qty) AS pick_qty
        FROM `tabPick List Item` pli
        INNER JOIN `tabPick List` pl
            ON pl.name = pli.parent
        WHERE
            pl.status = 'Open'
            AND pl.docstatus < 2
            AND pl.company = %s
            AND pli.item_code = %s
        GROUP BY pli.warehouse
        """,
        (company, item_code),
        as_dict=True
    )

    pick_map = {
        r.warehouse: flt(r.pick_qty)
        for r in pick_rows
        if r.warehouse in warehouses
    }

    # Aggregate warehouse-wise stock balance
    warehouse_map = {}

    for row in result:

        if row.get("item_code") != item_code:
            continue

        warehouse = row.get("warehouse")

        if not warehouse or warehouse not in warehouses:
            continue

        balance_qty = flt(row.get("bal_qty"))

        warehouse_map[warehouse] = (
            warehouse_map.get(warehouse, 0) + balance_qty
        )

    warehouses_result = []

    for warehouse, balance_qty in warehouse_map.items():

        if balance_qty > 0:

            pick_qty = flt(pick_map.get(warehouse, 0))

            warehouses_result.append({
                "warehouse": warehouse,
                "balance_qty": balance_qty,
                "pick_qty": pick_qty,
                "available_qty": balance_qty - pick_qty
            })

    return warehouses_result
