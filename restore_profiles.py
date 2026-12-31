"""Set the seven standard profiles back to the settings in profiles/*.json.

Run from the project root:
    python restore_profiles.py
Profiles that users created themselves are not changed.
"""
import json
import os

from app.db import create_db
from app.services.profile_service import create_profile, update_profile

create_db()
for filename in sorted(os.listdir("profiles")):
    if not filename.endswith(".json"):
        continue
    with open(os.path.join("profiles", filename), encoding="utf-8") as f:
        profile = json.load(f)
    # Settings that are not in the file go back to their default.
    profile = {"excluded_vocabularies": [],
               "required_community_standards": [], **profile}
    if not update_profile(profile["name"], profile):
        create_profile(profile)
    print("Restored:", profile["name"])
