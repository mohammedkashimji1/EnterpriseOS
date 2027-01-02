"""Vercel entry point. The desktop launcher continues to use backend.app."""
from backend import cloud

# Both auto-detected names must refer to the ASGI instance, never the factory.
app = application = cloud.application()
