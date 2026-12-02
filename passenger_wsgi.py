import os

os.environ["APP_ENV"] = "production"

from main import app as application
