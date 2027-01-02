from alembic import op

revision = "008"
down_revision = "007"


def upgrade():
    op.execute(
        """UPDATE site_settings SET value=json_insert(
        value,'$.tone','free','$.icon_shape','square') WHERE name='knowledge'"""
    )
