"""Contract 1.0.2 task and merchant APIs; existing request context/authentication reused."""
from fastapi import APIRouter
from zhigou.api.http import g, jsonify, request, status_response
from zhigou.domain.task_inputs import API_VERSION, TaskError, integer
from zhigou.application.task_configuration import TaskConfigurationService
from zhigou.application.knowledge_tasks import KnowledgeTaskService, BRIDGE_VERSION
from zhigou.domain.knowledge_health import inspect_knowledge


def register_routes(app, *, current_user, tasks, database):
    router = APIRouter(tags=["shopping tasks"])
    configs = TaskConfigurationService(database)
    knowledge_tasks = KnowledgeTaskService(tasks)

    def body():
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            raise TaskError("请求必须为 JSON 对象")
        return payload

    def call(operation, bridge=False):
        try:
            result = operation()
            payload, status = result if isinstance(result, tuple) else (result, 200)
            return status_response(jsonify({"api_version": API_VERSION, **payload}), status)
        except TaskError as exc:
            return status_response(jsonify({"api_version": API_VERSION, **({"bridge_version": BRIDGE_VERSION} if bridge else {}), "error": str(exc), "error_code": exc.code}), exc.status)

    def uid():
        return current_user()["id"]

    def session():
        current_user()
        return getattr(g, "device_client_id", None)

    def page():
        try:
            cursor = int(request.args.get("cursor", "0"))
            limit = int(request.args.get("limit", "20"))
        except (TypeError, ValueError):
            raise TaskError("分页参数必须为整数")
        return integer(cursor, "cursor", 0, 2**53-1), integer(limit, "limit", 1, 100)

    @router.post("/api/shopping/task-drafts")
    def create_draft():
        return call(lambda: knowledge_tasks.create(uid(), body()), bridge=True)

    @router.get("/api/shopping/task-drafts/current")
    def current_draft():
        return call(lambda: knowledge_tasks.current(uid()), bridge=True)

    @router.get("/api/shopping/task-drafts")
    def draft_history():
        return call(lambda: knowledge_tasks.history(uid(),*page(),request.args.get('status','draft')), bridge=True)

    @router.get("/api/shopping/task-drafts/{did}")
    def get_draft(did: int):
        return call(lambda: knowledge_tasks.get(uid(), did), bridge=True)

    @router.patch("/api/shopping/task-drafts/{did}/input")
    def save_draft_input(did: int):
        return call(lambda: knowledge_tasks.save_input(uid(),did,body()), bridge=True)

    @router.post("/api/shopping/task-drafts/{did}/archive")
    def archive_draft(did: int):
        return call(lambda: knowledge_tasks.archive(uid(),did,body()), bridge=True)

    @router.delete("/api/shopping/task-drafts/{did}")
    def delete_draft(did: int):
        return call(lambda: knowledge_tasks.remove(uid(),did), bridge=True)

    @router.post("/api/shopping/task-drafts/{did}/confirm")
    def confirm_draft(did: int):
        return call(lambda: knowledge_tasks.confirm(uid(), did, body()), bridge=True)

    @router.get("/api/admin/knowledge/scenarios")
    @router.put("/api/admin/knowledge/scenarios")
    def knowledge_scenarios():
        return call(lambda: knowledge_tasks.scenarios(body() if request.method == "PUT" else None), bridge=True)

    @router.get('/api/admin/knowledge/health')
    def knowledge_health():
        return call(lambda: {'bridge_version':BRIDGE_VERSION,**inspect_knowledge(knowledge_tasks)},bridge=True)

    @router.post("/api/shopping/tasks/preview")
    def preview():
        return call(lambda: tasks.preview(body()))

    @router.get("/api/shopping/task-catalog")
    def customer_catalog():
        return call(lambda: tasks.customer_catalog(uid()))

    @router.post("/api/shopping/tasks")
    def create():
        return call(lambda: tasks.create(uid(), body()))

    @router.get("/api/shopping/tasks/current")
    def current():
        return call(lambda: tasks.current(uid()))

    @router.get("/api/shopping/tasks")
    def history():
        return call(lambda: tasks.page(uid(), *page()))

    @router.get("/api/shopping/tasks/{tid}")
    def detail(tid: int):
        return call(lambda: tasks.detail(uid(), tid))

    @router.patch("/api/shopping/tasks/{tid}")
    def change(tid: int):
        return call(lambda: tasks.change(uid(), tid, body()))

    @router.post("/api/shopping/tasks/{tid}/cancel")
    def cancel(tid: int):
        return call(lambda: tasks.change(uid(), tid, body(), "cancel"))

    @router.post("/api/shopping/tasks/{tid}/archive")
    def archive(tid: int):
        return call(lambda: tasks.change(uid(), tid, body(), "archive"))

    @router.get("/api/shopping/tasks/{tid}/plans")
    def plans(tid: int):
        return call(lambda: tasks.page(uid(), *page(), tid))

    @router.post("/api/shopping/tasks/{tid}/plans")
    def plan(tid: int):
        return call(lambda: tasks.plan(uid(), tid, body()))

    @router.post("/api/shopping/tasks/{tid}/replan")
    def replan(tid: int):
        return call(lambda: tasks.plan(uid(), tid, body(), True))

    @router.post("/api/shopping/tasks/{tid}/plans/{pid}/accept")
    def accept(tid: int, pid: int):
        return call(lambda: tasks.accept(uid(), tid, pid, body()))

    @router.post("/api/shopping/tasks/{tid}/picked")
    def picked(tid: int):
        return call(lambda: tasks.picked(uid(), tid, body()))

    @router.post("/api/shopping/tasks/{tid}/cart-items")
    def cart_items(tid: int):
        return call(lambda: tasks.cart_items(uid(), tid, body()))

    @router.post("/api/shopping/tasks/{tid}/route")
    def route(tid: int):
        return call(lambda: configs.task_route(tasks, uid(), tid, body()))

    @router.post("/api/shopping/tasks/{tid}/reconcile")
    def reconcile(tid: int):
        return call(lambda: tasks.reconcile(uid(), tid, body()))

    @router.post("/api/shopping/tasks/{tid}/checkout")
    def checkout(tid: int):
        return call(lambda: tasks.checkout(uid(), tid, body()))

    @router.get("/api/shopping/tasks/{tid}/result")
    def result(tid: int):
        return call(lambda: tasks.detail(uid(), tid, True))

    @router.post("/api/shopping/tasks/{tid}/check-rounds")
    def start_round(tid: int):
        return call(lambda: tasks.start_round(uid(), tid, session(), body()))

    @router.get("/api/shopping/tasks/{tid}/check-rounds")
    def round_history(tid: int):
        return call(lambda: tasks.round_history(uid(), tid, *page()))

    @router.get("/api/shopping/check-rounds/{rid}/events")
    def events(rid: int):
        def read():
            update_cursor = request.args.get("update_cursor")
            if update_cursor is not None:
                try:
                    update_cursor = integer(int(update_cursor), "update_cursor", 0, 2**53-1)
                except ValueError:
                    raise TaskError("update_cursor 必须为非负整数")
            return tasks.events(uid(), rid, *page(), update_cursor=update_cursor)
        return call(read)

    @router.post("/api/shopping/check-rounds/{rid}/close")
    def close_round(rid: int):
        return call(lambda: tasks.close_round(uid(), rid, session(), body()))

    @router.post("/api/shopping/check-events/{eid}/decision")
    def decision(eid: int):
        return call(lambda: tasks.decision(uid(), eid, session(), body()))

    @router.get("/api/admin/products/{pid}/purchase-profile")
    @router.put("/api/admin/products/{pid}/purchase-profile")
    def profile(pid: int):
        return call(lambda: configs.profile(pid, body() if request.method == "PUT" else None))

    @router.get("/api/admin/products/{pid}/recognition-bindings")
    @router.put("/api/admin/products/{pid}/recognition-bindings")
    def bindings(pid: int):
        return call(lambda: configs.bindings(pid, body() if request.method == "PUT" else None))

    @router.get("/api/admin/shopping/supply-rules")
    @router.put("/api/admin/shopping/supply-rules")
    def supply_rules():
        return call(lambda: configs.rules("supply", body() if request.method == "PUT" else None))

    @router.get("/api/admin/shopping/substitution-rules")
    @router.put("/api/admin/shopping/substitution-rules")
    def substitution_rules():
        return call(lambda: configs.rules("substitution", body() if request.method == "PUT" else None))

    @router.get("/api/admin/store-navigation")
    @router.put("/api/admin/store-navigation")
    def navigation():
        return call(lambda: configs.navigation(body() if request.method == "PUT" else None))

    app.include_router(router)
