"""Shim module retained for backward compatibility.

All actual implementations moved to Userfile.mongodb.db_mongo.
Importing here re-exports the symbols so existing import paths keep working.
"""
from Userfile.mongodb.db_mongo import *  # noqa: F401,F403
