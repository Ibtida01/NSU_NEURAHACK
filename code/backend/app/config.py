"""All settings come from env vars (see .env.example). No secrets live here."""
import os
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]  # repo root

DATA_DIR = Path(os.getenv("DATA_DIR", ROOT / "problem-set/data/Data_Pack"))
HISTORY_FILE = Path(os.getenv("HISTORY_FILE", ROOT / "model/data/dma_metrics_history.csv"))
DB_PATH = Path(os.getenv("DB_PATH", ROOT / "code/backend/app.db"))

USE_MOCK = os.getenv("USE_MOCK", "0") == "1"  # 1 = static fixtures (model/mock), 0 = real intelligence
ENGINE = os.getenv("ENGINE", "nrw")  # "nrw" = engine/nrw_engine; anything else = plug-in modules from MODEL_PACKAGE
MODEL_PACKAGE = "model.mock" if USE_MOCK else os.getenv("MODEL_PACKAGE", "model")
ROLES = [r.strip() for r in os.getenv("ROLES", "temporal,hydraulic,reports,impact").split(",") if r.strip()]
ROLE_TIMEOUT_S = float(os.getenv("ROLE_TIMEOUT_S", "5"))

AS_OF_DEFAULT = datetime.fromisoformat(os.getenv("AS_OF", "2025-12-01T18:00:00Z").replace("Z", "+00:00"))
CORS_ORIGINS = os.getenv("CORS_ORIGINS", "http://localhost:3000").split(",")
