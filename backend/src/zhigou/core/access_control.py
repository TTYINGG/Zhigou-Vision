"""Single-store role boundaries; protected endpoints fail closed."""

import re

PUBLIC = {
    ("GET", "/api/health"), ("GET", "/api/products"), ("GET", "/api/gifts"),
    ("GET", "/api/store-map"), ("POST", "/api/shopping/plan"),
    ("POST", "/api/auth/login"), ("POST", "/api/auth/register"), ("GET", "/api/auth/me"),
    ("POST", "/api/auth/logout"),
}
ALL_ROLES = {"user", "merchant", "admin"}
STAFF = {"merchant", "admin"}

def allowed_roles(path, method):
    if method == "HEAD": method = "GET"
    if (method, path) in PUBLIC: return None
    if method == "GET" and re.fullmatch(r"/api/products/[0-9]+/image", path): return None
    if path.startswith("/api/admin/users") or path.startswith("/api/system/"):
        return {"admin"}
    if path.startswith("/api/admin/"): return STAFF
    if path == "/api/video/control": return STAFF
    if path.startswith(("/api/video/", "/api/camera/")): return ALL_ROLES if method == "GET" else STAFF
    if path in {"/api/state", "/api/snapshot", "/api/scan-event", "/api/checkout", "/api/orders", "/api/shopping/task-catalog"}:
        return ALL_ROLES
    if path.startswith(("/api/cart/", "/api/orders/", "/api/member/", "/api/voice/", "/api/shopping/tasks", "/api/shopping/task-drafts", "/api/shopping/check-rounds/", "/api/shopping/check-events/")):
        return ALL_ROLES
    if path in {"/api/auth/profile", "/api/auth/password", "/api/auth/account"}: return ALL_ROLES
    return {"admin"}

def staff_page(path):
    return path in {"/admin", "/map/edit", "/knowledge", "/demo/rag"}
