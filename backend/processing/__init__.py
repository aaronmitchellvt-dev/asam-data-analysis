"""MF4 processing: read -> clean -> align -> analyze.

Pure functions live in mf4_reader.py and analysis.py (no Flask, no database), so they're easy to
test and can run anywhere: in the API process, a thread, or an AWS Lambda.
pipeline.py is the only module that touches storage and the database.
"""
