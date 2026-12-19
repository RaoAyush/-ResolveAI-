from alembic import op

revision = "w1"
down_revision = None


def upgrade():
    for statement in [
        "\nCREATE EXTENSION IF NOT EXISTS vector",
        "\nCREATE TABLE tenants(id uuid primary key default gen_random_uuid(),slug text unique not null,name text not null,settings jsonb default '{}',created_at timestamptz default now())",
        "\nCREATE TABLE users(id uuid primary key default gen_random_uuid(),tenant_id uuid not null references tenants,email text not null check(lower(email)=email),password_hash text not null,role text not null check(role in ('customer','agent','admin')),status text default 'active' check(status in ('active','disabled')),preferences jsonb default '{}',created_at timestamptz default now(),updated_at timestamptz default now(),unique(tenant_id,email),unique(tenant_id,id))",
        "\nCREATE TABLE refresh_sessions(id uuid primary key default gen_random_uuid(),tenant_id uuid not null,user_id uuid not null,token_hash text unique not null,expires_at timestamptz not null,revoked_at timestamptz,rotation_family uuid not null,role text not null,foreign key(tenant_id,user_id) references users(tenant_id,id))",
        "\nCREATE INDEX families ON refresh_sessions(rotation_family)",
        "\nCREATE TABLE orders(id uuid primary key default gen_random_uuid(),tenant_id uuid not null,customer_id uuid not null,reference text not null,status text not null check(status in ('PLACED','PACKING','SHIPPED','DELIVERED','CANCELLED')),total_minor bigint not null check(total_minor>=0),currency text default 'INR',delivery_note text,address text,placed_at timestamptz default now(),delivered_at timestamptz,version int default 1,unique(tenant_id,id),unique(tenant_id,reference),foreign key(tenant_id,customer_id) references users(tenant_id,id))",
        "\nCREATE INDEX own_orders ON orders(tenant_id,customer_id,reference)",
        "\nCREATE TABLE order_items(id uuid primary key default gen_random_uuid(),tenant_id uuid not null,order_id uuid not null,sku text,name text,quantity int check(quantity>0),unit_price_minor bigint check(unit_price_minor>=0),foreign key(tenant_id,order_id) references orders(tenant_id,id))",
        "\nCREATE TABLE order_events(id uuid primary key default gen_random_uuid(),tenant_id uuid not null,order_id uuid not null,event_type text,status text,occurred_at timestamptz default now(),actor_id uuid,foreign key(tenant_id,order_id) references orders(tenant_id,id),foreign key(tenant_id,actor_id) references users(tenant_id,id))",
        "\nCREATE TABLE audit_events(id uuid primary key default gen_random_uuid(),tenant_id uuid not null,actor_id uuid,actor_type text,trace_id uuid,entity_type text,entity_id uuid,event text,redacted_metadata jsonb default '{}',occurred_at timestamptz default now(),foreign key(tenant_id,actor_id) references users(tenant_id,id))\n",
    ]:
        op.execute(statement)


def downgrade():
    for t in [
        "audit_events",
        "order_events",
        "order_items",
        "orders",
        "refresh_sessions",
        "users",
        "tenants",
    ]:
        op.execute("DROP TABLE " + t)
