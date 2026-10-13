# Knowledge task bridge contract 1.0.0

Implementation status: implemented and tested. Bridge service responses retain `api_version: "1.0.2"` and add `bridge_version: "1.0.0"`. Service errors use existing `error,error_code`; authentication/authorization middleware retains its existing response format. User endpoints require the existing cookie or `X-User-Token`; configuration endpoints require merchant/admin.

- POST `/api/shopping/task-drafts`: `{purpose,scenario_id?,owned_ingredient_keys?:string[],excluded_ingredient_keys?:string[]}` → 201 `{proposal}`.
- GET `/api/shopping/task-drafts/{id}` → 200 `{proposal}`; unknown or other owner's draft →404.
- POST `/api/shopping/task-drafts/{id}/confirm`: `{expected_revision,idempotency_key,acknowledged:true,budget_cents:integer|null,requirements:Requirement[]}` →201 `{task,proposal}`, replay →200. Quantity is `required_quantity`, a positive integer. Requirement is `{key,title,unit_code,required_quantity,accepted_product_ids,mandatory?,preferred_product_ids?,locked_product_id?}`. Select a binding's key/unit and nonempty subset of its product_ids. Every needed ingredient must be represented; optional ingredients may be added. No excluded/owned/blocked ingredient may be added. Needed requirements must remain mandatory. Matching replay survives subsequent catalog changes; different request or key after consumption →409.
- GET `/api/admin/knowledge/scenarios` → `{configuration_revision,scenarios}`; PUT same path `{expected_configuration_revision,scenarios}` → updated same shape. CAS conflict →409.

Proposal: `{id,revision,status:"draft"|"confirmed",task_id:integer|null,purpose,budget_cents:integer|null,people_context:string|null,scenario:ScenarioSummary|null,scenario_candidates:ScenarioSummary[],ingredients:Ingredient[],warnings:string[],catalog_fingerprint,knowledge_fingerprint,evidence:Evidence[]}`.

ScenarioSummary: `{id:string,title:string,document_ids:integer[]}`. Scenario config: `{id,title,triggers:string[],document_ids:integer[],ingredients:[{key,title,aliases:string[],role:"required"|"optional"|"if_missing",groups:string[]}],active:boolean}`.

Ingredient: `{key,title,role,state:"needed"|"optional"|"omitted_owned"|"omitted_excluded"|"blocked_equipment",reason,candidate_product_ids:integer[],bindings:[{key,title,unit_code,product_ids:integer[],rule_ids:integer[]}],evidence_refs:integer[],quantity:null}`. Candidate product names alone never create bindings. Bindings require verified supply rules and active products. Missing binding leaves the draft unconfirmable. Ambiguous scenarios require a fresh POST with explicit scenario_id; no template is invented for unrelated queries.

Evidence: `{id:integer,title,source,text,content_hash}`. `task.knowledge_context` is null for original tasks, otherwise immutable `{bridge_version,proposal_id,purpose,scenario,ingredients,evidence,omitted,catalog_fingerprint,knowledge_fingerprint}`. Full text is copied, not fetched by current ID when displaying history.

409 errors: `STALE_DRAFT`, `STALE_CATALOG`, `STALE_KNOWLEDGE`, `STALE_CONFIGURATION`, `ACTIVE_TASK_EXISTS`, `IDEMPOTENCY_CONFLICT`, `DRAFT_CONFIRMED`, `SCENARIO_REQUIRED`. Invalid acknowledgements, quantities, bindings or missing needed ingredients return400. Draft confirmation creates the task, saves its snapshot, records replay and consumes the draft in one SQLite transaction. People are context only; draft quantities remain null.

## Types, lifecycle and recovery

