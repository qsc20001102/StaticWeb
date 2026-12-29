from alembic import op

revision = "006"
down_revision = "005"


def upgrade():
    op.execute(
        """UPDATE site_settings SET value=json_insert(value,'$.article_base_url','') WHERE name='knowledge'"""
    )
