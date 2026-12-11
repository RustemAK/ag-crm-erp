"""Sync user_permission_overrides, active email index, and PostgreSQL column types

Revision ID: 0003_sync_schema_and_overrides
Revises: 0002_full_crm_schema
Create Date: 2026-12-11

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0003_sync_schema_and_overrides"
down_revision: Union[str, Sequence[str], None] = "0002_full_crm_schema"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    is_pg = bind.dialect.name == "postgresql"

    op.create_table(
        "user_permission_overrides",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("permission_id", sa.Uuid(), nullable=False),
        sa.Column("effect", sa.String(length=10), nullable=False),
        sa.Column("assigned_by", sa.Uuid(), nullable=True),
        sa.Column(
            "assigned_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.CheckConstraint("effect IN ('ALLOW', 'DENY')", name="ck_user_perm_override_effect"),
        sa.ForeignKeyConstraint(["assigned_by"], ["users.id"]),
        sa.ForeignKeyConstraint(["permission_id"], ["permissions.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("user_id", "permission_id"),
    )

    op.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_users_email_active "
        "ON users (LOWER(email)) WHERE deleted_at IS NULL;"
    )

    if is_pg:
        # Align treatment_objects.service_types with StringArrayType (TEXT[])
        op.execute(
            """
            ALTER TABLE treatment_objects
            ALTER COLUMN service_types TYPE TEXT[]
            USING (
                CASE
                    WHEN service_types IS NULL THEN ARRAY[]::text[]
                    ELSE ARRAY(SELECT json_array_elements_text(service_types))
                END
            );
            """
        )
        # Align JSON -> JSONB columns
        op.execute(
            "ALTER TABLE audit_logs ALTER COLUMN details_json TYPE JSONB USING details_json::jsonb;"
        )
        op.execute(
            "ALTER TABLE eds_signatures ALTER COLUMN ncanode_raw_response TYPE JSONB "
            "USING ncanode_raw_response::jsonb;"
        )
        op.execute(
            "ALTER TABLE sync_logs ALTER COLUMN error_details TYPE JSONB "
            "USING error_details::jsonb;"
        )
        # Align VARCHAR(45) -> INET columns
        op.execute(
            "ALTER TABLE user_sessions ALTER COLUMN ip_address TYPE INET "
            "USING NULLIF(ip_address, '')::inet;"
        )
        op.execute(
            "ALTER TABLE audit_logs ALTER COLUMN ip_address TYPE INET "
            "USING NULLIF(ip_address, '')::inet;"
        )
        op.execute(
            "ALTER TABLE eds_signatures ALTER COLUMN signer_ip TYPE INET "
            "USING NULLIF(signer_ip, '')::inet;"
        )


def downgrade() -> None:
    bind = op.get_bind()
    is_pg = bind.dialect.name == "postgresql"

    if is_pg:
        op.execute(
            "ALTER TABLE eds_signatures ALTER COLUMN signer_ip TYPE VARCHAR(45) "
            "USING host(signer_ip);"
        )
        op.execute(
            "ALTER TABLE audit_logs ALTER COLUMN ip_address TYPE VARCHAR(45) "
            "USING host(ip_address);"
        )
        op.execute(
            "ALTER TABLE user_sessions ALTER COLUMN ip_address TYPE VARCHAR(45) "
            "USING host(ip_address);"
        )
        op.execute(
            "ALTER TABLE sync_logs ALTER COLUMN error_details TYPE JSON "
            "USING error_details::json;"
        )
        op.execute(
            "ALTER TABLE eds_signatures ALTER COLUMN ncanode_raw_response TYPE JSON "
            "USING ncanode_raw_response::json;"
        )
        op.execute(
            "ALTER TABLE audit_logs ALTER COLUMN details_json TYPE JSON "
            "USING details_json::json;"
        )
        op.execute(
            "ALTER TABLE treatment_objects ALTER COLUMN service_types TYPE JSON "
            "USING to_json(service_types);"
        )

    op.execute("DROP INDEX IF EXISTS uq_users_email_active;")
    op.drop_table("user_permission_overrides")
