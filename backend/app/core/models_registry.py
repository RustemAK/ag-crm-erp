"""Import all SQLAlchemy models so Base.metadata always contains the full schema."""

from app.core import sequences  # noqa: F401
from app.modules.audit import models as audit_models  # noqa: F401
from app.modules.auth import models as auth_models  # noqa: F401
from app.modules.billing import models as billing_models  # noqa: F401
from app.modules.crm import models as crm_models  # noqa: F401
from app.modules.documents import models as documents_models  # noqa: F401
from app.modules.hr import models as hr_models  # noqa: F401
from app.modules.sync_1c import models as sync_1c_models  # noqa: F401
from app.modules.tasks import models as tasks_models  # noqa: F401
from app.modules.warehouse import models as warehouse_models  # noqa: F401
