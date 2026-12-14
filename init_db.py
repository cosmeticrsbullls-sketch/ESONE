from database.db import Base, engine
from database import models

Base.metadata.create_all(bind=engine)

from modules.fresh_start import run_from_environment
run_from_environment()

print("ESONE DATABASE INITIALIZED SUCCESSFULLY")
