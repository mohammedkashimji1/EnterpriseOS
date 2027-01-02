"""Vercel entry point. The desktop launcher continues to use backend.app."""
from backend.cloud import application

app = application()
