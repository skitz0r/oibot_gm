"""Importing this registers every wizard flow in wizard.FLOWS (one module per area, so each stays small)."""
from . import flows_absence  # noqa: F401
from . import flows_armory  # noqa: F401
from . import flows_assign  # noqa: F401
from . import flows_appeal  # noqa: F401
from . import flows_config  # noqa: F401
from . import flows_event  # noqa: F401
from . import flows_guides  # noqa: F401
from . import flows_loot  # noqa: F401
from . import flows_misc  # noqa: F401
from . import flows_news  # noqa: F401
from . import flows_prices  # noqa: F401
from . import flows_professions  # noqa: F401
from . import flows_raid  # noqa: F401
from . import flows_recruit  # noqa: F401
from . import flows_register  # noqa: F401
from . import flows_roster  # noqa: F401
from . import flows_schedule  # noqa: F401
from . import flows_test  # noqa: F401
from . import flows_times  # noqa: F401
from . import flows_wishlist  # noqa: F401
from .wizard import FLOWS  # noqa: F401

__all__ = ["FLOWS"]
