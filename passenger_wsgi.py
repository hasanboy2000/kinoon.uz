import os

os.environ["APP_ENV"] = "production"

from app import app as application
