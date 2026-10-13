"""Native FastAPI endpoints; business behavior preserved from the original API.

The database, inference protocols and hardware runtime are shared domain services.
All web pages are owned by frontend/. No Flask or template renderer is used here.
"""

from fastapi import APIRouter

from zhigou.api.http import jsonify, request
from zhigou.application.runtime import get_deepseek_service
from zhigou.domain.knowledge_base import delete_document, list_documents, save_document, KnowledgeError
from zhigou.domain.shopping_guide import build_shopping_plan
from zhigou.application.knowledge_tasks import KnowledgeTaskService
from zhigou.domain.store_map import LayoutConflict, build_store_map, get_saved_layout, save_layout


def register_routes(main_app, *, api_error, database):
    router = APIRouter(tags=["store"])
    knowledge = KnowledgeTaskService(main_app.extensions['shopping_tasks'])

    @router.get("/api/products")
    def api_products():
        return jsonify({"products": database.list_products()})

    @router.get("/api/store-map")
    def api_store_map():
        try:
            layout, revision = get_saved_layout(database)
            return jsonify(
                {
                    **build_store_map(database.list_admin_products(False), layout),
                    "revision": revision,
                }
            )
        except (OSError, ValueError):
            return api_error(
                "地图布局配置无效，请联系商家检查", "INVALID_STORE_MAP", 503
            )

    @router.put("/api/admin/store-layout")
    def api_save_store_layout():
        if request.content_length and request.content_length > 512000:
            return api_error("布局文件过大", "INVALID_LAYOUT", 413)
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return api_error("请提交布局和版本号", "INVALID_LAYOUT", 400)
        try:
            layout, revision = save_layout(
                database, payload.get("layout"), payload.get("revision")
            )
            return jsonify({"layout": layout, "revision": revision})
        except LayoutConflict as exc:
            return api_error(str(exc), "LAYOUT_CONFLICT", 409)
        except ValueError as exc:
            return api_error(str(exc), "INVALID_LAYOUT", 400)

    @router.get("/api/admin/knowledge")
    def api_knowledge_list():
        knowledge.scenarios()  # Establish default references before any document edits.
        return jsonify({"documents": list_documents(database)})

    @router.post("/api/admin/knowledge")
    @router.put("/api/admin/knowledge/{document_id:int}")
    def api_knowledge_save(document_id: int = None):
        if request.content_length and request.content_length > 100000:
            return api_error("资料过大", "INVALID_KNOWLEDGE", 413)
        try:
            knowledge.scenarios()
            payload=request.get_json(silent=True)
            if document_id is not None and (not isinstance(payload,dict) or not isinstance(payload.get('expected_revision'),str)):
                raise KnowledgeError('编辑资料需要当前版本，请刷新客户端','REVISION_REQUIRED',400)
            result = save_document(database, payload, document_id)
            return jsonify({"id": result, "documents": list_documents(database)})
        except KnowledgeError as exc:
            return api_error(str(exc),exc.code,exc.status)
        except ValueError as exc:
            return api_error(str(exc), "INVALID_KNOWLEDGE", 400)

    @router.delete("/api/admin/knowledge/{document_id:int}")
    def api_knowledge_delete(document_id: int):
        try:
            knowledge.scenarios()
            payload=request.get_json(silent=True)
            if not isinstance(payload,dict) or not isinstance(payload.get('expected_revision'),str):raise KnowledgeError('删除资料需要当前版本','REVISION_REQUIRED',400)
            if not delete_document(database, document_id,payload['expected_revision']):return api_error("资料不存在", "NOT_FOUND", 404)
        except KnowledgeError as exc:
            return api_error(str(exc),exc.code,exc.status)
        return jsonify({"ok": True})

    @router.post("/api/shopping/plan")
    def api_shopping_plan():
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return api_error("请提交购物目的", "INVALID_REQUEST", 400)
        try:
            if type(payload.get("use_knowledge", True)) is not bool:
                raise ValueError("知识库开关必须为布尔值")
            plan = build_shopping_plan(
                payload.get("purpose"),
                database.list_admin_products(False),
                get_deepseek_service(),
                list_documents(database)
                if payload.get("use_knowledge", True)
                else None,
                scenarios=KnowledgeTaskService(main_app.extensions['shopping_tasks']).scenarios()['scenarios']
                if payload.get('use_knowledge', True) else None,
            )
        except ValueError as exc:
            return api_error(str(exc), "INVALID_PURPOSE", 400)
        return jsonify(plan)

    main_app.include_router(router)
