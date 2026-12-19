from alembic import op

revision = "platform"
down_revision = "w1chat"
tables = {
    "documents": "title text not null,category text not null,created_by uuid references users,visibility text default 'CUSTOMER'",
    "document_versions": """document_id uuid references documents,version_no int,state text default 'DRAFT' check(state in ('DRAFT','ACTIVE','RETIRED')),effective_at timestamptz,file_key text,checksum text,embedding_config text,unique(document_id,version_no),unique(document_id,checksum)""",
    "document_chunks": """version_id uuid references document_versions on delete cascade,content text,section text,page int,ordinal int,embedding vector,search_tsv tsvector generated always as (to_tsvector('english',content)) stored,unique(version_id,ordinal)""",
    "ingestion_jobs": "version_id uuid references document_versions,status text,error_code text,attempts int default 1",
    "policy_rulesets": "version_no int,typed_rules_json jsonb,state text,published_by uuid references users,unique(tenant_id,version_no)",
    "tickets": """customer_id uuid,conversation_id uuid,reference text unique default ('T-'||upper(substr(gen_random_uuid()::text,1,8))),category text,priority text,status text default 'OPEN',assigned_agent_id uuid,summary text, due_at timestamptz,updated_at timestamptz default now(),version int default 1,resolution int default 0,foreign key(tenant_id,customer_id) references users(tenant_id,id),foreign key(tenant_id,conversation_id) references conversations(tenant_id,id),foreign key(tenant_id,assigned_agent_id) references users(tenant_id,id)""",
    "actions": """customer_id uuid references users,conversation_id uuid references conversations,ticket_id uuid references tickets,operation text,args jsonb,payload_hash text,status text,rule_version int,expires_at timestamptz,approved_by uuid references users,executed_by uuid references users,confirmed_by uuid references users,reason text,receipt jsonb,idempotency_key uuid,unique(tenant_id,customer_id,idempotency_key)""",
    "approval_events": "action_id uuid references actions,actor_id uuid references users,transition text,reason text",
    "message_citations": "message_id uuid references messages,chunk_id uuid,source_snapshot jsonb",
    "feedback": "ticket_id uuid references tickets,customer_id uuid references users,rating int check(rating between 1 and 5),comment text,resolution int,unique(ticket_id,resolution)",
    "ai_runs": "conversation_id uuid references conversations,request_id uuid,node text,provider text,model text,latency_ms int,token_count int,status text",
    "evaluation_runs": "dataset_version text,config_json jsonb,metrics_json jsonb,status text",
    "evaluation_cases": "run_id uuid references evaluation_runs,case_id text,metrics jsonb,passed boolean",
}


def upgrade():
    for table, fields in tables.items():
        op.execute(
            f"create table {table}(id uuid primary key default gen_random_uuid(),tenant_id uuid not null references tenants,created_at timestamptz default now(),{fields})"
        )
    for sql in [
        "create unique index live_doc on document_versions(document_id) where state='ACTIVE'",
        "create unique index live_rules on policy_rulesets(tenant_id) where state='ACTIVE'",
        "create unique index active_ticket on tickets(conversation_id) where status not in ('RESOLVED','CLOSED')",
        "create unique index one_refund on actions(tenant_id,(args->>'reference')) where operation='refund' and status='EXECUTED'",
        "create index queue on tickets(tenant_id,status,priority,created_at)",
        "create index chunk_search on document_chunks using gin(search_tsv)",
        "create index chunk_version on document_chunks(tenant_id,version_id)",
        "create index runs_date on ai_runs(tenant_id,created_at)",
        "alter table messages add column metadata jsonb default '{}'",
    ]:
        op.execute(sql)


def downgrade():
    op.execute("alter table messages drop column metadata")
    for table in reversed(tables):
        op.execute("drop table " + table)
