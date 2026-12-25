<%!
def operations(body):
    return "\n".join(line for line in (body or "pass").splitlines() if not line.lstrip().startswith("# ###")).strip() or "pass"
%>\
${repr(" ".join(message.splitlines()))}

import sqlalchemy as sa
from alembic import op
${imports if imports else ""}


revision = ${repr(up_revision)}
down_revision = ${repr(down_revision)}
branch_labels = ${repr(branch_labels)}
depends_on = ${repr(depends_on)}


def upgrade() -> None:
    ${operations(upgrades)}


def downgrade() -> None:
    ${operations(downgrades)}
