from .executive import executive_bp
from .techlead import techlead_bp
from .devops import devops_bp
from .query import query_bp
from .recommendations import rec_bp
from .onboarding import onboarding_bp
from .auth import auth_bp
from .users import users_bp
from .tasks_api import tasks_bp
from .resources_api import resources_bp

__all__ = [
    "executive_bp", "techlead_bp", "devops_bp",
    "query_bp", "rec_bp", "onboarding_bp", "auth_bp",
    "users_bp", "tasks_bp", "resources_bp",
]