- IDs/revisions: JSON integers, not strings. A new proposal has revision 1. It is immutable until confirmation changes status to `confirmed`, revision to 2 and assigns task_id. Recompilation creates a new ID rather than editing the old proposal.
- Purpose: nonempty string, at most 500 characters. Override arrays: at most 24 nonempty ingredient keys, each at most 64 characters. Scenario ID: nonempty string at most 64 characters. Unknown/inactive explicit scenario returns404 `SCENARIO_NOT_FOUND`.
- Money: integer cents, budget 0..1,000,000,000 or null for no ceiling. UI yuan conversion is explicit. Quantity: integer 1..10000 in the selected verified **demand** unit, not grams/servings inferred from names. A supply rule converts sales units to demand units in the existing planner; this API never invents conversion.
- Requirement key/title: nonempty strings, at most 64/100 characters. Unit code follows `[a-z][a-z0-9_]{0,31}`. Requirement list: 1..24 unique keys. Accepted product IDs: nonempty subset of selected binding; preferred IDs/lock must also belong to that subset. Defaults: mandatory=true, preferred_product_ids=[], locked_product_id=null.
- `quantity` on ingredients is always null; clients must not replace it with people count. `budget_cents`, `people_context`, `scenario`, `task_id` are nullable. All list fields may be empty. Fingerprints/hashes are opaque strings, not counters or authentication tokens.
- GET by ID has no pagination and returns the original snapshot even after source updates; staleness is enforced at confirmation. No background polling is required. There is no draft-list endpoint in this release: clients preserve the ID/form locally scoped to server and user session. Existing task-current/history endpoints recover confirmed tasks.
- Confirmation idempotency uses a nonempty string key of at most 128 characters and the canonical request body. Persist the exact original key/body before POST. An exact replay returns the same task even if catalog changed later. After timeout, retry that body. Changing quantity/budget/key after an already successful confirmation returns409. A new unconfirmed draft may be compiled after an explicit user action; POST create itself has no idempotency guarantee.
- `candidate_product_ids` are descriptive name matches; only bindings backed by verified supply rules may be confirmed. Owned ingredients remove a demand, not every overlapping SKU. Explicit exclusions can reject a shared SKU. Rule/config/source edits invalidate confirmation of old drafts. Lack of binding, source or equipment has an explicit warning/manual-catalog path.
- Created tasks use the existing task lifecycle, revisions, solver statuses, cart, manual/visual checking and checkout contract. Confirmation itself does not plan, accept a plan, add to cart, reserve inventory or pay.

## Concrete JSON examples

IDs and `test_pack` below are illustrative software fixtures; they do not establish real store packaging or food quantity.

POST `/api/shopping/task-drafts`:

```json
{"purpose":"两个人做番茄炒蛋，预算30元，家里有油和盐","scenario_id":"tomato_eggs","owned_ingredient_keys":["oil","salt"],"excluded_ingredient_keys":[]}
```

201 response excerpt (GET returns the same envelope; additional ingredients/evidence use the defined schema):

```json
{
  "api_version":"1.0.2","bridge_version":"1.0.0",
  "proposal":{
    "id":12,"revision":1,"status":"draft","task_id":null,
    "purpose":"两个人做番茄炒蛋，预算30元，家里有油和盐",
    "budget_cents":3000,"people_context":"两个人",
    "scenario":{"id":"tomato_eggs","title":"番茄炒蛋","document_ids":[21]},
    "scenario_candidates":[{"id":"tomato_eggs","title":"番茄炒蛋","document_ids":[21]}],
    "ingredients":[
      {"key":"tomato","title":"番茄","role":"required","aliases":["番茄","西红柿"],"groups":["vegetable"],"state":"needed","reason":"需要用户确认单位与数量","candidate_product_ids":[38],"bindings":[{"key":"tomato","title":"番茄","unit_code":"test_pack","product_ids":[38],"rule_ids":[1]}],"evidence_refs":[21],"quantity":null},
      {"key":"egg","title":"鸡蛋","role":"required","aliases":["鸡蛋","蛋"],"groups":["protein"],"state":"needed","reason":"需要用户确认单位与数量","candidate_product_ids":[53],"bindings":[{"key":"egg","title":"鸡蛋","unit_code":"test_pack","product_ids":[53],"rule_ids":[2]}],"evidence_refs":[21],"quantity":null},
      {"key":"oil","title":"食用油","role":"if_missing","aliases":["食用油","油"],"groups":[],"state":"omitted_owned","reason":"用户已有，无需重复购买","candidate_product_ids":[],"bindings":[],"evidence_refs":[21],"quantity":null}
    ],
    "warnings":[],"catalog_fingerprint":"opaque-catalog-hash","knowledge_fingerprint":"opaque-knowledge-hash",
    "evidence":[{"id":21,"title":"番茄炒蛋的采购食材","source":"演示知识资料","text":"资料全文快照","content_hash":"sha256-of-exact-text"}]
  }
}
```

