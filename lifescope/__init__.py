"""LifeScope — AI productivity intelligence system.

LifeScope periodically screenshots every connected monitor, sends each frame to a
vision model (via OpenRouter, rotating across a ring of API keys), and stores a
structured analysis in a local SQLite database. The `lifescope overview` CLI then
turns that data into honest, terminal-native productivity reports.
"""

__version__ = "1.0.0"
