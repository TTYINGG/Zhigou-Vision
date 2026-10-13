"""Idempotent additive feature migration, separate from legacy user_version."""

SCHEMA = """
CREATE TABLE IF NOT EXISTS shopping_task_schema(version INTEGER PRIMARY KEY);
INSERT OR IGNORE INTO shopping_task_schema VALUES(1);
CREATE TABLE IF NOT EXISTS task_feature_flags(key TEXT PRIMARY KEY,value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS knowledge_scenario_configuration(id INTEGER PRIMARY KEY CHECK(id=1),revision INTEGER NOT NULL,payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS knowledge_scenario_seed_versions(version INTEGER PRIMARY KEY);
CREATE TABLE IF NOT EXISTS knowledge_task_drafts(id INTEGER PRIMARY KEY AUTOINCREMENT,user_id INTEGER NOT NULL REFERENCES users(id),revision INTEGER NOT NULL DEFAULT 1,status TEXT NOT NULL DEFAULT 'draft',task_id INTEGER REFERENCES shopping_tasks(id),payload TEXT NOT NULL,created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS task_knowledge_snapshots(task_id INTEGER PRIMARY KEY REFERENCES shopping_tasks(id),payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS task_configuration_revision(id INTEGER PRIMARY KEY CHECK(id=1),revision INTEGER NOT NULL);
INSERT OR IGNORE INTO task_configuration_revision VALUES(1,0);
CREATE TABLE IF NOT EXISTS task_event_changes(id INTEGER PRIMARY KEY AUTOINCREMENT,event_id INTEGER NOT NULL REFERENCES task_check_events(id));
CREATE TABLE IF NOT EXISTS cart_revision_state(user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE, revision INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS shopping_tasks(
 id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id), purpose TEXT NOT NULL,
 status TEXT NOT NULL DEFAULT 'active', budget_cents INTEGER, requirements_json TEXT NOT NULL,
 excluded_json TEXT NOT NULL, picked_json TEXT NOT NULL DEFAULT '{}', revision INTEGER NOT NULL DEFAULT 1,
 accepted_plan_id INTEGER, created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE UNIQUE INDEX IF NOT EXISTS task_single_live ON shopping_tasks(user_id) WHERE status IN ('active','awaiting_payment');
CREATE TABLE IF NOT EXISTS task_plan_versions(id INTEGER PRIMARY KEY, task_id INTEGER NOT NULL REFERENCES shopping_tasks(id), payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS product_purchase_profiles(product_id INTEGER PRIMARY KEY REFERENCES products(id) ON DELETE CASCADE, payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS requirement_supply_rules(id INTEGER PRIMARY KEY AUTOINCREMENT, product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
 requirement_key TEXT NOT NULL, unit_code TEXT NOT NULL, payload TEXT NOT NULL, UNIQUE(product_id,requirement_key,unit_code));
CREATE TABLE IF NOT EXISTS product_substitution_rules(id INTEGER PRIMARY KEY AUTOINCREMENT, source_product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
 target_product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE, payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS product_recognition_bindings(class_label TEXT NOT NULL, product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
 active INTEGER NOT NULL, PRIMARY KEY(class_label,product_id));
CREATE TABLE IF NOT EXISTS task_check_rounds(id INTEGER PRIMARY KEY, task_id INTEGER NOT NULL REFERENCES shopping_tasks(id), owner_session TEXT NOT NULL,
 mode TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'active', started_at TEXT NOT NULL, closed_at TEXT, close_reason TEXT);
CREATE UNIQUE INDEX IF NOT EXISTS task_single_round ON task_check_rounds(task_id) WHERE status='active';
CREATE TABLE IF NOT EXISTS task_check_events(id INTEGER PRIMARY KEY, round_id INTEGER NOT NULL REFERENCES task_check_rounds(id),
 device_event_id TEXT NOT NULL, class_label TEXT NOT NULL, source TEXT NOT NULL, received_at TEXT NOT NULL,
 status TEXT NOT NULL DEFAULT 'pending', candidates_json TEXT NOT NULL, decision_json TEXT, UNIQUE(round_id,device_event_id));
CREATE TABLE IF NOT EXISTS task_activity(id INTEGER PRIMARY KEY, task_id INTEGER NOT NULL REFERENCES shopping_tasks(id),
 kind TEXT NOT NULL, payload TEXT NOT NULL, revision_after INTEGER NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS task_order_links(id INTEGER PRIMARY KEY, task_id INTEGER NOT NULL REFERENCES shopping_tasks(id),
 order_id INTEGER NOT NULL UNIQUE REFERENCES orders(id), task_revision INTEGER NOT NULL, snapshot_json TEXT NOT NULL,
 checkout_token TEXT NOT NULL, request_json TEXT NOT NULL, UNIQUE(task_id,checkout_token));
CREATE TABLE IF NOT EXISTS task_reconciliations(token TEXT PRIMARY KEY, task_id INTEGER NOT NULL REFERENCES shopping_tasks(id), payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS task_idempotency(user_id INTEGER NOT NULL REFERENCES users(id), scope TEXT NOT NULL, key TEXT NOT NULL,
 request_json TEXT NOT NULL, result_json TEXT NOT NULL, PRIMARY KEY(user_id,scope,key));
CREATE TABLE IF NOT EXISTS store_navigation_state(id INTEGER PRIMARY KEY CHECK(id=1), revision INTEGER NOT NULL, payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS task_device_epoch(id INTEGER PRIMARY KEY CHECK(id=1), epoch INTEGER NOT NULL);
INSERT OR IGNORE INTO task_device_epoch VALUES(1,1);
CREATE TABLE IF NOT EXISTS task_device_receipts(epoch INTEGER NOT NULL, event_id TEXT NOT NULL, PRIMARY KEY(epoch,event_id));
"""


