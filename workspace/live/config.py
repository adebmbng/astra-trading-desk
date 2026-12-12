"""No real host or user identity is shipped with the application."""
import os
import re

HOST = os.environ.get('ASTRA_HOST') or 'desk.example.invalid'
OWNER = os.environ.get('ASTRA_OWNER_SHA256', '')
if not re.fullmatch(r'[a-z0-9.-]+(?::[0-9]{1,5})?', HOST):
    raise ValueError('Expected a lowercase DNS name and optional port')
if OWNER and not re.fullmatch('[a-f0-9]{64}', OWNER):
    raise ValueError('Invalid ASTRA_OWNER_SHA256')
if HOST.split(':')[0].endswith('.invalid'):
    OWNER = ''
ORIGIN = 'https://' + HOST
