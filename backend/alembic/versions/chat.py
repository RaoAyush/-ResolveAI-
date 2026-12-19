from alembic import op

revision = "w1chat"
down_revision = "w1"


def upgrade():
    for statement in [
        "\n CREATE TABLE conversations(id uuid primary key default gen_random_uuid(),tenant_id uuid not null,customer_id uuid not null,mode text not null default 'AI' check(mode in ('AI','HUMAN_LOCKED')),title text default 'Support chat',summary text,created_at timestamptz default now(),updated_at timestamptz default now(),foreign key(tenant_id,customer_id) references users(tenant_id,id),unique(tenant_id,id))",
        "\n CREATE INDEX threads on conversations(tenant_id,customer_id,created_at,id)",
        "\n CREATE TABLE messages(id uuid primary key default gen_random_uuid(),tenant_id uuid not null,conversation_id uuid not null,sender_type text not null check(sender_type in ('customer','assistant','agent')),sender_id uuid,text text not null,client_message_id uuid,created_at timestamptz default clock_timestamp(),seq bigint generated always as identity,receipt jsonb,unique(conversation_id,client_message_id),foreign key(tenant_id,conversation_id) references conversations(tenant_id,id),foreign key(tenant_id,sender_id) references users(tenant_id,id))",
        "\n CREATE INDEX timeline ON messages(conversation_id,seq)\n ",
    ]:
        op.execute(statement)


def downgrade():
    op.execute("drop table messages")
    op.execute("drop table conversations")
