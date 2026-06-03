"""LangChain ``@tool`` wrappers around services.

Why a separate package? The split keeps three audiences happy:

* The **agent** sees a clean tool schema generated from type hints + docstrings.
* The **service** layer stays free of LangChain imports, so it is trivial to
  unit-test and to expose over HTTP.
* The **middleware** layer (``backend.middleware``) can wrap *all* tool calls
  with hooks (permission, logging, etc.) regardless of which service they
  belong to.
"""
