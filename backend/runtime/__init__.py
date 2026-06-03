"""Runtime glue: session state, streaming, shared singletons.

Where ``agent/`` builds an agent *type* and ``services/`` does business
logic, ``runtime/`` is the per-process plumbing that ties everything
together at run time:

* ``session.py`` — owns the checkpointer and the current ``thread_id``.
* ``streaming.py`` — converts LangGraph stream chunks into a uniform event
  shape that both CLI and Web can render.
"""
