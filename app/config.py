# app/config.py
import os
from dotenv import load_dotenv

load_dotenv()

LLM_BASE_URL   = os.getenv("LLM_BASE_URL", "http://localhost:11434/v1")
LLM_API_KEY    = os.getenv("LLM_API_KEY", "ollama")
LLM_MODEL      = os.getenv("LLM_MODEL", "qwen2.5:7b-instruct")
TRANSPORT_KES_PER_KM_PER_BAG = float(os.getenv("TRANSPORT_KES_PER_KM_PER_BAG", "8.0"))

# Approximate county centroids (lat, lon) for transport-distance fallback
COUNTY_COORDS = {
    "nairobi": (-1.2921, 36.8219),
    "kisumu": (-0.0917, 34.7680),
    "eldoret": (0.5143, 35.2698),
    "nakuru": (-0.3031, 36.0800),
    "mombasa": (-4.0435, 39.6682),
    "kitale": (1.0157, 35.0062),
    "nyeri": (-0.4201, 36.9476),
    "meru": (0.0470, 37.6490),
    "kakamega": (0.2827, 34.7519),
    "kericho": (-0.3689, 35.2863),
}