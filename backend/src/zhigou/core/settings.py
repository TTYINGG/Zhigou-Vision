"""Validated pure software process configuration."""
import os
from dataclasses import dataclass

@dataclass(frozen=True)
class Settings:
    frontend_origins:tuple[str,...]
    @classmethod
    def from_environment(cls):
        origins=os.getenv('FRONTEND_ORIGINS','http://127.0.0.1:5173,http://localhost:5173')
        return cls(tuple(origin.strip().rstrip('/') for origin in origins.split(',') if origin.strip()))