def initialize_task_schema(database):
    with database._connect() as c:
        c.executescript(SCHEMA)
        columns={row['name'] for row in c.execute('PRAGMA table_info(knowledge_task_drafts)')}
        for name,definition in [('input_payload',"TEXT NOT NULL DEFAULT '{}'"),('updated_at',"TEXT NOT NULL DEFAULT ''")]:
            if name not in columns:
                c.execute(f'ALTER TABLE knowledge_task_drafts ADD COLUMN {name} {definition}')
        c.execute("UPDATE knowledge_task_drafts SET updated_at=created_at WHERE updated_at=''")
        c.execute('CREATE INDEX IF NOT EXISTS knowledge_draft_owner_status ON knowledge_task_drafts(user_id,status,id)')
        c.executescript("""CREATE TRIGGER IF NOT EXISTS task_event_insert AFTER INSERT ON task_check_events
            BEGIN INSERT INTO task_event_changes(event_id) VALUES(NEW.id); END;
            CREATE TRIGGER IF NOT EXISTS task_event_update AFTER UPDATE OF status,decision_json ON task_check_events
            WHEN NEW.status<>OLD.status OR NEW.decision_json IS NOT OLD.decision_json
            BEGIN INSERT INTO task_event_changes(event_id) VALUES(NEW.id); END;""")
        c.execute("INSERT INTO task_event_changes(event_id) SELECT id FROM task_check_events WHERE id NOT IN (SELECT event_id FROM task_event_changes)")
        c.execute("INSERT OR IGNORE INTO cart_revision_state(user_id) SELECT id FROM users")
        for operation, record in (("INSERT", "NEW"), ("UPDATE", "NEW"), ("DELETE", "OLD")):
            c.executescript(f"""CREATE TRIGGER IF NOT EXISTS task_cart_{operation.lower()} AFTER {operation} ON cart_items
                BEGIN INSERT INTO cart_revision_state(user_id,revision) VALUES({record}.user_id,1)
                ON CONFLICT(user_id) DO UPDATE SET revision=revision+1; END;""")
        c.executescript("""CREATE TRIGGER IF NOT EXISTS task_product_change AFTER UPDATE OF price_cents, active ON products
            WHEN NEW.price_cents<>OLD.price_cents OR NEW.active<>OLD.active
            BEGIN INSERT INTO cart_revision_state(user_id,revision)
              SELECT user_id,1 FROM cart_items WHERE product_id=NEW.id
              ON CONFLICT(user_id) DO UPDATE SET revision=revision+1; END;""")
