"""Validate the shared customer/staff order-list query contract."""


def order_list_parameters(args, default_size=10):
    try:
        page = int(args.get("page", 1))
        page_size = int(args.get("page_size", args.get("limit", default_size)))
    except (TypeError, ValueError):
        raise ValueError("页码和每页数量必须为整数") from None
    if not 1 <= page <= 1_000_000 or not 1 <= page_size <= 100:
        raise ValueError("页码须大于零，每页数量须在 1 至 100 之间")
    status = args.get("status") or None
    if status == "all":
        status = None
    if status not in {None, "pending", "paid", "cancelled"}:
        raise ValueError("订单状态无效")
    search = (args.get("search") or "").strip()
    if len(search) > 80:
        raise ValueError("订单搜索内容不能超过 80 字")
    return {"page": page, "page_size": page_size, "status": status, "search": search}
