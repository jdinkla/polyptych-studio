"""Polyptych web backend.

A FastAPI app that drives the real pipelines (via the ``polyptych`` CLI as a
subprocess) so all preset expansion and ``manifest.yaml`` behavior match the
command line exactly. Exposed through the ``polyptych serve`` subcommand.
"""