POST `/api/shopping/task-drafts/12/confirm` after the user selects each verified unit, enters quantities and acknowledges:

```json
{
  "expected_revision":1,"idempotency_key":"client-generated-confirm-12",
  "acknowledged":true,"budget_cents":3000,
  "requirements":[
    {"key":"tomato","title":"番茄","unit_code":"test_pack","required_quantity":1,"accepted_product_ids":[38],"mandatory":true,"preferred_product_ids":[],"locked_product_id":null},
    {"key":"egg","title":"鸡蛋","unit_code":"test_pack","required_quantity":1,"accepted_product_ids":[53],"mandatory":true,"preferred_product_ids":[],"locked_product_id":null}
  ]
}
```

201 response includes the complete existing-contract `task` (including nullable/immutable knowledge_context), and proposal now with `status:"confirmed",revision:2,task_id:7`. Exact replay returns200. Use returned `task.id` for `/api/shopping/tasks/7`; do not reuse illustrative IDs. Error example409:

```json
{"api_version":"1.0.2","bridge_version":"1.0.0","error":"商品目录已变化，请重新生成草稿","error_code":"STALE_CATALOG"}
```

Other service errors:404 `DRAFT_NOT_FOUND`/`SCENARIO_NOT_FOUND`;400 `ACKNOWLEDGEMENT_REQUIRED`, `INVALID_BINDING`, `REQUIRED_INGREDIENT_MISSING`, `BLOCKED_EQUIPMENT`, `UNKNOWN_UNIT`, or `INVALID_REQUEST`. Never treat a failed confirmation as a created task. Empty bindings require merchant verification or manual shopping, rather than a guessed unit.

GET `/api/admin/knowledge/scenarios` and PUT's successful response:

```json
{"api_version":"1.0.2","bridge_version":"1.0.0","configuration_revision":4,"scenarios":[{"id":"tomato_eggs","title":"番茄炒蛋","triggers":["番茄炒蛋","西红柿炒蛋"],"document_ids":[21],"ingredients":[{"key":"tomato","title":"番茄","aliases":["番茄","西红柿"],"role":"required","groups":["vegetable"]}],"active":true}]}
```

PUT is full replacement, including deletions; preserve other entries from GET. Maximum 100 scenarios, 24 ingredients/linked documents/triggers/aliases/groups per entry. Duplicate IDs/ingredient keys and nonexistent documents return400. Request:

```json
{"expected_configuration_revision":4,"scenarios":[{"id":"tomato_eggs","title":"番茄炒蛋","triggers":["番茄炒蛋","西红柿炒蛋"],"document_ids":[21],"ingredients":[{"key":"tomato","title":"番茄","aliases":["番茄","西红柿"],"role":"required","groups":["vegetable"]}],"active":true}]}
```

Successful revision becomes5; competing PUT with4 returns409 `STALE_CONFIGURATION`. Clients preserve unsaved input and manually merge against latest configuration. Maintain actual units/SKUs via existing `/api/admin/shopping/supply-rules`, `/api/admin/products/{id}/purchase-profile`; templates do not verify them. Small-program supply editor exposes full rule JSON with the same CAS semantics.

Original guide RAG evidence additionally exposes `source_revision`, `content_hash`, `start_offset`, `end_offset` and stable-per-version chunk IDs; these additive fields differ from full-document proposal evidence.
